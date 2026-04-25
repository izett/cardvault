"""
Fetch Pokemon cards from the Pokemon TCG API and store in SQLite.
Free API, no auth required.

Usage:
    python3 fetch_cards.py              # Fetch top sets
    python3 fetch_cards.py --all        # Fetch all sets (slow)
    python3 fetch_cards.py --set sv1    # Fetch specific set
"""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

import httpx

DB_PATH = Path(__file__).parent / "pokemon.db"
API_BASE = "https://api.pokemontcg.io/v2"

# Top sets to fetch for MVP
TOP_SETS = [
    "sv1",    # Scarlet & Violet
    "sv2",    # Paldea Evolved
    "sv3",    # Obsidian Flames
    "sv3pt5",  # 151
    "sv4",    # Paradox Rift
    "sv4pt5",  # Paldean Fates
    "sv5",    # Temporal Forces
    "sv6",    # Twilight Masquerade
    "sv6pt5",  # Shrouded Fable
    "sv7",    # Stellar Crown
    "sv8",    # Surging Sparks
    "sv8pt5",  # Prismatic Evolutions
    "swsh1",  # Sword & Shield Base
    "swsh12pt5", # Crown Zenith
    "cel25",  # Celebrations
    "sm12",   # Cosmic Eclipse
    "xy12",   # Evolutions
]


def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS cards (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        name_th TEXT,
        set_id TEXT,
        set_name TEXT,
        number TEXT,
        rarity TEXT,
        supertype TEXT,
        types TEXT,
        hp INTEGER,
        image_small TEXT,
        image_large TEXT,
        artist TEXT,
        price_low REAL,
        price_mid REAL,
        price_high REAL,
        price_market REAL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_cards_name ON cards(name);
    CREATE INDEX IF NOT EXISTS idx_cards_set ON cards(set_id);
    CREATE INDEX IF NOT EXISTS idx_cards_rarity ON cards(rarity);
    """)
    conn.commit()
    conn.close()


def fetch_set_cards(set_id: str) -> list:
    """Fetch all cards for a given set from the Pokemon TCG API."""
    cards = []
    page = 1
    page_size = 250

    while True:
        url = f"{API_BASE}/cards"
        params = {
            "q": f"set.id:{set_id}",
            "page": page,
            "pageSize": page_size,
        }

        try:
            resp = httpx.get(url, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  ERROR fetching page {page}: {e}")
            break

        batch = data.get("data", [])
        if not batch:
            break

        cards.extend(batch)
        total = data.get("totalCount", 0)
        print(f"  Fetched page {page}: {len(batch)} cards (total so far: {len(cards)}/{total})")

        if len(cards) >= total:
            break

        page += 1
        time.sleep(0.5)  # Be nice to the API

    return cards


def extract_prices(card_data: dict) -> dict:
    """Extract TCGPlayer prices from card data."""
    tcgplayer = card_data.get("tcgplayer", {})
    prices = tcgplayer.get("prices", {})

    # Try different price categories
    for price_type in ["holofoil", "reverseHolofoil", "normal", "1stEditionHolofoil", "unlimitedHolofoil"]:
        if price_type in prices:
            p = prices[price_type]
            return {
                "price_low": p.get("low"),
                "price_mid": p.get("mid"),
                "price_high": p.get("high"),
                "price_market": p.get("market"),
            }

    return {"price_low": None, "price_mid": None, "price_high": None, "price_market": None}


def store_cards(cards: list):
    """Store cards in SQLite database."""
    conn = get_db()
    stored = 0

    for card in cards:
        prices = extract_prices(card)
        types = json.dumps(card.get("types", [])) if card.get("types") else None

        try:
            hp_val = int(card.get("hp", 0)) if card.get("hp") else None
        except (ValueError, TypeError):
            hp_val = None

        images = card.get("images", {})

        conn.execute("""
            INSERT OR REPLACE INTO cards
            (id, name, name_th, set_id, set_name, number, rarity, supertype,
             types, hp, image_small, image_large, artist,
             price_low, price_mid, price_high, price_market, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (
            card["id"],
            card["name"],
            None,  # name_th — not available from this API
            card.get("set", {}).get("id"),
            card.get("set", {}).get("name"),
            card.get("number"),
            card.get("rarity"),
            card.get("supertype"),
            types,
            hp_val,
            images.get("small"),
            images.get("large"),
            card.get("artist"),
            prices["price_low"],
            prices["price_mid"],
            prices["price_high"],
            prices["price_market"],
        ))
        stored += 1

    conn.commit()
    conn.close()
    return stored


def fetch_all_sets() -> list:
    """Fetch all available sets from the API."""
    try:
        resp = httpx.get(f"{API_BASE}/sets", params={"orderBy": "-releaseDate"}, timeout=30)
        resp.raise_for_status()
        return resp.json().get("data", [])
    except Exception as e:
        print(f"ERROR fetching sets: {e}")
        return []


def main():
    parser = argparse.ArgumentParser(description="Fetch Pokemon cards from TCG API")
    parser.add_argument("--all", action="store_true", help="Fetch all sets")
    parser.add_argument("--set", type=str, help="Fetch specific set by ID")
    args = parser.parse_args()

    init_db()

    if args.set:
        sets_to_fetch = [args.set]
        print(f"Fetching set: {args.set}")
    elif args.all:
        all_sets = fetch_all_sets()
        sets_to_fetch = [s["id"] for s in all_sets]
        print(f"Fetching ALL {len(sets_to_fetch)} sets")
    else:
        sets_to_fetch = TOP_SETS
        print(f"Fetching top {len(sets_to_fetch)} sets")

    total_cards = 0
    for i, set_id in enumerate(sets_to_fetch, 1):
        print(f"\n[{i}/{len(sets_to_fetch)}] Fetching set: {set_id}")
        cards = fetch_set_cards(set_id)
        if cards:
            stored = store_cards(cards)
            total_cards += stored
            print(f"  Stored {stored} cards")
        else:
            print(f"  No cards found for set {set_id}")
        time.sleep(1)  # Rate limit between sets

    # Summary
    conn = get_db()
    db_total = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    with_prices = conn.execute("SELECT COUNT(*) FROM cards WHERE price_market IS NOT NULL").fetchone()[0]
    conn.close()

    print(f"\n{'='*50}")
    print(f"DONE! Fetched {total_cards} cards this run")
    print(f"Total cards in DB: {db_total}")
    print(f"Cards with prices: {with_prices}")
    print(f"Database: {DB_PATH}")


if __name__ == "__main__":
    main()
