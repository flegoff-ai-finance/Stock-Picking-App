#!/usr/bin/env python3
"""Enrich verified PEA pilot securities with ROIC.ai's reported ROIC ratio."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "technical_screener.json"
BASE_URL = "https://api.roic.ai/v3.0.0"
API_KEY = os.environ.get("ROIC_API_KEY", "").strip()
ISIN_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{10}")
MIN_REQUEST_INTERVAL_SECONDS = 12.1
_last_request_started = 0.0


def as_float(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def verified_instruments(document, today=None):
    today = today or date.today()
    result = []
    for item in document.get("instruments", []):
        try:
            checked = date.fromisoformat(str(item.get("pea_checked_at", "")))
            age = (today - checked).days
            if (
                item.get("pea_status") == "eligible"
                and ISIN_RE.fullmatch(str(item.get("isin", "")))
                and 0 <= age <= 90
            ):
                result.append(item)
        except ValueError:
            continue
    return result


def request_json(path, params=None):
    global _last_request_started
    if not API_KEY:
        raise RuntimeError("ROIC_API_KEY is missing")
    elapsed = time.monotonic() - _last_request_started
    if _last_request_started and elapsed < MIN_REQUEST_INTERVAL_SECONDS:
        time.sleep(MIN_REQUEST_INTERVAL_SECONDS - elapsed)
    url = f"{BASE_URL}/{path}"
    if params:
        url = f"{url}?{urlencode(params)}"
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Accept": "application/json",
            "User-Agent": "PEA-Stock-Picking-App/1.0",
        },
    )
    _last_request_started = time.monotonic()
    try:
        with urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"ROIC.ai request failed for {path}: {exc}") from exc
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(f"ROIC.ai returned an error for {path}: {data['error']}")
    return data


def resolve_ticker(isin):
    payload = request_json(
        "tickers/search",
        {"query": isin, "search_by": "isin", "limit": 100},
    )
    candidates = [
        ticker for ticker in payload.get("data", [])
        if str(ticker.get("isin") or "").upper() == isin.upper()
        and ticker.get("type") == "stock"
        and ticker.get("status") == "listed"
        and ticker.get("symbol")
    ]
    if not candidates:
        raise RuntimeError(f"ROIC.ai has no listed stock matching ISIN {isin}")
    candidates.sort(key=lambda ticker: not ticker.get("is_primary", False))
    return candidates[0]["symbol"]


def latest_roic(payload):
    rows = payload.get("data", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list) or not rows:
        return None, None
    row = max(rows, key=lambda value: str(value.get("period_end_date", "")))
    return as_float(row.get("return_on_inv_capital")), row.get("period_end_date")


def update_instrument(item, retrieved_at):
    symbol = resolve_ticker(item["isin"])
    identifier = quote(symbol, safe=":")
    ratios = request_json(
        f"fundamental/ratios/profitability/{identifier}",
        {"period_type": "annual", "order": "desc", "limit": 5},
    )
    roic, period_end_date = latest_roic(ratios)
    item["roic_pct"] = roic
    item["roic_period_end_date"] = period_end_date
    item["roic_provider"] = "ROIC.ai"
    item["roic_provider_symbol"] = symbol
    item["roic_retrieved_at_utc"] = retrieved_at
    item.pop("roic_provider_error", None)


def main():
    if not API_KEY:
        print("ROIC_API_KEY is missing; no data was changed.", file=sys.stderr)
        return 2
    if not DATA.exists():
        print(f"Missing input registry: {DATA}", file=sys.stderr)
        return 2

    document = json.loads(DATA.read_text(encoding="utf-8"))
    instruments = verified_instruments(document)
    retrieved_at = datetime.now(timezone.utc).isoformat()
    errors = []
    for item in instruments:
        try:
            update_instrument(item, retrieved_at)
        except Exception as exc:
            item["roic_provider"] = "ROIC.ai"
            item["roic_provider_error"] = str(exc)[:240]
            errors.append({"isin": item["isin"], "error": str(exc)[:240]})

    document["roic_api_retrieved_at_utc"] = retrieved_at
    document["roic_data_count"] = sum(
        1 for item in instruments if as_float(item.get("roic_pct")) is not None
    )
    document["roic_provider_errors"] = errors
    DATA.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"ROIC.ai refresh complete: {document['roic_data_count']}/{len(instruments)} "
        f"verified PEA instruments have ROIC; {len(errors)} errors."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())