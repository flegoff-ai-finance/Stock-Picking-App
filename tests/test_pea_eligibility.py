import csv
import unittest
from datetime import date, timedelta
from pathlib import Path

from scripts.pea_eligibility import assess_panel, classify_review


class PeaEligibilityTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 7)
        self.panel_item = {
            "candidate_id": "fd:FR0000121014",
            "name": "LVMH",
            "ticker": "MC.PA",
            "isin": "FR0000121014",
        }
        self.valid = {
            "candidate_id": "fd:FR0000121014",
            "name": "LVMH",
            "ticker": "MC.PA",
            "isin": "FR0000121014",
            "decision": "confirmed_eligible",
            "basis": "legal_conditions",
            "decision_source_type": "regulator_primary",
            "decision_source_url": "https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000051218125",
            "decision_source_date": self.today.isoformat(),
            "issuer_country_iso2": "FR",
            "issuer_source_url": "https://www.lvmh.com/investors/",
            "corporate_tax_status": "confirmed",
            "tax_source_url": "https://www.lvmh.com/investors/",
            "instrument_type": "ordinary_share",
            "instrument_source_url": "https://live.euronext.com/en/product/equities/FR0000121014-XPAR",
            "reviewed_by": "reviewer",
            "reviewed_at": self.today.isoformat(),
            "notes": "",
        }

    def test_explicit_broker_eligibility_can_confirm_exact_listing(self):
        review = {
            **self.valid,
            "basis": "broker_explicit",
            "decision_source_type": "broker_security_page",
            "decision_source_url": "https://www.example-broker.fr/security/FR0000121014",
        }
        result = classify_review(self.panel_item, review, self.today)
        self.assertEqual(result["status"], "confirmed_eligible")
        self.assertEqual(result["source_urls"][0], review["decision_source_url"])

    def test_legal_path_requires_all_conditions_and_primary_sources(self):
        self.assertEqual(classify_review(self.panel_item, self.valid, self.today)["status"], "confirmed_eligible")
        missing_tax = {**self.valid, "tax_source_url": ""}
        self.assertEqual(classify_review(self.panel_item, missing_tax, self.today)["status"], "unverified")
        non_primary_decision = {**self.valid, "decision_source_type": "third_party_directory"}
        self.assertEqual(classify_review(self.panel_item, non_primary_decision, self.today)["status"], "unverified")
        nonordinary = {**self.valid, "instrument_type": "preferred_share"}
        self.assertEqual(classify_review(self.panel_item, nonordinary, self.today)["status"], "unverified")

    def test_country_alone_never_confirms_eligibility(self):
        review = {"issuer_country_iso2":"FR", "ticker":"MC.PA", "isin":"FR0000121014"}
        result = classify_review(self.panel_item, review, self.today)
        self.assertEqual(result["status"], "unverified")

    def test_confirmed_noneligible_requires_broker_or_documented_legal_contradiction(self):
        review = {
            **self.valid,
            "decision": "confirmed_not_eligible",
            "basis": "legal_contradiction",
            "issuer_country_iso2": "US",
            "issuer_source_url": "https://www.example.com/issuer-domicile",
        }
        result = classify_review(self.panel_item, review, self.today)
        self.assertEqual(result["status"], "confirmed_not_eligible")
        unsupported = {**review, "issuer_source_url": ""}
        self.assertEqual(classify_review(self.panel_item, unsupported, self.today)["status"], "unverified")

    def test_ticker_isin_mismatch_expired_source_and_duplicate_are_unverified(self):
        self.assertEqual(classify_review(self.panel_item, {**self.valid, "ticker":"OTHER.PA"}, self.today)["status"], "unverified")
        expired = {**self.valid, "reviewed_at":(self.today - timedelta(days=91)).isoformat()}
        self.assertEqual(classify_review(self.panel_item, expired, self.today)["status"], "unverified")
        self.assertEqual(classify_review(self.panel_item, self.valid, self.today, duplicate=True)["status"], "unverified")

    def test_current_30_stock_panel_remains_unverified_without_review_evidence(self):
        panel_path = Path(__file__).resolve().parents[1] / "data" / "financial_selection_panel.json"
        if not panel_path.exists():
            self.skipTest("Generate the bounded 30-company panel first")
        import json
        panel = json.loads(panel_path.read_text(encoding="utf-8"))
        template = Path(__file__).resolve().parents[1] / "data" / "pea_eligibility_evidence.csv"
        audit = assess_panel(panel["instruments"], template, self.today)
        self.assertEqual(audit["counts"], {
            "sample_size": 30,
            "confirmed_eligible": 0,
            "confirmed_not_eligible": 0,
            "unverified": 30,
        })
        self.assertTrue(all(item["status"] == "unverified" for item in audit["instruments"]))


if __name__ == "__main__":
    unittest.main()
