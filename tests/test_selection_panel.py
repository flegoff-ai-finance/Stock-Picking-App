import csv
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import refresh_selection_panel
from scripts.refresh_selection_panel import (
    CACHE_TTL_HOURS,
    DISCOVERY_CSV,
    MANDATORY,
    OUTPUT_PATH,
    cache_is_fresh,
    _name_similarity,
    pea_status_for,
    select_panel,
)


class SelectionPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with DISCOVERY_CSV.open(encoding="utf-8-sig", newline="") as stream:
            cls.discovery_rows = list(csv.DictReader(stream))

    def test_selects_exactly_30_with_required_isin_ticker_pairs(self):
        panel = select_panel(self.discovery_rows)
        self.assertEqual(len(panel), 30)
        self.assertEqual(len({row["ticker"] for row in panel}), 30)
        for _name, ticker, isin in MANDATORY:
            self.assertTrue(any(row["ticker"] == ticker and row["isin"] == isin for row in panel))

    def test_sample_preserves_market_cap_strata(self):
        panel = select_panel(self.discovery_rows)
        counts = {}
        for row in panel:
            counts[row["market_cap"]] = counts.get(row["market_cap"], 0) + 1
        self.assertEqual(counts, {
            "Mega Cap": 6,
            "Large Cap": 8,
            "Nano Cap": 2,
            "Micro Cap": 3,
            "Small Cap": 5,
            "Mid Cap": 6,
        })

    def test_cache_ttl_is_bounded_and_rejects_future_timestamps(self):
        now = datetime.now(timezone.utc)
        fresh = {"retrieved_at_utc": (now - timedelta(hours=CACHE_TTL_HOURS - 1)).isoformat()}
        stale = {"retrieved_at_utc": (now - timedelta(hours=CACHE_TTL_HOURS + 1)).isoformat()}
        future = {"retrieved_at_utc": (now + timedelta(minutes=1)).isoformat()}
        self.assertTrue(cache_is_fresh(fresh, now))
        self.assertFalse(cache_is_fresh(stale, now))
        self.assertFalse(cache_is_fresh(future, now))

    def test_pea_status_requires_recent_verified_registry_entry(self):
        today = datetime.now(timezone.utc).date()
        instrument = {"isin": "FR0000000001"}
        registry = {"FR0000000001": {"pea_status": "eligible", "pea_checked_at": today.isoformat()}}
        self.assertEqual(pea_status_for(instrument, registry, today)["status"], "eligible")
        registry["FR0000000001"]["pea_checked_at"] = (today - timedelta(days=91)).isoformat()
        self.assertEqual(pea_status_for(instrument, registry, today)["status"], "stale")
        self.assertEqual(pea_status_for(instrument, {}, today)["status"], "not_verified")

    def test_company_name_matching_ignores_accents_and_legal_suffixes(self):
        self.assertEqual(_name_similarity("L'Oreal S.A.", "L'Oréal S.A."), 1.0)

    def test_generated_panel_is_bounded_and_contains_explainable_scores(self):
        if not OUTPUT_PATH.exists():
            self.skipTest("Run scripts/refresh_selection_panel.py to generate the 30-company panel")
        panel = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(panel["sample_size"], 30)
        self.assertEqual(len(panel["instruments"]), 30)
        self.assertIn("growth_quality", panel["strategies"])
        self.assertIn("high_potential", panel["strategies"])
        for result in panel["strategies"].values():
            self.assertLessEqual(len(result["ranked"]), 25)
            for row in result["ranked"]:
                self.assertGreaterEqual(row["score"], 0)
                self.assertLessEqual(row["score"], 100)
                self.assertTrue(row["factors"])
                self.assertIn("pea_verified", row)

    def test_offline_refresh_never_calls_yahoo_for_stale_or_missing_cache(self):
        panel = select_panel(self.discovery_rows)
        now = datetime.now(timezone.utc)
        stale_entry = {
            "source": panel[0],
            "retrieved_at_utc": (now - timedelta(days=3)).isoformat(),
            "request_status": {}, "errors": [], "info": {},
            "income_statement": [], "balance_sheet": [], "cash_flow": [],
            "price_history": [], "estimates": {},
        }
        with tempfile.TemporaryDirectory() as folder:
            cache_path = Path(folder) / "cache.json"
            output_path = Path(folder) / "panel.json"
            cache_path.write_text(json.dumps({
                "sample_tickers": [row["ticker"] for row in panel],
                "instruments": {panel[0]["ticker"]: stale_entry},
                "risk_free_rates": {},
            }), encoding="utf-8")
            with patch.object(refresh_selection_panel, "CACHE_PATH", cache_path), \
                 patch.object(refresh_selection_panel, "OUTPUT_PATH", output_path), \
                 patch.object(refresh_selection_panel, "fetch_one", side_effect=AssertionError("offline mode attempted Yahoo")):
                result = refresh_selection_panel.refresh(force=True, offline=True)
                self.assertEqual(result["sample_size"], 30)
                self.assertTrue(output_path.exists())
                self.assertEqual(result["counts"]["logical_yahoo_requests"], 0)


if __name__ == "__main__":
    unittest.main()
