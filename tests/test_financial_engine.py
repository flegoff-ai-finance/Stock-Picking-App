import math
import unittest
from datetime import date, timedelta

from scripts.financial_engine import (
    CALCULATED,
    IMPOSSIBLE,
    NOT_APPLICABLE,
    UNAVAILABLE,
    calculate_metrics,
    score_panel,
)


def industrial_instrument():
    years = [2025, 2024, 2023, 2022, 2021]
    revenues = [200.0, 180.0, 160.0, 140.0, 126.0]
    ebit_values = [30.0, 27.0, 24.0, 21.0, 18.75]
    income = []
    balance = []
    cash_flow = []
    for index, year in enumerate(years):
        period = f"{year}-12-31"
        income.append({
            "period_end_date": period,
            "revenue": revenues[index],
            "operating_income": ebit_values[index],
            "ebitda": 35.0 - index,
            "net_income": 20.0 - index,
            "pretax_income": 25.0 - index,
            "tax_provision": 5.0 - index * 0.2,
            "tax_rate": 0.2,
            "eps": 4.0 - index * 0.2,
        })
        balance.append({
            "period_end_date": period,
            "total_assets": 150.0,
            "total_liabilities": 50.0,
            "total_equity": 100.0,
            "total_debt": 50.0,
            "cash": 20.0,
        })
        cash_flow.append({
            "period_end_date": period,
            "operating_cash_flow": 25.0,
            "capex": -10.0,
            "net_income": 20.0 - index,
        })
    price_history = []
    current_price = 100.0
    start = date(2022, 12, 8)
    risk_free = {}
    for index in range(800):
        observed = start + timedelta(days=index)
        current_price *= 1.001 if index % 2 else 1.002
        price_history.append({"date": observed.isoformat(), "adjusted_close": current_price})
        risk_free[observed.isoformat()] = 2.0
    return {
        "name": "Example Industrial",
        "ticker": "EX.PA",
        "isin": "FR0000000001",
        "sector": "Industrials",
        "industry": "Machinery",
        "price_currency": "EUR",
        "retrieved_at_utc": "2026-12-07T00:00:00+00:00",
        "info": {"forward_pe": 20.0, "financial_currency": "EUR", "symbol": "EX.PA", "name": "Example Industrial"},
        "estimates": {"+1y": 0.12, "+5y": 0.10},
        "income_statement": income,
        "balance_sheet": balance,
        "cash_flow": cash_flow,
        "price_history": price_history,
        "risk_free_rates": risk_free,
    }


class FinancialMetricTests(unittest.TestCase):
    def test_growth_fcf_roic_leverage_and_peg_formulas(self):
        instrument = industrial_instrument()
        metrics = calculate_metrics(instrument, instrument["risk_free_rates"])
        self.assertAlmostEqual(metrics["revenue_cagr_3y_pct"]["value"], ((200 / 140) ** (1 / 3) - 1) * 100)
        self.assertAlmostEqual(metrics["operating_income_cagr_3y_pct"]["value"], ((30 / 21) ** (1 / 3) - 1) * 100)
        self.assertAlmostEqual(metrics["operating_margin_pct"]["value"], 15.0)
        self.assertEqual(metrics["fcf"]["value"], 15.0)
        self.assertAlmostEqual(metrics["fcf_margin_pct"]["value"], 7.5)
        self.assertAlmostEqual(metrics["roic_pct"]["value"], 30 * (1 - 0.2) / (50 + 100 - 20) * 100)
        self.assertAlmostEqual(metrics["net_debt_to_ebitda"]["value"], 30 / 35)
        self.assertEqual(metrics["revenue_latest"]["value"], 200.0)
        self.assertEqual(metrics["capex_latest"]["value"], -10.0)
        self.assertEqual(metrics["forward_pe"]["value"], 20.0)
        self.assertAlmostEqual(metrics["peg"]["value"], 20 / 10)
        self.assertEqual(metrics["peg"]["status"], CALCULATED)

    def test_sharpe_uses_last_three_years_and_aligned_risk_free_rate(self):
        instrument = industrial_instrument()
        metrics = calculate_metrics(instrument, instrument["risk_free_rates"])
        self.assertEqual(metrics["sharpe_3y"]["status"], CALCULATED)
        self.assertTrue(math.isfinite(metrics["sharpe_3y"]["value"]))
        self.assertIsNotNone(metrics["sharpe_3y"]["period_end_date"])

    def test_missing_and_zero_are_not_conflated(self):
        instrument = industrial_instrument()
        instrument["income_statement"][0]["revenue"] = 0
        instrument["cash_flow"][0]["capex"] = 0
        instrument["income_statement"][0]["operating_income"] = None
        metrics = calculate_metrics(instrument, instrument["risk_free_rates"])
        self.assertEqual(metrics["revenue_cagr_3y_pct"]["status"], IMPOSSIBLE)
        self.assertEqual(metrics["operating_margin_pct"]["status"], UNAVAILABLE)
        self.assertEqual(metrics["fcf"]["value"], 25.0)
        self.assertEqual(metrics["fcf"]["status"], CALCULATED)

    def test_invalid_denominators_are_reported_as_impossible(self):
        instrument = industrial_instrument()
        instrument["income_statement"][0]["ebitda"] = 0
        instrument["balance_sheet"][0]["total_equity"] = -40
        metrics = calculate_metrics(instrument, instrument["risk_free_rates"])
        self.assertEqual(metrics["net_debt_to_ebitda"]["status"], IMPOSSIBLE)
        self.assertEqual(metrics["roic_pct"]["status"], IMPOSSIBLE)

    def test_financial_sector_does_not_use_industrial_ratios(self):
        instrument = industrial_instrument()
        instrument["sector"] = "Financials"
        instrument["industry"] = "Banks"
        metrics = calculate_metrics(instrument, instrument["risk_free_rates"])
        for key in ("operating_margin_pct", "fcf", "fcf_margin_pct", "roic_pct", "net_debt_to_ebitda"):
            self.assertEqual(metrics[key]["status"], NOT_APPLICABLE, key)
        self.assertEqual(metrics["roe_pct"]["status"], CALCULATED)

    def test_sharpe_without_matching_risk_free_currency_is_unavailable(self):
        instrument = industrial_instrument()
        instrument["price_currency"] = "SEK"
        metrics = calculate_metrics(instrument, instrument["risk_free_rates"])
        self.assertEqual(metrics["sharpe_3y"]["status"], UNAVAILABLE)

    def test_strategy_scores_explain_exclusions_and_are_bounded(self):
        first = industrial_instrument()
        second = industrial_instrument()
        second.update({"name": "Second", "ticker": "SE.PA", "isin": "FR0000000002"})
        second["info"]["symbol"] = "SE.PA"
        second["info"]["name"] = "Second"
        first["metrics"] = calculate_metrics(first, first["risk_free_rates"])
        second["metrics"] = calculate_metrics(second, second["risk_free_rates"])
        panel = score_panel([first, second])
        quality = panel["growth_quality"]
        potential = panel["high_potential"]
        self.assertEqual(quality["eligible_count"], 2)
        self.assertEqual(potential["eligible_count"], 2)
        self.assertEqual(quality["ranked"][0]["peer_group"], "industrials")
        self.assertEqual(quality["ranked"][0]["covered_weight_pct"], 100.0)
        self.assertTrue(all(0 <= row["score"] <= 100 for row in quality["ranked"]))
        self.assertTrue(all(row["pea_status"] == "unknown" for row in potential["ranked"]))

    def test_strategy_weights_total_one_hundred_and_require_eighty_percent_coverage(self):
        from scripts.financial_engine import STRATEGY_CONFIG
        for strategy in STRATEGY_CONFIG.values():
            self.assertEqual(sum(strategy["weights"].values()), 100)
            self.assertEqual(sum(strategy["financial_weights"].values()), 100)
            self.assertEqual(strategy["minimum_weight_pct"], 80)

    def test_growth_quality_rejects_negative_revenue_growth(self):
        instrument = industrial_instrument()
        instrument["metrics"] = calculate_metrics(instrument, instrument["risk_free_rates"])
        instrument["metrics"]["revenue_cagr_3y_pct"]["value"] = -2.0
        result = score_panel([instrument])["growth_quality"]["all"][0]
        self.assertFalse(result["eligible"])
        self.assertTrue(any("négative ou nulle" in reason for reason in result["exclusion_reasons"]))

    def test_growth_quality_has_fixed_weight_missing_data_penalty(self):
        first = industrial_instrument()
        second = industrial_instrument()
        second.update({"name": "Second", "ticker": "SE.PA", "isin": "FR0000000002"})
        second["info"]["symbol"] = "SE.PA"
        second["info"]["name"] = "Second"
        for instrument in (first, second):
            instrument["metrics"] = calculate_metrics(instrument, instrument["risk_free_rates"])
        first["metrics"]["operating_margin_stability_3y_pct"] = {"value": None, "status": UNAVAILABLE, "reason": "missing"}
        result = score_panel([first, second])["growth_quality"]["all"]
        first_row = next(row for row in result if row["ticker"] == first["ticker"])
        second_row = next(row for row in result if row["ticker"] == second["ticker"])
        self.assertLessEqual(first_row["score"], second_row["score"])

    def test_growth_quality_rejects_recurring_negative_fcf(self):
        instrument = industrial_instrument()
        for row in instrument["cash_flow"][:3]:
            row["operating_cash_flow"] = 5.0
            row["capex"] = -10.0
        instrument["metrics"] = calculate_metrics(instrument, instrument["risk_free_rates"])
        self.assertEqual(instrument["metrics"]["fcf_negative_years_3y"]["value"], 3)
        result = score_panel([instrument])["growth_quality"]["all"][0]
        self.assertFalse(result["eligible"])
        self.assertTrue(any("FCF négatif" in reason for reason in result["exclusion_reasons"]))

    def test_quality_rejects_missing_mandatory_growth(self):
        instrument = industrial_instrument()
        instrument["metrics"] = calculate_metrics(instrument, instrument["risk_free_rates"])
        instrument["metrics"]["revenue_cagr_3y_pct"] = {
            "value": None, "status": UNAVAILABLE, "reason": "not present"
        }
        result = score_panel([instrument])["growth_quality"]["all"][0]
        self.assertFalse(result["eligible"])
        self.assertTrue(any("croissance du chiffre" in reason.casefold() for reason in result["exclusion_reasons"]))


if __name__ == "__main__":
    unittest.main()
