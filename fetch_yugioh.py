"""
Fetch Yu-Gi-Oh cards from YGOPRODeck API and store in SQLite.
FREE API, no auth required.

API: https://db.ygoprodeck.com/api/v7/cardinfo.php

Usage:
    python3 fetch_yugioh.py              # Fetch all cards (12,000+)
    python3 fetch_yugioh.py --limit 500  # Fetch first N cards
"""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

import httpx

DB_PATH = Path(__file__).parent / "pokemon.db"
API_URL = "https://db.ygoprodeck.com/api/v7/cardinfo.php"


def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def ensure_card_type_column():
    """Add card_type column if it doesn't exist."""
    conn = get_db()
    cols = [row[1] for row in conn.execute("PRAGMA table_info(cards)").fetchall()]
    if "card_type" not in cols:
        conn.execute("ALTER TABLE cards ADD COLUMN card_type TEXT DEFAULT 'pokemon'")
        conn.commit()
        print("Added card_type column, set existing cards to 'pokemon'")
    conn.close()


def fetch_all_cards():
    """Fetch all Yu-Gi-Oh cards from the API."""
    print("Fetching Yu-Gi-Oh cards from YGOPRODeck API...")
    try:
        resp = httpx.get(API_URL, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        cards = data.get("data", [])
        print(f"Fetched {len(cards)} cards from API")
        return cards
    except Exception as e:
        print(f"ERROR fetching cards: {e}")
        return []


def store_cards(cards: list, limit: int = 0):
    """Store Yu-Gi-Oh cards in the SQLite database."""
    conn = get_db()
    stored = 0

    if limit > 0:
        cards = cards[:limit]

    for card in cards:
        card_id = f"ygo-{card['id']}"
        name = card.get("name", "Unknown")

        # Get the first card set for set info
        card_sets = card.get("card_sets", [])
        set_name = card_sets[0].get("set_name", "") if card_sets else ""
        set_code = card_sets[0].get("set_code", "") if card_sets else ""
        set_rarity = card_sets[0].get("set_rarity", "") if card_sets else ""

        # Card type info
        card_type = card.get("type", "")
        race = card.get("race", "")
        attribute = card.get("attribute", "")

        # Prices from TCGPlayer
        card_prices = card.get("card_prices", [{}])
        prices = card_prices[0] if card_prices else {}
        price_market = float(prices.get("tcgplayer_price", 0)) or None
        price_low = float(prices.get("ebay_price", 0)) or None
        price_mid = float(prices.get("amazon_price", 0)) or None
        price_high = float(prices.get("cardmarket_price", 0)) or None

        # Images
        card_images = card.get("card_images", [{}])
        img = card_images[0] if card_images else {}
        image_small = img.get("image_url_small", "")
        image_large = img.get("image_url", "")

        # HP = ATK for monsters
        atk = card.get("atk")
        hp_val = atk if atk is not None and atk >= 0 else None

        # Types as JSON array
        types_list = []
        if attribute:
            types_list.append(attribute)
        if race:
            types_list.append(race)
        types_json = json.dumps(types_list) if types_list else None

        try:
            conn.execute("""
                INSERT OR REPLACE INTO cards
                (id, name, name_th, set_id, set_name, number, rarity, supertype,
                 types, hp, image_small, image_large, artist,
                 price_low, price_mid, price_high, price_market, card_type, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'yugioh', CURRENT_TIMESTAMP)
            """, (
                card_id,
                name,
                None,
                set_code,
                set_name,
                str(card.get("id", "")),
                set_rarity or card.get("rarity", ""),
                card_type,  # Monster/Spell/Trap as supertype
                types_json,
                hp_val,
                image_small,
                image_large,
                None,  # No artist info
                price_low,
                price_mid,
                price_high,
                price_market,
            ))
            stored += 1
        except Exception as e:
            print(f"  Error storing {name}: {e}")
            continue

        if stored % 1000 == 0:
            conn.commit()
            print(f"  Stored {stored} cards...")

    conn.commit()
    conn.close()
    return stored


def main():
    parser = argparse.ArgumentParser(description="Fetch Yu-Gi-Oh cards from YGOPRODeck API")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of cards to fetch (0=all)")
    args = parser.parse_args()

    ensure_card_type_column()

    cards = fetch_all_cards()
    if not cards:
        print("No cards fetched. Exiting.")
        sys.exit(1)

    stored = store_cards(cards, limit=args.limit)

    # Summary
    conn = get_db()
    ygo_total = conn.execute("SELECT COUNT(*) FROM cards WHERE card_type = 'yugioh'").fetchone()[0]
    ygo_priced = conn.execute("SELECT COUNT(*) FROM cards WHERE card_type = 'yugioh' AND price_market IS NOT NULL").fetchone()[0]
    conn.close()

    print(f"\n{'='*50}")
    print(f"DONE! Stored {stored} Yu-Gi-Oh cards")
    print(f"Total Yu-Gi-Oh in DB: {ygo_total}")
    print(f"With prices: {ygo_priced}")
    print(f"Database: {DB_PATH}")


if __name__ == "__main__":
    main()
