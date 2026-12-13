"""Pure financial calculations and sample-panel strategy scoring."""
from __future__ import annotations

import math
import statistics
from bisect import bisect_right
from datetime import date, datetime, timedelta

CALCULATED = "calculated"
UNAVAILABLE = "unavailable"
NOT_APPLICABLE = "not_applicable"
IMPOSSIBLE = "impossible"

STRATEGY_CONFIG = {
    "growth_quality": {
        "label": "Growth Quality",
        "weights": {
            "revenue_cagr_3y_pct": 20,
            "eps_cagr_3y_pct": 15,
            "roic_pct": 20,
            "operating_margin_pct": 15,
            "fcf_margin_pct": 15,
            "net_debt_to_ebitda": 10,
            "operating_margin_stability_3y_pct": 5,
        },
        "financial_weights": {
            "revenue_cagr_3y_pct": 20,
            "net_income_cagr_3y_pct": 25,
            "roe_pct": 25,
            "eps_growth_1y_pct": 15,
            "eps_growth_5y_pct": 15,
        },
        "minimum_factors": 5,
        "financial_minimum_factors": 4,
        "minimum_weight_pct": 80,
    },
    "high_potential": {
        "label": "Fort potentiel",
        "weights": {
            "revenue_cagr_3y_pct": 20,
            "revenue_acceleration_3y_pp": 15,
            "eps_growth_5y_pct": 20,
            "operating_income_cagr_3y_pct": 15,
            "operating_margin_pct": 10,
            "peg": 10,
            "roic_pct": 10,
        },
        "financial_weights": {
            "revenue_cagr_3y_pct": 20,
            "net_income_cagr_3y_pct": 20,
            "eps_growth_5y_pct": 20,
            "roe_pct": 20,
            "peg": 10,
            "eps_growth_1y_pct": 10,
        },
        "minimum_factors": 5,
        "financial_minimum_factors": 5,
        "minimum_weight_pct": 80,
    },
}

LOWER_IS_BETTER = {"net_debt_to_ebitda", "peg", "operating_margin_stability_3y_pct"}
FINANCIAL_SECTOR_TERMS = ("bank", "insurance", "insurer", "financials", "diversified financial")
BANK_TERMS = ("bank", "banks", "banking")
INSURANCE_TERMS = ("insurance", "insurer", "insurers")

PIPELINE_CONFIG = {
    "first_screen_max": 150,
    "strategic_review_max": 25,
    "virtual_portfolio_min": 5,
    "virtual_portfolio_max": 10,
}


def as_number(value):
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def metric(value=None, status=CALCULATED, reason=None, period_end_date=None, source=None):
    return {
        "value": value,
        "status": status,
        "reason": reason,
        "period_end_date": period_end_date,
        "source": source,
    }


def _period(row):
    value = row.get("period_end_date") or row.get("date")
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _rows_by_period(rows):
    output = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        period = _period(row)
        if period:
            output[period.isoformat()] = row
    return dict(sorted(output.items(), reverse=True))


def _find_period(period_maps, preferred_period):
    if all(preferred_period in mapping for mapping in period_maps):
        return preferred_period
    return None


def _value(row, key):
    return as_number(row.get(key)) if isinstance(row, dict) else None


def _input_metric(row, key, period=None, source="Yahoo Finance via yfinance"):
    value = _value(row, key)
    if value is None:
        return metric(status=UNAVAILABLE, reason=f"Champ {key} absent", period_end_date=period, source=source)
    return metric(value, period_end_date=period, source=source)


def _cagr(rows, key, years=3):
    periods = _rows_by_period(rows)
    if not periods:
        return metric(status=UNAVAILABLE, reason="Historique annuel indisponible")
    newest_period, newest_row = next(iter(periods.items()))
    newest_value = _value(newest_row, key)
    newest_date = date.fromisoformat(newest_period)
    target_year = newest_date.year - years
    older_period = next((period for period in periods if date.fromisoformat(period).year == target_year), None)
    if older_period is None:
        return metric(status=UNAVAILABLE, reason=f"Exercice de référence à {years} ans absent", period_end_date=newest_period)
    older_value = _value(periods[older_period], key)
    if newest_value is None or older_value is None:
        return metric(status=UNAVAILABLE, reason=f"{key} absent sur un exercice requis", period_end_date=newest_period)
    if newest_value <= 0 or older_value <= 0:
        return metric(status=IMPOSSIBLE, reason="Le CAGR exige des valeurs initiale et finale strictement positives", period_end_date=newest_period)
    return metric(((newest_value / older_value) ** (1 / years) - 1) * 100, period_end_date=newest_period)


def _aligned_row(period_map, period):
    return period_map.get(period)


def _positive_ratio(numerator, denominator, label, period, percentage=False):
    if numerator is None or denominator is None:
        return metric(status=UNAVAILABLE, reason=f"Données nécessaires à {label} absentes", period_end_date=period)
    if denominator == 0:
        return metric(status=IMPOSSIBLE, reason=f"Dénominateur nul pour {label}", period_end_date=period)
    value = numerator / denominator
    if percentage:
        value *= 100
    return metric(value, period_end_date=period)


def _sharpe(price_history, risk_free_rates, currency, risk_free_currency="EUR", years=3):
    if str(currency or "").upper() != str(risk_free_currency).upper():
        return metric(status=UNAVAILABLE, reason=f"Taux sans risque {risk_free_currency} incompatible avec {currency or 'devise inconnue'}")
    if not risk_free_rates:
        return metric(status=UNAVAILABLE, reason="Série de taux sans risque absente")
    points = []
    for row in price_history or []:
        try:
            price_date = date.fromisoformat(str(row.get("date"))[:10])
        except (TypeError, ValueError):
            continue
        close = as_number(row.get("adjusted_close"))
        if close is not None and close > 0:
            points.append((price_date, close))
    points.sort()
    if len(points) < 2:
        return metric(status=UNAVAILABLE, reason="Historique de cours insuffisant")
    latest_date = points[-1][0]
    start_date = latest_date - timedelta(days=round(years * 365.25))
    points = [(day, close) for day, close in points if day >= start_date]
    if len(points) < 200:
        return metric(status=UNAVAILABLE, reason=f"Moins de 200 séances sur la fenêtre de {years} ans")
    rates = {}
    for observed_date, rate in risk_free_rates.items():
        try:
            key = date.fromisoformat(str(observed_date)[:10])
        except (TypeError, ValueError):
            continue
        value = as_number(rate)
        if value is not None:
            rates[key] = value
    rate_dates = sorted(rates)
    if not rate_dates:
        return metric(status=UNAVAILABLE, reason="Aucun taux sans risque valide")
    excess = []
    for (prior_date, prior_close), (current_date, current_close) in zip(points, points[1:]):
        rate_index = bisect_right(rate_dates, current_date) - 1
        if rate_index < 0:
            continue
        daily_rf = rates[rate_dates[rate_index]] / 100 / 360
        excess.append(current_close / prior_close - 1 - daily_rf)
    if len(excess) < 200:
        return metric(status=UNAVAILABLE, reason="Moins de 200 rendements excédentaires alignés")
    deviation = statistics.stdev(excess)
    if deviation == 0:
        return metric(status=IMPOSSIBLE, reason="Volatilité nulle : Sharpe indéfini", period_end_date=latest_date.isoformat())
    return metric(statistics.mean(excess) / deviation * (252 ** 0.5), period_end_date=latest_date.isoformat())


def calculate_metrics(instrument, risk_free_rates=None, risk_free_currency="EUR"):
    """Calculate consistently defined ratios from normalized annual statements."""
    income = _rows_by_period(instrument.get("income_statement", []))
    balance = _rows_by_period(instrument.get("balance_sheet", []))
    cashflow = _rows_by_period(instrument.get("cash_flow", []))
    info = instrument.get("info") or {}
    estimates = instrument.get("estimates") or {}
    sector_text = " ".join((str(instrument.get("sector") or ""), str(instrument.get("industry") or ""))).casefold()
    financial_sector = any(term in sector_text for term in FINANCIAL_SECTOR_TERMS)

    metrics = {
        "revenue_cagr_3y_pct": _cagr(list(income.values()), "revenue"),
        "operating_income_cagr_3y_pct": _cagr(list(income.values()), "operating_income"),
        "net_income_cagr_3y_pct": _cagr(list(income.values()), "net_income"),
        "eps_cagr_3y_pct": _cagr(list(income.values()), "eps"),
    }

    # Nombre d'exercices avec FCF négatif sur les trois derniers exercices disponibles.
    fcf_history = []
    for period, income_row in list(income.items())[:3]:
        cashflow_row = cashflow.get(period)
        cfo = _value(cashflow_row, "operating_cash_flow")
        capex = _value(cashflow_row, "capex")
        if cfo is not None and capex is not None:
            fcf_history.append(cfo - abs(capex))
    if len(fcf_history) == 3:
        metrics["fcf_negative_years_3y"] = metric(sum(value < 0 for value in fcf_history), period_end_date=next(iter(income)))
    else:
        metrics["fcf_negative_years_3y"] = metric(status=UNAVAILABLE, reason="Trois exercices de flux de trésorerie complets requis")

    # Accélération : croissance du CA sur le dernier exercice moins celle de l'exercice précédent.
    revenue_periods = list(_rows_by_period(list(income.values())).items())
    if len(revenue_periods) >= 3:
        (latest_date, latest_row), (prior_date, prior_row), (older_date, older_row) = revenue_periods[:3]
        latest_revenue, prior_revenue, older_revenue = (_value(row, "revenue") for row in (latest_row, prior_row, older_row))
        if all(value is not None and value > 0 for value in (latest_revenue, prior_revenue, older_revenue)):
            latest_growth = (latest_revenue / prior_revenue - 1) * 100
            prior_growth = (prior_revenue / older_revenue - 1) * 100
            metrics["revenue_acceleration_3y_pp"] = metric(latest_growth - prior_growth, period_end_date=latest_date)
        else:
            metrics["revenue_acceleration_3y_pp"] = metric(status=IMPOSSIBLE, reason="Accélération impossible avec des chiffres d'affaires nuls ou négatifs", period_end_date=latest_date)
    else:
        metrics["revenue_acceleration_3y_pp"] = metric(status=UNAVAILABLE, reason="Trois exercices de chiffre d'affaires requis")

    # Stabilité de marge : écart-type des marges EBIT annuelles sur les quatre derniers exercices.
    margin_values = []
    for period, row in revenue_periods[:4]:
        revenue_value = _value(row, "revenue")
        ebit_value = _value(row, "operating_income")
        if revenue_value is not None and revenue_value > 0 and ebit_value is not None:
            margin_values.append(ebit_value / revenue_value * 100)
    if len(margin_values) >= 3:
        metrics["operating_margin_stability_3y_pct"] = metric(statistics.pstdev(margin_values), period_end_date=revenue_periods[0][0])
    else:
        metrics["operating_margin_stability_3y_pct"] = metric(status=UNAVAILABLE, reason="Au moins trois marges opérationnelles annuelles sont requises")
    if not income:
        latest_period = None
        latest_income = latest_balance = latest_cashflow = None
    else:
        latest_period = next(iter(income))
        latest_income = income[latest_period]
        latest_balance = _aligned_row(balance, latest_period)
        latest_cashflow = _aligned_row(cashflow, latest_period)

    latest_fields = (
        ("revenue_latest", latest_income, "revenue"),
        ("operating_income_latest", latest_income, "operating_income"),
        ("ebitda_latest", latest_income, "ebitda"),
        ("net_income_latest", latest_income, "net_income"),
        ("assets_latest", latest_balance, "total_assets"),
        ("total_liabilities_latest", latest_balance, "total_liabilities"),
        ("total_equity_latest", latest_balance, "total_equity"),
        ("total_debt_latest", latest_balance, "total_debt"),
        ("cash_latest", latest_balance, "cash"),
        ("operating_cash_flow_latest", latest_cashflow, "operating_cash_flow"),
        ("capex_latest", latest_cashflow, "capex"),
    )
    for metric_name, statement_row, field_name in latest_fields:
        metrics[metric_name] = _input_metric(statement_row, field_name, latest_period)
    forward_pe = as_number(info.get("forward_pe"))
    metrics["forward_pe"] = metric(
        forward_pe,
        CALCULATED if forward_pe is not None else UNAVAILABLE,
        None if forward_pe is not None else "PER prévisionnel absent",
        latest_period,
        "Yahoo Finance",
    )

    if financial_sector:
        metrics["operating_margin_pct"] = metric(status=NOT_APPLICABLE, reason="Marge opérationnelle industrielle non appliquée au secteur financier", period_end_date=latest_period)
        metrics["fcf"] = metric(status=NOT_APPLICABLE, reason="FCF opérationnel standard non pertinent pour banques/assurances", period_end_date=latest_period)
        metrics["fcf_margin_pct"] = metric(status=NOT_APPLICABLE, reason="Marge FCF opérationnelle non pertinente pour banques/assurances", period_end_date=latest_period)
        metrics["roic_pct"] = metric(status=NOT_APPLICABLE, reason="Capital investi industriel non appliqué au secteur financier", period_end_date=latest_period)
        metrics["net_debt_to_ebitda"] = metric(status=NOT_APPLICABLE, reason="Dette nette/EBITDA non appliquée au secteur financier", period_end_date=latest_period)
    else:
        revenue = _value(latest_income, "revenue")
        ebit = _value(latest_income, "operating_income")
        metrics["operating_margin_pct"] = _positive_ratio(ebit, revenue, "marge opérationnelle", latest_period, percentage=True)

        cfo = _value(latest_cashflow, "operating_cash_flow")
        capex = _value(latest_cashflow, "capex")
        if cfo is None or capex is None:
            metrics["fcf"] = metric(status=UNAVAILABLE, reason="Flux opérationnels ou Capex absents", period_end_date=latest_period)
        else:
            metrics["fcf"] = metric(cfo - abs(capex), period_end_date=latest_period)
        fcf_value = metrics["fcf"]["value"]
        metrics["fcf_margin_pct"] = _positive_ratio(fcf_value, revenue, "marge FCF", latest_period, percentage=True)

        debt = _value(latest_balance, "total_debt")
        cash = _value(latest_balance, "cash")
        ebitda = _value(latest_income, "ebitda")
        if debt is None or cash is None:
            metrics["net_debt_to_ebitda"] = metric(status=UNAVAILABLE, reason="Dette financière ou trésorerie absente", period_end_date=latest_period)
        elif ebitda is None:
            metrics["net_debt_to_ebitda"] = metric(status=UNAVAILABLE, reason="EBITDA absent", period_end_date=latest_period)
        elif ebitda <= 0:
            metrics["net_debt_to_ebitda"] = metric(status=IMPOSSIBLE, reason="EBITDA nul ou négatif", period_end_date=latest_period)
        else:
            metrics["net_debt_to_ebitda"] = metric((debt - cash) / ebitda, period_end_date=latest_period)

        equity = _value(latest_balance, "total_equity")
        pretax = _value(latest_income, "pretax_income")
        tax = _value(latest_income, "tax_provision")
        explicit_tax_rate = _value(latest_income, "tax_rate")
        if ebit is None or debt is None or cash is None or equity is None:
            metrics["roic_pct"] = metric(status=UNAVAILABLE, reason="EBIT, dette, capitaux propres ou trésorerie absents", period_end_date=latest_period)
        elif debt + equity - cash <= 0:
            metrics["roic_pct"] = metric(status=IMPOSSIBLE, reason="Capital investi nul ou négatif", period_end_date=latest_period)
        else:
            tax_rate = explicit_tax_rate
            if tax_rate is not None and abs(tax_rate) > 1:
                tax_rate /= 100
            if tax_rate is None and tax is not None and pretax is not None and pretax > 0:
                tax_rate = tax / pretax
            if tax_rate is None:
                metrics["roic_pct"] = metric(status=UNAVAILABLE, reason="Taux d’impôt effectif absent", period_end_date=latest_period)
            else:
                invested_capital = debt + equity - cash
                metrics["roic_pct"] = metric(ebit * (1 - tax_rate) / invested_capital * 100, period_end_date=latest_period)

    for key, source in (("eps_growth_1y_pct", "+1y"), ("eps_growth_5y_pct", "+5y")):
        value = as_number(estimates.get(source))
        if value is None:
            metrics[key] = metric(status=UNAVAILABLE, reason=f"Estimation Yahoo {source} indisponible")
        else:
            metrics[key] = metric(value * 100 if abs(value) <= 1 else value, source="Yahoo Finance estimates")

    for metric_result in metrics.values():
        if isinstance(metric_result, dict) and metric_result.get("source") is None:
            metric_result["source"] = "Calcul interne depuis Yahoo Finance via yfinance"

    forward_pe = as_number(info.get("forward_pe"))
    growth_5y = metrics["eps_growth_5y_pct"]["value"]
    if forward_pe is None or growth_5y is None:
        metrics["peg"] = metric(status=UNAVAILABLE, reason="PER prévisionnel ou croissance BPA 5 ans absent")
    elif forward_pe <= 0 or growth_5y <= 0:
        metrics["peg"] = metric(status=IMPOSSIBLE, reason="PEG classique exige PER et croissance BPA strictement positifs")
    else:
        metrics["peg"] = metric(forward_pe / growth_5y, source="Yahoo Finance")

    metrics["sharpe_3y"] = _sharpe(
        instrument.get("price_history", []),
        risk_free_rates or {},
        instrument.get("price_currency"),
        risk_free_currency,
    )
    if financial_sector:
        net_income = _value(latest_income, "net_income")
        equity = _value(latest_balance, "total_equity")
        metrics["roe_pct"] = _positive_ratio(net_income, equity, "ROE", latest_period, percentage=True)
    else:
        metrics["roe_pct"] = _positive_ratio(
            _value(latest_income, "net_income"),
            _value(latest_balance, "total_equity"),
            "ROE", latest_period, percentage=True,
        )

    for metric_result in metrics.values():
        if isinstance(metric_result, dict) and metric_result.get("source") is None:
            metric_result["source"] = "Calcul interne depuis Yahoo Finance via yfinance"

    quality_periods = []
    for period, income_row in income.items():
        balance_row = balance.get(period)
        assets = _value(balance_row, "total_assets")
        liabilities = _value(balance_row, "total_liabilities")
        equity = _value(balance_row, "total_equity")
        if assets is not None and liabilities is not None and equity is not None:
            denominator = max(abs(assets), 1.0)
            quality_periods.append({
                "period_end_date": period,
                "balance_identity_ok": abs(assets - liabilities - equity) / denominator <= 0.02,
            })
    metrics["quality_checks"] = {
        "balance_identity": quality_periods,
        "financial_currency": info.get("financial_currency"),
        "price_currency": instrument.get("price_currency"),
        "currency_match": bool(info.get("financial_currency") and instrument.get("price_currency") and info.get("financial_currency") == instrument.get("price_currency")),
        "ticker_match": bool(info.get("symbol") and info.get("symbol").upper() == str(instrument.get("ticker", "")).upper()),
        "name_match": bool(info.get("name")),
    }
    return metrics


def _metric_value(metrics, name):
    item = metrics.get(name) or {}
    return as_number(item.get("value")) if item.get("status") == CALCULATED else None


def _percentile(values, value, lower_is_better=False):
    ordered = sorted(item for item in values if item is not None)
    if value is None or not ordered:
        return None
    if len(ordered) == 1:
        score = 50.0
    else:
        below = sum(item < value for item in ordered)
        equal = sum(item == value for item in ordered)
        score = 100 * (below + (equal - 1) / 2) / (len(ordered) - 1)
    return 100 - score if lower_is_better else score


def _peer_group(instrument):
    sector = str(instrument.get("sector") or "").casefold().strip()
    industry = str(instrument.get("industry") or "").casefold().strip()
    combined = f"{sector} {industry}"
    if any(term in combined for term in BANK_TERMS):
        return "bank"
    if any(term in combined for term in INSURANCE_TERMS):
        return "insurance"
    if any(term in combined for term in FINANCIAL_SECTOR_TERMS):
        return "financial_other"
    return sector or "unknown"


def score_panel(instruments, config=None):
    """Rank strategies by sector peers; missing secondary factors reduce the score."""
    config = config or STRATEGY_CONFIG
    output = {}
    for strategy_key, strategy_config in config.items():
        rows = []
        for instrument in instruments:
            metrics = instrument.get("metrics") or {}
            sector = " ".join((str(instrument.get("sector") or ""), str(instrument.get("industry") or ""))).casefold()
            is_financial = any(term in sector for term in FINANCIAL_SECTOR_TERMS)
            weights = strategy_config.get("financial_weights", strategy_config["weights"]) if is_financial else strategy_config["weights"]
            minimum_factors = strategy_config.get("financial_minimum_factors", strategy_config["minimum_factors"]) if is_financial else strategy_config["minimum_factors"]
            available = {key: _metric_value(metrics, key) for key in weights}
            present_weight = sum(weights[key] for key, value in available.items() if value is not None)
            present_count = sum(value is not None for value in available.values())
            reasons = []
            if present_count < minimum_factors:
                reasons.append(f"Données disponibles pour {present_count}/{minimum_factors} facteurs minimum")
            if present_weight < strategy_config["minimum_weight_pct"]:
                reasons.append(f"Poids documenté {present_weight:.0f}% < {strategy_config['minimum_weight_pct']}% requis")

            if strategy_key == "growth_quality":
                revenue_growth = available.get("revenue_cagr_3y_pct")
                if revenue_growth is None:
                    reasons.append("Croissance du chiffre d’affaires obligatoire indisponible")
                elif revenue_growth <= 0:
                    reasons.append("Croissance du chiffre d’affaires négative ou nulle sur trois ans")
                if is_financial:
                    if available.get("roe_pct") is None:
                        reasons.append("ROE obligatoire pour le profil financier")
                elif available.get("roic_pct") is None and available.get("fcf_margin_pct") is None:
                    reasons.append("ROIC ou marge FCF obligatoire indisponible")
                fcf_negative_years = _metric_value(metrics, "fcf_negative_years_3y")
                if not is_financial and fcf_negative_years is not None and fcf_negative_years >= 2:
                    reasons.append("FCF négatif sur au moins deux des trois derniers exercices")
            else:
                revenue_growth = available.get("revenue_cagr_3y_pct")
                if revenue_growth is None:
                    reasons.append("Croissance du chiffre d’affaires obligatoire indisponible")
                growth_values = [
                    available.get("revenue_cagr_3y_pct"),
                    available.get("net_income_cagr_3y_pct") if is_financial else available.get("operating_income_cagr_3y_pct"),
                    available.get("eps_growth_5y_pct"),
                ]
                if not any(value is not None and value > 0 for value in growth_values):
                    reasons.append("Aucun indicateur de croissance positif disponible")

            checks = metrics.get("quality_checks") or {}
            if checks.get("currency_match") is False:
                reasons.append("Incohérence entre devise des états financiers et devise de cotation")
            if checks.get("ticker_match") is False or checks.get("name_match") is False:
                reasons.append("Contrôle d'identité du titre non conforme")
            balance_checks = checks.get("balance_identity") or []
            if any(item.get("balance_identity_ok") is False for item in balance_checks):
                reasons.append("Identité du bilan non respectée sur au moins un exercice")

            pea_status = instrument.get("pea_status", "unknown")
            peer_group = _peer_group(instrument)
            row = {
                "ticker": instrument.get("ticker"),
                "name": instrument.get("name"),
                "isin": instrument.get("isin"),
                "sector": instrument.get("sector"),
                "peer_group": peer_group,
                "pea_status": pea_status,
                "pea_verified": pea_status == "eligible" and bool(instrument.get("pea_checked_at")),
                "score": None,
                "rank": None,
                "eligible": not reasons,
                "exclusion_reasons": reasons,
                "covered_weight_pct": round(present_weight, 1),
                "factors": {},
                "missing_data": [],
                "last_updated_utc": instrument.get("retrieved_at_utc"),
            }
            peer_instruments = [other for other in instruments if _peer_group(other) == peer_group]
            for key, weight in weights.items():
                value = available[key]
                component_status = (metrics.get(key) or {}).get("status", UNAVAILABLE)
                component = _percentile(
                    [_metric_value(other.get("metrics") or {}, key) for other in peer_instruments],
                    value,
                    key in LOWER_IS_BETTER,
                )
                row["factors"][key] = {"value": value, "status": component_status, "weight_pct": weight, "subscore": component}
                if value is None:
                    row["missing_data"].append({"metric": key, "status": component_status, "reason": (metrics.get(key) or {}).get("reason")})
            if not reasons and present_weight:
                # Pondération fixe sur 100 : les facteurs manquants ne sont pas redistribués.
                row["score"] = round(sum(item["subscore"] * item["weight_pct"] for item in row["factors"].values() if item["subscore"] is not None) / 100, 2)
            rows.append(row)
        eligible_rows = sorted((row for row in rows if row["eligible"]), key=lambda row: (-row["score"], row["ticker"] or ""))
        for rank, row in enumerate(eligible_rows, 1):
            row["rank"] = rank
        output[strategy_key] = {
            "label": strategy_config["label"],
            "eligible_count": len(eligible_rows),
            "excluded_count": len(rows) - len(eligible_rows),
            "first_screen_max": PIPELINE_CONFIG["first_screen_max"],
            "first_screened": eligible_rows[:PIPELINE_CONFIG["first_screen_max"]],
            "ranked": eligible_rows[:PIPELINE_CONFIG["strategic_review_max"]],
            "all": sorted(rows, key=lambda row: (not row["eligible"], -(row["score"] or 0), row["ticker"] or "")),
        }
    return output