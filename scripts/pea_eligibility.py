"""Conservative, evidence-based PEA eligibility decisions; no scraping or inference."""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

EVIDENCE_PATH = Path(__file__).resolve().parents[1] / "data" / "pea_eligibility_evidence.csv"
MAX_REVIEW_AGE_DAYS = 90
LEGAL_SOURCE = "https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000051218125"
ELIGIBLE_COUNTRY_ISO2 = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR",
    "DE", "GR", "HU", "IS", "IE", "IT", "LV", "LI", "LT", "LU",
    "MT", "NL", "NO", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
}
VALID_DECISIONS = {"confirmed_eligible", "confirmed_not_eligible"}
BROKER_SOURCE_TYPES = {"broker_export", "broker_security_page"}
PRIMARY_SOURCE_TYPES = {"issuer_primary", "market_primary", "regulator_primary", "company_register"}
TAX_CONFIRMED = {"confirmed", "equivalent_confirmed"}


def _text(value):
    return str(value or "").strip()


def _https(value):
    return _text(value).lower().startswith("https://")


def _date(value):
    try:
        return date.fromisoformat(_text(value)[:10])
    except ValueError:
        return None


def _fresh(review, today):
    reviewed = _date(review.get("reviewed_at"))
    source_date = _date(review.get("decision_source_date"))
    if reviewed is None or source_date is None:
        return False, "Date de vérification ou de source absente/invalide"
    age = (today - reviewed).days
    if age < 0 or age > MAX_REVIEW_AGE_DAYS:
        return False, "Vérification expirée ou datée dans le futur"
    if source_date > today:
        return False, "Date de source dans le futur"
    return True, None


def _broker_decision_is_supported(review):
    return (
        review.get("basis") == "broker_explicit"
        and review.get("decision_source_type") in BROKER_SOURCE_TYPES
        and _https(review.get("decision_source_url"))
        and bool(_text(review.get("decision_source_date")))
    )


def _legal_eligibility_is_supported(review):
    return (
        review.get("basis") == "legal_conditions"
        and review.get("decision_source_type") in PRIMARY_SOURCE_TYPES
        and review.get("issuer_country_iso2", "").upper() in ELIGIBLE_COUNTRY_ISO2
        and review.get("corporate_tax_status", "").lower() in TAX_CONFIRMED
        and review.get("instrument_type", "").lower() == "ordinary_share"
        and _https(review.get("issuer_source_url"))
        and _https(review.get("tax_source_url"))
        and _https(review.get("instrument_source_url"))
        and _https(review.get("decision_source_url"))
    )


def _legal_contradiction_is_supported(review):
    country = review.get("issuer_country_iso2", "").upper()
    tax_status = review.get("corporate_tax_status", "").lower()
    instrument_type = review.get("instrument_type", "").lower()
    outside_territory = bool(country) and country not in ELIGIBLE_COUNTRY_ISO2 and _https(review.get("issuer_source_url"))
    tax_excluded = tax_status == "not_subject" and _https(review.get("tax_source_url"))
    instrument_excluded = instrument_type in {"not_ordinary_share", "excluded_share_class", "debt_security", "fund_unit"} and _https(review.get("instrument_source_url"))
    return (
        review.get("basis") == "legal_contradiction"
        and review.get("decision_source_type") in PRIMARY_SOURCE_TYPES
        and _https(review.get("decision_source_url"))
        and (outside_territory or tax_excluded or instrument_excluded)
    )


def classify_review(panel_instrument, review, today=None, duplicate=False):
    """Return a conservative 3-state decision and its audit evidence."""
    today = today or date.today()
    base = {
        "status": "unverified",
        "reason": "Aucune preuve PEA explicite et datée fournie",
        "source_urls": [],
        "decision_source_date": None,
        "reviewed_at": None,
        "reviewed_by": None,
        "basis": None,
    }
    if not review:
        return base
    base.update({
        "source_urls": [review.get(key) for key in (
            "decision_source_url", "issuer_source_url", "tax_source_url", "instrument_source_url"
        ) if _https(review.get(key))],
        "decision_source_date": _date(review.get("decision_source_date")),
        "reviewed_at": _date(review.get("reviewed_at")),
        "reviewed_by": _text(review.get("reviewed_by")) or None,
        "basis": _text(review.get("basis")) or None,
    })
    if duplicate:
        base["reason"] = "Plusieurs lignes d’évidence pour le même ticker/ISIN"
        return base
    if _text(review.get("ticker")).upper() != _text(panel_instrument.get("ticker")).upper() or _text(review.get("isin")).upper() != _text(panel_instrument.get("isin")).upper():
        base["reason"] = "Le ticker ou l’ISIN de la preuve ne correspond pas au panel"
        return base
    fresh, freshness_reason = _fresh(review, today)
    if not fresh:
        base["reason"] = freshness_reason
        return base
    if not _text(review.get("reviewed_by")):
        base["reason"] = "Vérificateur absent"
        return base

    decision = _text(review.get("decision")).lower()
    if decision == "confirmed_eligible":
        if _broker_decision_is_supported(review) or _legal_eligibility_is_supported(review):
            base.update({"status": "confirmed_eligible", "reason": "Décision explicite étayée par preuve récente"})
        else:
            base["reason"] = "Preuve insuffisante : confirmation courtier explicite ou critères légaux documentés requis"
    elif decision == "confirmed_not_eligible":
        if _broker_decision_is_supported(review) or _legal_contradiction_is_supported(review):
            base.update({"status": "confirmed_not_eligible", "reason": "Non-éligibilité explicite ou contradiction légale documentée"})
        else:
            base["reason"] = "Preuve insuffisante : refus courtier explicite ou motif légal documenté requis"
    else:
        base["reason"] = "Décision non confirmée"
    if base["status"] != "unverified":
        base["reason"] = _text(review.get("notes")) or base["reason"]
    return base


def assess_panel(panel_instruments, evidence_path=EVIDENCE_PATH, today=None):
    today = today or date.today()
    reviews = []
    path = Path(evidence_path)
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reviews = [row for row in csv.DictReader(stream) if any(_text(value) for value in row.values())]
    by_key = defaultdict(list)
    for review in reviews:
        key = (_text(review.get("ticker")).upper(), _text(review.get("isin")).upper())
        by_key[key].append(review)
    decisions = []
    for instrument in panel_instruments:
        key = (_text(instrument.get("ticker")).upper(), _text(instrument.get("isin")).upper())
        evidence = by_key.get(key, [])
        decision = classify_review(instrument, evidence[0] if evidence else None, today, duplicate=len(evidence) > 1)
        decision.update({
            "candidate_id": instrument.get("candidate_id"),
            "ticker": instrument.get("ticker"),
            "isin": instrument.get("isin"),
            "name": instrument.get("name"),
        })
        decisions.append(decision)
    counts = Counter(item["status"] for item in decisions)
    return {
        "policy": {
            "legal_reference": LEGAL_SOURCE,
            "max_review_age_days": MAX_REVIEW_AGE_DAYS,
            "status_values": ["confirmed_eligible", "confirmed_not_eligible", "unverified"],
            "no_inference_from_country_or_listing": True,
            "review_evidence_file": path.name,
        },
        "counts": {
            "sample_size": len(decisions),
            "confirmed_eligible": counts["confirmed_eligible"],
            "confirmed_not_eligible": counts["confirmed_not_eligible"],
            "unverified": counts["unverified"],
        },
        "instruments": decisions,
    }
