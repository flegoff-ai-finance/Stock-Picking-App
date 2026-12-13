#!/usr/bin/env python3
"""Refresh a bounded 60-company research panel and publish derived metrics."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from scripts.financial_engine import PIPELINE_CONFIG, STRATEGY_CONFIG, calculate_metrics, score_panel
    from scripts.pea_eligibility import assess_panel
except ModuleNotFoundError:
    from financial_engine import PIPELINE_CONFIG, STRATEGY_CONFIG, calculate_metrics, score_panel
    from pea_eligibility import assess_panel

ROOT = Path(__file__).resolve().parents[1]
DISCOVERY_CSV = ROOT / "data" / "discovery_universe.csv"
TECHNICAL_REGISTRY = ROOT / "data" / "technical_screener.json"
OUTPUT_PATH = ROOT / "data" / "financial_selection_panel.json"
CACHE_ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
CACHE_PATH = CACHE_ROOT / "StockPickingApp" / "yahoo_financial_panel_cache.json"
CACHE_TTL_HOURS = 24
REQUEST_PAUSE_SECONDS = 1.0
PANEL_CAPS = {
    "Nano Cap": 4, "Micro Cap": 7, "Small Cap": 11,
    "Mid Cap": 13, "Large Cap": 17, "Mega Cap": 3,
}
MANDATORY = [
    ("LVMH", "MC.PA", "FR0000121014"),
    ("SAP", "SAP.DE", "DE0007164600"),
    ("ASML", "ASML.AS", "NL0010273215"),
    ("Enel", "ENEL.MI", "IT0003128367"),
    ("Volvo B", "VOLV-B.ST", "SE0000115446"),
]
COUNTRY_ISO = {
    "Austria":"AT", "Belgium":"BE", "Bulgaria":"BG", "Croatia":"HR",
    "Cyprus":"CY", "Czech Republic":"CZ", "Denmark":"DK", "Estonia":"EE",
    "Finland":"FI", "France":"FR", "Germany":"DE", "Greece":"GR",
    "Hungary":"HU", "Iceland":"IS", "Ireland":"IE", "Italy":"IT",
    "Latvia":"LV", "Liechtenstein":"LI", "Lithuania":"LT", "Luxembourg":"LU",
    "Malta":"MT", "Netherlands":"NL", "Norway":"NO", "Poland":"PL",
    "Portugal":"PT", "Romania":"RO", "Slovakia":"SK", "Slovenia":"SI",
    "Spain":"ES", "Sweden":"SE",
}
PREVIOUS_ROIC_AI = {
    "MC.PA": {"period_end_date":"2025-12-31", "roic_pct":10.408962563424241},
    "SAP.DE": {"period_end_date":"2025-12-31", "roic_pct":12.409893441479475},
    "ASML.AS": {"period_end_date":"2025-12-31", "roic_pct":38.827644387039705},
    "ENEL.MI": {"period_end_date":"2025-12-31", "roic_pct":6.651246411661495},
    "VOLV-B.ST": {"period_end_date":"2025-12-31", "roic_pct":7.926097894316824},
}


def _normal(value):
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]", "", normalized.casefold())


def _name_tokens(value):
    ignored = {"sa", "se", "ag", "nv", "plc", "inc", "corp", "corporation", "ltd", "limited", "group", "oyj"}
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return {token for token in re.findall(r"[a-z0-9]+", normalized.casefold()) if len(token) > 1 and token not in ignored}


def _name_similarity(left, right):
    first, second = _name_tokens(left), _name_tokens(right)
    if not first or not second:
        return None
    return len(first & second) / max(1, min(len(first), len(second)))


def select_panel(rows):
    by_isin = {row["isin"].strip().upper(): row for row in rows}
    selected = []
    for name, ticker, isin in MANDATORY:
        row = by_isin.get(isin)
        if row is None or row.get("ticker") != ticker:
            raise ValueError(f"Mandatory source mapping mismatch: {name} {ticker} {isin}")
        selected.append({**row, "sample_role": "mandatory"})

    used = {row["isin"] for row in selected}
    country_counts = Counter(row["issuer_country"] for row in selected)
    sector_counts = Counter(row["sector"] for row in selected if row.get("sector"))
    exchange_counts = Counter(row["exchange"] for row in selected if row.get("exchange"))
    for cap, quota in PANEL_CAPS.items():
        for _ in range(quota):
            candidates = [
                row for row in rows
                if row.get("market_cap") == cap
                and row.get("ticker") and row.get("name") and row.get("issuer_country")
                and row["isin"] not in used
                and row["isin"][:2] == COUNTRY_ISO.get(row["issuer_country"])
            ]
            if not candidates:
                raise ValueError(f"Insufficient domestic-ISIN entries for {cap}")

            def diversity_score(row):
                return (
                    100 / (1 + country_counts[row["issuer_country"]])
                    + 55 / (1 + sector_counts[row.get("sector", "")])
                    + 35 / (1 + exchange_counts[row.get("exchange", "")])
                    + 4 * bool(row.get("industry"))
                    + 3 * bool(row.get("currency"))
                )

            chosen = sorted(candidates, key=lambda row: (
                -diversity_score(row), row["issuer_country"], row.get("sector", ""), row["name"]
            ))[0]
            selected.append({**chosen, "sample_role": "stratified"})
            used.add(chosen["isin"])
            country_counts[chosen["issuer_country"]] += 1
            sector_counts[chosen.get("sector", "")] += bool(chosen.get("sector"))
            exchange_counts[chosen.get("exchange", "")] += bool(chosen.get("exchange"))
    return selected


def frame_value(frame, aliases, period):
    if frame is None or getattr(frame, "empty", True):
        return None
    target_period = str(period)[:10]
    column = next((column for column in frame.columns if str(column)[:10] == target_period), None)
    if column is None:
        return None
    wanted = {_normal(alias) for alias in aliases}
    for label in frame.index:
        if _normal(label) not in wanted:
            continue
        try:
            value = frame.at[label, column]
            if hasattr(value, "iloc"):
                value = value.iloc[0]
            if value is None or value != value:
                return None
            return float(value)
        except (TypeError, ValueError, KeyError, IndexError):
            return None
    return None


def frame_records(frame, aliases):
    if frame is None or getattr(frame, "empty", True):
        return []
    records = []
    columns = sorted(frame.columns, key=lambda value: str(value), reverse=True)
    for column in columns[:5]:
        period = str(column)[:10]
        row = {"period_end_date": period}
        for key, names in aliases.items():
            row[key] = frame_value(frame, names, period)
        if any(value is not None for key, value in row.items() if key != "period_end_date"):
            records.append(row)
    return records


INCOME_ALIASES = {
    "revenue": ("Total Revenue", "Operating Revenue"),
    "operating_income": ("Operating Income", "EBIT"),
    "ebitda": ("EBITDA",),
    "net_income": ("Net Income", "Net Income Common Stockholders", "Net Income From Continuing Operations Net Minority Interest"),
    "pretax_income": ("Pretax Income", "Pretax Income as Reported"),
    "tax_provision": ("Tax Provision", "Tax Provision Reported"),
    "tax_rate": ("Tax Rate For Calcs",),
    "eps": ("Diluted EPS", "Basic EPS"),
}
BALANCE_ALIASES = {
    "total_assets": ("Total Assets",),
    "total_liabilities": ("Total Liabilities Net Minority Interest", "Total Liabilities"),
    "total_equity": ("Stockholders Equity", "Total Equity Gross Minority Interest", "Common Stock Equity"),
    "total_debt": ("Total Debt", "Long Term Debt And Capital Lease Obligation"),
    "cash": ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents", "Cash And Short Term Investments"),
}
CASH_FLOW_ALIASES = {
    "operating_cash_flow": ("Operating Cash Flow", "Cash Flow From Continuing Operating Activities"),
    "capex": ("Capital Expenditure", "Capital Expenditure Reported"),
    "net_income": ("Net Income From Continuing Operations", "Net Income", "Net Income From Continuing Operations Net Minority Interest"),
}


def normalize_estimates(raw):
    if not isinstance(raw, dict):
        return {}
    stock = raw.get("stock") or raw.get("Stock") or {}
    if not isinstance(stock, dict):
        return {}
    return {period: stock.get(period) for period in ("+1y", "+5y")}


def extract_price_history(frame):
    if frame is None or getattr(frame, "empty", True) or "Close" not in frame:
        return []
    close = frame["Close"].dropna().sort_index()
    return [
        {"date": period.date().isoformat() if hasattr(period, "date") else str(period)[:10], "adjusted_close": float(value)}
        for period, value in close.items()
        if float(value) > 0
    ]


def load_local_cache():
    if not CACHE_PATH.exists():
        return {"instruments": {}, "risk_free_rates": {}, "universe_hash": ""}
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"instruments": {}, "risk_free_rates": {}, "universe_hash": ""}


def save_local_cache(cache):
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(CACHE_PATH)


def cache_is_fresh(entry, now):
    try:
        timestamp = datetime.fromisoformat(entry["retrieved_at_utc"].replace("Z", "+00:00"))
        return 0 <= (now - timestamp).total_seconds() < CACHE_TTL_HOURS * 3600
    except (KeyError, TypeError, ValueError):
        return False


def fetch_one(source, pause=REQUEST_PAUSE_SECONDS):
    import yfinance as yf

    stock = yf.Ticker(source["ticker"])
    output = {
        "source": {
            "name": source["name"], "ticker": source["ticker"], "isin": source["isin"],
            "issuer_country": source["issuer_country"], "exchange": source["exchange"],
            "market_cap": source["market_cap"], "sector": source["sector"],
            "industry": source.get("industry"), "sample_role": source["sample_role"],
        },
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "request_status": {}, "errors": [], "info": {},
        "income_statement": [], "balance_sheet": [], "cash_flow": [],
        "price_history": [], "estimates": {},
    }
    calls = [
        ("info", lambda: stock.get_info() or {}),
        ("income_statement", lambda: stock.get_financials(as_dict=False, pretty=False, freq="yearly")),
        ("balance_sheet", lambda: stock.get_balance_sheet(as_dict=False, pretty=False, freq="yearly")),
        ("cash_flow", lambda: stock.get_cash_flow(as_dict=False, pretty=False, freq="yearly")),
        ("price_history", lambda: stock.history(period="5y", interval="1d", auto_adjust=True, actions=False)),
        ("estimates", lambda: stock.get_growth_estimates(as_dict=True) or {}),
    ]
    for key, function in calls:
        try:
            value = function()
            if key == "info":
                output["info"] = {
                    "symbol": value.get("symbol"),
                    "name": value.get("longName") or value.get("shortName"),
                    "country": value.get("country"),
                    "exchange": value.get("exchange") or value.get("exchangeName"),
                    "financial_currency": value.get("financialCurrency"),
                    "price_currency": value.get("currency"),
                    "forward_pe": value.get("forwardPE"),
                    "sector": value.get("sector"),
                    "industry": value.get("industry"),
                }
            elif key == "income_statement":
                output[key] = frame_records(value, INCOME_ALIASES)
            elif key == "balance_sheet":
                output[key] = frame_records(value, BALANCE_ALIASES)
            elif key == "cash_flow":
                output[key] = frame_records(value, CASH_FLOW_ALIASES)
            elif key == "price_history":
                output[key] = extract_price_history(value)
                try:
                    metadata = stock.history_metadata or {}
                    output["info"]["price_currency"] = metadata.get("currency") or output["info"].get("price_currency")
                    output["info"]["exchange"] = metadata.get("exchangeName") or metadata.get("fullExchangeName") or output["info"].get("exchange")
                    output["info"]["symbol"] = metadata.get("symbol") or output["info"].get("symbol")
                except Exception:
                    pass
            elif key == "estimates":
                output[key] = normalize_estimates(value)
            output["request_status"][key] = "ok"
        except Exception as exc:
            message = f"{type(exc).__name__}: {str(exc)[:240]}"
            output["request_status"][key] = "error"
            output["errors"].append({"source": key, "message": message})
            if "429" in message or "too many requests" in message.casefold() or "rate limit" in message.casefold():
                output["rate_limited"] = True
                break
        time.sleep(pause)
    return output


def pea_status_for(instrument, pea_by_isin, today=None):
    today = today or date.today()
    registered = pea_by_isin.get(str(instrument.get("isin", "")).upper())
    if not registered:
        return {"status": "not_verified", "checked_at": None}
    if registered.get("pea_status") != "eligible":
        return {"status": registered.get("pea_status") or "unknown", "checked_at": registered.get("pea_checked_at")}
    try:
        checked = date.fromisoformat(str(registered.get("pea_checked_at", "")))
        age = (today - checked).days
        if not 0 <= age <= 90:
            return {"status": "stale", "checked_at": checked.isoformat()}
    except ValueError:
        return {"status": "unknown", "checked_at": None}
    return {"status": "eligible", "checked_at": checked.isoformat()}


def build_panel(raw_instruments, risk_free_rates, now=None):
    now = now or datetime.now(timezone.utc)
    instruments = []
    for raw in raw_instruments:
        source = raw["source"]
        info = raw.get("info") or {}
        yahoo_symbol = info.get("symbol")
        yahoo_name = info.get("name")
        ticker_match = bool(yahoo_symbol and yahoo_symbol.upper() == source["ticker"].upper())
        name_score = _name_similarity(source["name"], yahoo_name) if yahoo_name else None
        name_match = name_score is not None and name_score >= 0.45
        instrument = {
            **source,
            "yahoo": info,
            "retrieved_at_utc": raw.get("retrieved_at_utc"),
            "provider": "Yahoo Finance via yfinance",
            "provider_version": "yfinance",
            "request_status": raw.get("request_status", {}),
            "errors": raw.get("errors", []),
            "metrics": {},
            "annual_periods": {
                "income_statement": [row["period_end_date"] for row in raw.get("income_statement", [])],
                "balance_sheet": [row["period_end_date"] for row in raw.get("balance_sheet", [])],
                "cash_flow": [row["period_end_date"] for row in raw.get("cash_flow", [])],
            },
            "pea": None,
            "pea_eligibility": None,
            "quality": {
                "ticker_match": ticker_match,
                "name_match": name_match,
                "name_similarity_pct": round(name_score * 100, 1) if name_score is not None else None,
                "isin_status": "registry_source_only_yahoo_not_exposed" if not info.get("isin") else ("match" if info["isin"].upper() == source["isin"].upper() else "mismatch"),
                "financial_currency": info.get("financial_currency"),
                "price_currency": info.get("price_currency"),
                "currency_match": bool(info.get("financial_currency") and info.get("price_currency") and info["financial_currency"].upper() == info["price_currency"].upper()),
                "exchange": info.get("exchange"),
                "country": info.get("country"),
            },
        }
        calculation_input = {
            "sector": source.get("sector"), "industry": info.get("industry") or source.get("industry"),
            "income_statement": raw.get("income_statement", []),
            "balance_sheet": raw.get("balance_sheet", []),
            "cash_flow": raw.get("cash_flow", []),
            "price_history": raw.get("price_history", []),
            "risk_free_rates": risk_free_rates,
            "price_currency": info.get("price_currency"),
            "info": {"forward_pe": info.get("forward_pe")},
            "estimates": raw.get("estimates", {}),
        }
        instrument["metrics"] = calculate_metrics(calculation_input, risk_free_rates)
        instrument["quality"]["statement_checks"] = instrument["metrics"].pop("quality_checks")
        old_roic = PREVIOUS_ROIC_AI.get(source["ticker"])
        current_roic = instrument["metrics"].get("roic_pct", {})
        instrument["roic_ai_comparison"] = None
        if old_roic:
            current_value = current_roic.get("value") if current_roic.get("status") == "calculated" else None
            instrument["roic_ai_comparison"] = {
                "provider": "ROIC.ai (snapshot antérieur, aucun nouvel appel)",
                "period_end_date": old_roic["period_end_date"],
                "roic_pct": old_roic["roic_pct"],
                "yahoo_roic_pct": current_value,
                "difference_pct_points": round(current_value - old_roic["roic_pct"], 2) if current_value is not None else None,
            }
        instruments.append(instrument)
    pea_eligibility_report = assess_panel(instruments)
    pea_by_isin = {item["isin"]: item for item in pea_eligibility_report["instruments"]}
    for instrument in instruments:
        evidence = pea_by_isin[instrument["isin"]]
        instrument["pea_eligibility"] = evidence
        instrument["pea_status"] = {
            "confirmed_eligible": "eligible",
            "confirmed_not_eligible": "ineligible",
        }.get(evidence["status"], "unknown")
        instrument["pea_checked_at"] = evidence["reviewed_at"] if evidence["status"] == "confirmed_eligible" else None
        instrument["pea"] = {
            "status": evidence["status"],
            "checked_at": evidence["reviewed_at"],
            "reason": evidence["reason"],
            "source_urls": evidence["source_urls"],
        }
    strategies = score_panel(instruments)
    counts = {
        "sample_size": len(instruments),
        "ticker_name_matches": sum(item["quality"]["ticker_match"] and item["quality"]["name_match"] for item in instruments),
        "pea_verified": pea_eligibility_report["counts"]["confirmed_eligible"],
        "pea_confirmed_not_eligible": pea_eligibility_report["counts"]["confirmed_not_eligible"],
        "pea_unverified": pea_eligibility_report["counts"]["unverified"],
        "income_statement_5y": sum(len(item["annual_periods"]["income_statement"]) >= 5 for item in instruments),
        "balance_sheet_5y": sum(len(item["annual_periods"]["balance_sheet"]) >= 5 for item in instruments),
        "cash_flow_5y": sum(len(item["annual_periods"]["cash_flow"]) >= 5 for item in instruments),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": now.isoformat(),
        "provider": "Yahoo Finance via yfinance",
        "provider_version": "yfinance",
        "sample_source": "60-title stratified panel from data/discovery_universe.csv, with five required tickers",
        "sample_size": len(instruments),
        "pea_eligibility": {
            "policy": pea_eligibility_report["policy"],
            "counts": pea_eligibility_report["counts"],
            "instruments": pea_eligibility_report["instruments"],
        },
        "request_policy": {"sequential": True, "pause_seconds": REQUEST_PAUSE_SECONDS, "cache_ttl_hours": CACHE_TTL_HOURS},
        "pipeline_config": PIPELINE_CONFIG,
        "risk_free_rate": {"series": "ECB €STR", "currency": "EUR", "convention": "ACT/360", "sharpe_window_years": 3, "annualization": "sqrt(252)"},
        "counts": counts,
        "strategy_config": STRATEGY_CONFIG,
        "strategies": strategies,
        "instruments": instruments,
        "limitations": [
            "Panel de recherche uniquement : les titres sans vérification PEA récente ne sont pas transmis aux portefeuilles.",
            "Les données absentes ne sont jamais remplacées par zéro.",
            "Yahoo Finance via yfinance est une interface non officielle ; vérifier les droits d’usage/redistribution avant publication.",
            "Les scores sont des percentiles relatifs au panel et ne sont ni des probabilités ni des recommandations d’achat.",
            "Les métriques Growth Quality et Fort potentiel restent indisponibles lorsqu’un historique ou une estimation indispensable manque.",
        ],
    }


def refresh(force=False, ttl_hours=CACHE_TTL_HOURS, pause=REQUEST_PAUSE_SECONDS, offline=False):
    now = datetime.now(timezone.utc)
    with DISCOVERY_CSV.open(encoding="utf-8-sig", newline="") as stream:
        sample = select_panel(list(csv.DictReader(stream)))
    sample_tickers = [row["ticker"] for row in sample]
    cache = load_local_cache()
    cached_instruments = cache.get("instruments", {})
    cached_sample = cache.get("sample_tickers", [])
    if cached_sample != sample_tickers:
        cached_instruments = {}
    risk_free_rates = cache.get("risk_free_rates", {})
    risk_free_at = cache.get("risk_free_retrieved_at_utc")
    try:
        risk_free_is_fresh = risk_free_at and 0 <= (now - datetime.fromisoformat(risk_free_at.replace("Z", "+00:00"))).total_seconds() < ttl_hours * 3600
    except (TypeError, ValueError):
        risk_free_is_fresh = False
    if not offline and (force or not risk_free_is_fresh):
        try:
            try:
                from scripts.ingest_yahoo import fetch_estr_rates
            except ModuleNotFoundError:
                from ingest_yahoo import fetch_estr_rates
            risk_free_rates = {day.isoformat(): rate for day, rate in fetch_estr_rates(date.today() - timedelta(days=3 * 365 + 10)).items()}
            cache["risk_free_retrieved_at_utc"] = now.isoformat()
        except Exception as exc:
            cache["risk_free_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            risk_free_rates = {}
    raw_instruments = []
    rate_limited = False
    for index, source in enumerate(sample, 1):
        ticker = source["ticker"]
        cached = cached_instruments.get(ticker)
        if offline:
            if cached:
                raw_instruments.append(cached)
                freshness = "frais" if cache_is_fresh(cached, now) else "périmé"
                print(f"[{index}/{len(sample)}] cache hors ligne {ticker} ({freshness})", flush=True)
            else:
                raw_instruments.append({
                    "source": source, "retrieved_at_utc": None, "request_status": {},
                    "errors": [{"source":"ticker", "message":"Cache absent en mode hors ligne"}],
                    "info": {}, "income_statement": [], "balance_sheet": [], "cash_flow": [], "price_history": [], "estimates": {},
                })
                print(f"[{index}/30] cache absent {ticker}; aucune requête réseau", flush=True)
            continue
        if not force and cached and cache_is_fresh(cached, now):
            raw_instruments.append(cached)
            print(f"[{index}/{len(sample)}] cache {ticker}", flush=True)
            continue
        print(f"[{index}/{len(sample)}] source distante {ticker}", flush=True)
        try:
            raw = fetch_one(source, pause=pause)
        except Exception as exc:
            raw = {
                "source": source,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                "request_status": {key: "error" for key in ("info", "income_statement", "balance_sheet", "cash_flow", "price_history", "estimates")},
                "errors": [{"source": "ticker", "message": f"{type(exc).__name__}: {str(exc)[:240]}"}],
                "info": {}, "income_statement": [], "balance_sheet": [], "cash_flow": [], "price_history": [], "estimates": {},
            }
        cached_instruments[ticker] = raw
        raw_instruments.append(raw)
        cache.update({"sample_tickers": sample_tickers, "instruments": cached_instruments, "risk_free_rates": risk_free_rates, "updated_at_utc": datetime.now(timezone.utc).isoformat()})
        save_local_cache(cache)
        if raw.get("rate_limited"):
            rate_limited = True
            for remaining in sample[index:]:
                previous = cached_instruments.get(remaining["ticker"])
                if previous and cache_is_fresh(previous, now):
                    raw_instruments.append(previous)
                else:
                    raw_instruments.append({
                        "source": remaining, "retrieved_at_utc": None, "request_status": {},
                        "errors": [{"source":"ticker", "message":"Non sollicité après limite Yahoo"}],
                        "info": {}, "income_statement": [], "balance_sheet": [], "cash_flow": [], "price_history": [], "estimates": {},
                    })
            break
    panel = build_panel(raw_instruments, risk_free_rates, datetime.now(timezone.utc))
    panel["counts"]["rate_limited"] = rate_limited
    panel["counts"]["logical_yahoo_requests"] = sum(len(item.get("request_status", {})) for item in raw_instruments)
    panel["counts"]["request_errors"] = sum(len(item.get("errors", [])) for item in raw_instruments)
    OUTPUT_PATH.write_text(json.dumps(panel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        output_label = OUTPUT_PATH.relative_to(ROOT)
    except ValueError:
        output_label = OUTPUT_PATH
    print(f"Panel écrit : {output_label} ({len(panel['instruments'])} titres)", flush=True)
    return panel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Ignore le cache local et rafraîchit tout le panel configuré")
    parser.add_argument("--offline", action="store_true", help="Reconstruit depuis le cache sans aucun appel réseau")
    parser.add_argument("--cache-ttl-hours", type=int, default=CACHE_TTL_HOURS)
    parser.add_argument("--pause-seconds", type=float, default=REQUEST_PAUSE_SECONDS)
    args = parser.parse_args()
    panel = refresh(force=args.refresh, ttl_hours=max(1, args.cache_ttl_hours), pause=max(0.5, args.pause_seconds), offline=args.offline)
    for key, result in panel["strategies"].items():
        print(f"{result['label']}: {result['eligible_count']} classables / {panel['sample_size']}, {result['excluded_count']} exclus")
    print(f"Panel généré le {panel['generated_at_utc']}; cache local conservé hors du dépôt.")


if __name__ == "__main__":
    main()