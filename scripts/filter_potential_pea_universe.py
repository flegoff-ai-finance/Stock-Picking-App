#!/usr/bin/env python3
"""First-pass PEA perimeter screen; never treats this as legal confirmation.

Keeps issuers whose discovery metadata places them in the EU/EEA. ISIN-prefix
mismatches are retained but flagged for identity/instrument review. It does not
infer corporate tax status, ordinary-share status, or SIIC/REIT treatment.
"""
from __future__ import annotations
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "discovery_universe.csv"
OUTPUT = ROOT / "data" / "pea_potential_universe.csv"
EU_EEA = {
    "Austria":"AT","Belgium":"BE","Bulgaria":"BG","Croatia":"HR","Cyprus":"CY",
    "Czech Republic":"CZ","Denmark":"DK","Estonia":"EE","Finland":"FI","France":"FR",
    "Germany":"DE","Greece":"GR","Hungary":"HU","Iceland":"IS","Ireland":"IE",
    "Italy":"IT","Latvia":"LV","Liechtenstein":"LI","Lithuania":"LT","Luxembourg":"LU",
    "Malta":"MT","Netherlands":"NL","Norway":"NO","Poland":"PL","Portugal":"PT",
    "Romania":"RO","Slovakia":"SK","Slovenia":"SI","Spain":"ES","Sweden":"SE",
}

def screen(row):
    country = (row.get("issuer_country") or "").strip()
    iso = EU_EEA.get(country)
    if not iso:
        return "excluded_country", "Issuer country outside EU/EEA perimeter or unknown."
    note = ("Issuer country metadata is in EU/EEA; corporate tax status and exact "
            "instrument eligibility remain unverified.")
    isin_prefix = (row.get("isin") or "")[:2].upper()
    status = "potential_pea"
    if isin_prefix and isin_prefix != iso:
        status = "manual_review_identity"
        note += (" ISIN prefix differs from issuer_country metadata; verify "
                 "instrument/issuer mapping (not an automatic legal exclusion).")
    if "real estate" in (row.get("sector") or "").lower():
        note += (" Real-estate issuer: check SIIC/REIT tax regime and legal status.")
    return status, note

def main():
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        row["pea_first_pass_status"], row["pea_first_pass_note"] = screen(row)
    fields = list(rows[0]) if rows else []
    with OUTPUT.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    counts = {}
    for row in rows:
        key = row["pea_first_pass_status"]
        counts[key] = counts.get(key, 0) + 1
    print(f"PEA first pass: {len(rows)} rows; " +
          ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    print("This is a candidate screen, not an eligibility certificate.")

if __name__ == "__main__":
    main()
