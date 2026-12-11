import json
import unittest
from datetime import date
from unittest.mock import patch

from scripts import ingest_roic as ingest


class RoicIngestionTests(unittest.TestCase):
    def test_only_fresh_verified_isin_instruments_are_selected(self):
        document = {"instruments": [
            {"isin": "NL0006294274", "pea_status": "eligible", "pea_checked_at": "2026-11-20"},
            {"isin": "US0378331005", "pea_status": "unverified", "pea_checked_at": "2026-11-20"},
            {"isin": "FR0000000000", "pea_status": "eligible", "pea_checked_at": "2026-01-01"},
        ]}
        selected = ingest.verified_instruments(document, date(2026, 11, 26))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["isin"], "NL0006294274")

    def test_resolve_ticker_requires_exact_listed_stock_and_prefers_primary(self):
        payload = {"data": [
            {"isin": None, "type": "stock", "status": "listed", "symbol": "PAR:UNKNOWN", "is_primary": True},
            {"isin": "FR0000000001", "type": "stock", "status": "listed", "symbol": "PAR:AAA", "is_primary": False},
            {"isin": "FR0000000001", "type": "stock", "status": "listed", "symbol": "EURONEXT:AAA", "is_primary": True},
            {"isin": "FR0000000001", "type": "stock", "status": "delisted", "symbol": "OLD:AAA", "is_primary": True},
            {"isin": "FR0000000002", "type": "stock", "status": "listed", "symbol": "PAR:OTHER", "is_primary": True},
        ]}
        with patch.object(ingest, "request_json", return_value=payload) as request:
            self.assertEqual(ingest.resolve_ticker("FR0000000001"), "EURONEXT:AAA")
        self.assertEqual(request.call_args.args[1]["search_by"], "isin")

    def test_latest_roic_uses_latest_period_and_preserves_percent_units(self):
        payload = {"data": [
            {"period_end_date": "2024-12-31", "return_on_inv_capital": 18.5},
            {"period_end_date": "2025-12-31", "return_on_inv_capital": 22.75},
        ]}
        self.assertEqual(ingest.latest_roic(payload), (22.75, "2025-12-31"))

    def test_update_sets_roic_provenance_without_replacing_other_provider(self):
        item = {"isin": "FR0000000001", "provider": "Yahoo Finance (yfinance)"}
        with patch.object(ingest, "resolve_ticker", return_value="EURONEXT:AAA"), patch.object(
            ingest,
            "request_json",
            return_value={"data": [{"period_end_date": "2025-12-31", "return_on_inv_capital": 17.2}]},
        ):
            ingest.update_instrument(item, "2026-11-26T00:00:00+00:00")
        self.assertEqual(item["roic_pct"], 17.2)
        self.assertEqual(item["roic_period_end_date"], "2025-12-31")
        self.assertEqual(item["roic_provider"], "ROIC.ai")
        self.assertEqual(item["provider"], "Yahoo Finance (yfinance)")

    def test_api_key_is_sent_in_bearer_header_not_url(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"data": []}'

        with patch.object(ingest, "API_KEY", "test-secret"), patch.object(
            ingest, "_last_request_started", 0.0
        ), patch.object(ingest, "urlopen", return_value=FakeResponse()) as urlopen:
            self.assertEqual(ingest.request_json("tickers/search", {"query": "ABC"}), {"data": []})
        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-secret")
        self.assertNotIn("test-secret", request.full_url)


if __name__ == "__main__":
    unittest.main()