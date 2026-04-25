#!/usr/bin/env python3
"""
Import FB Group Prices into CardVault
=====================================

Reads a text file with format:
    card_name | price | group_name | date | condition

Examples:
    Charizard VMAX | 15000 | Pokemon TH Buy/Sell | 2026-04-01 | NM
    Pikachu VMAX | 3500 | การ์ดโปเกมอน ซื้อขาย | 2026-04-02 | LP
    Mewtwo GX | 800 | Pokemon Card Thailand

Fields after price are optional:
    - group_name defaults to "FB Group"
    - date defaults to today
    - condition defaults to empty

Usage:
    python3 import_fb_prices.py fb_prices.txt
    python3 import_fb_prices.py fb_prices.txt --api http://localhost:3200
"""

import sys
import json
import urllib.request
from datetime import datetime

DEFAULT_API = "http://localhost:3200"


def parse_file(filepath: str) -> list:
    items = []
    with open(filepath, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue

            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 2:
                print(f"  [SKIP] Line {lineno}: need at least 'card_name | price' — got: {line}")
                continue

            card_name = parts[0]
            try:
                price_thb = float(parts[1].replace(",", ""))
            except ValueError:
                print(f"  [SKIP] Line {lineno}: invalid price '{parts[1]}'")
                continue

            source_group = parts[2] if len(parts) > 2 and parts[2] else "FB Group"
            date_str = parts[3] if len(parts) > 3 and parts[3] else datetime.now().strftime("%Y-%m-%d")
            condition = parts[4] if len(parts) > 4 and parts[4] else None

            items.append({
                "card_name": card_name,
                "price_thb": price_thb,
                "source_group": source_group,
                "date": date_str,
                "condition": condition,
            })

    return items


def send_to_api(items: list, api_url: str):
    url = f"{api_url}/api/fb-prices"
    data = json.dumps(items).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read())
            print(f"  Imported: {result.get('imported', 0)} / {result.get('total_submitted', 0)}")
            return result
    except Exception as e:
        print(f"  ERROR: {e}")
        return None


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 import_fb_prices.py <file.txt> [--api URL]")
        print("\nFile format (pipe-separated):")
        print("  card_name | price_thb | group_name | date | condition")
        print("\nExample file content:")
        print("  Charizard VMAX | 15000 | Pokemon TH Buy/Sell | 2026-04-01 | NM")
        print("  Pikachu VMAX | 3500 | การ์ดโปเกมอน ซื้อขาย")
        sys.exit(1)

    filepath = sys.argv[1]
    api_url = DEFAULT_API

    if "--api" in sys.argv:
        idx = sys.argv.index("--api")
        if idx + 1 < len(sys.argv):
            api_url = sys.argv[idx + 1]

    print(f"Reading: {filepath}")
    items = parse_file(filepath)
    print(f"Parsed {len(items)} price entries")

    if not items:
        print("No valid entries found. Exiting.")
        sys.exit(0)

    print(f"\nSending to API: {api_url}")
    send_to_api(items, api_url)
    print("Done!")


if __name__ == "__main__":
    main()
