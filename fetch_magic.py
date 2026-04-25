"""
Fetch Magic: The Gathering cards from Scryfall API and store in SQLite.
FREE API, no auth required.

API: https://api.scryfall.com/
Rate limit: 50ms between requests

Usage:
    python3 fetch_magic.py              # Fetch recent sets (~5000 cards)
    python3 fetch_magic.py --all        # Fetch all cards (slow, 80,000+)
    python3 fetch_magic.py --set mid    # Fetch specific set
"""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

import httpx

DB_PATH = Path(__file__).parent / "pokemon.db"
SCRYFALL_API = "https://api.scryfall.com"

# Popular recent sets to fetch
TOP_SETS = [
    "otj",   # Outlaws of Thunder Junction
    "mkm",   # Murders at Karlov Manor
    "lci",   # Lost Caverns of Ixalan
    "woe",   # Wilds of Eldraine
    "mom",   # March of the Machine
    "one",   # Phyrexia: All Will Be One
    "bro",   # The Brothers' War
    "dmu",   # Dominaria United
    "snc",   # Streets of New Capenna
    "neo",   # Kamigawa: Neon Dynasty
    "vow",   # Innistrad: Crimson Vow
    "mid",   # Innistrad: Midnight Hunt
    "2xm",   # Double Masters
    "m21",   # Core Set 2021
]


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


def fetch_scryfall_search(query: str) -> list:
    """Fetch cards from Scryfall search API with pagination."""
    cards = []
    url = f"{SCRYFALL_API}/cards/search"
    params = {"q": query, "order": "name"}

    while url:
        try:
            if params:
                resp = httpx.get(url, params=params, timeout=30)
            else:
                resp = httpx.get(url, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                print(f"  No cards found for query: {query}")
                break
            print(f"  ERROR: {e}")
            break
        except Exception as e:
            print(f"  ERROR: {e}")
            break

        batch = data.get("data", [])
        cards.extend(batch)
        total = data.get("total_cards", len(cards))
        print(f"  Fetched {len(cards)}/{total} cards...")

        if data.get("has_more"):
            url = data.get("next_page")
            params = None  # next_page is a full URL
            time.sleep(0.1)  # Scryfall rate limit: 50-100ms
        else:
            break

    return cards


def store_cards(cards: list):
    """Store Magic cards in the SQLite database."""
    conn = get_db()
    stored = 0

    for card in cards:
        # Skip tokens and emblems for cleaner data
        layout = card.get("layout", "")
        if layout in ("token", "emblem", "art_series"):
            continue

        card_id = f"mtg-{card['id'][:12]}"  # Scryfall IDs are UUIDs, shorten
        name = card.get("name", "Unknown")

        # Set info
        set_code = card.get("set", "")
        set_name = card.get("set_name", "")

        # Collector number
        number = card.get("collector_number", "")

        # Rarity
        rarity_map = {"common": "Common", "uncommon": "Uncommon", "rare": "Rare", "mythic": "Mythic Rare"}
        rarity = rarity_map.get(card.get("rarity", ""), card.get("rarity", ""))

        # Type line as supertype
        type_line = card.get("type_line", "")

        # Colors as types
        colors = card.get("colors", [])
        color_names = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green"}
        types_list = [color_names.get(c, c) for c in colors]
        types_json = json.dumps(types_list) if types_list else None

        # Power/toughness - use power as HP equivalent
        power = card.get("power")
        hp_val = None
        if power and power.isdigit():
            hp_val = int(power)

        # Images
        image_uris = card.get("image_uris", {})
        # For double-faced cards, use card_faces
        if not image_uris and card.get("card_faces"):
            image_uris = card["card_faces"][0].get("image_uris", {})
        image_small = image_uris.get("small", "")
        image_large = image_uris.get("normal", "")

        # Artist
        artist = card.get("artist", "")

        # Prices (USD from Scryfall)
        prices = card.get("prices", {})
        price_usd = prices.get("usd")
        price_usd_foil = prices.get("usd_foil")
        price_market = float(price_usd) if price_usd else None
        price_high = float(price_usd_foil) if price_usd_foil else None
        price_low = price_market  # Scryfall doesn't have low/mid separate
        price_mid = price_market

        try:
            conn.execute("""
                INSERT OR REPLACE INTO cards
                (id, name, name_th, set_id, set_name, number, rarity, supertype,
                 types, hp, image_small, image_large, artist,
                 price_low, price_mid, price_high, price_market, card_type, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'magic', CURRENT_TIMESTAMP)
            """, (
                card_id,
                name,
                None,
                set_code,
                set_name,
                number,
                rarity,
                type_line,
                types_json,
                hp_val,
                image_small,
                image_large,
                artist,
                price_low,
                price_mid,
                price_high,
                price_market,
            ))
            stored += 1
        except Exception as e:
            print(f"  Error storing {name}: {e}")
            continue

        if stored % 500 == 0 and stored > 0:
            conn.commit()
            print(f"  Committed {stored} cards...")

    conn.commit()
    conn.close()
    return stored


def main():
    parser = argparse.ArgumentParser(description="Fetch Magic: The Gathering cards from Scryfall")
    parser.add_argument("--all", action="store_true", help="Fetch all cards (very slow, 80K+)")
    parser.add_argument("--set", type=str, help="Fetch specific set by code")
    args = parser.parse_args()

    ensure_card_type_column()

    total_stored = 0

    if args.set:
        print(f"Fetching Magic set: {args.set}")
        cards = fetch_scryfall_search(f"set:{args.set}")
        if cards:
            stored = store_cards(cards)
            total_stored += stored
            print(f"  Stored {stored} cards from {args.set}")
    elif args.all:
        # Fetch all unique cards
        print("Fetching ALL Magic cards (this will take a while)...")
        cards = fetch_scryfall_search("game:paper unique:cards")
        if cards:
            stored = store_cards(cards)
            total_stored += stored
    else:
        print(f"Fetching {len(TOP_SETS)} popular Magic sets...")
        for i, set_code in enumerate(TOP_SETS, 1):
            print(f"\n[{i}/{len(TOP_SETS)}] Fetching set: {set_code}")
            cards = fetch_scryfall_search(f"set:{set_code}")
            if cards:
                stored = store_cards(cards)
                total_stored += stored
                print(f"  Stored {stored} cards")
            time.sleep(0.2)

    # Summary
    conn = get_db()
    mtg_total = conn.execute("SELECT COUNT(*) FROM cards WHERE card_type = 'magic'").fetchone()[0]
    mtg_priced = conn.execute("SELECT COUNT(*) FROM cards WHERE card_type = 'magic' AND price_market IS NOT NULL").fetchone()[0]
    conn.close()

    print(f"\n{'='*50}")
    print(f"DONE! Stored {total_stored} Magic cards this run")
    print(f"Total Magic in DB: {mtg_total}")
    print(f"With prices: {mtg_priced}")
    print(f"Database: {DB_PATH}")


if __name__ == "__main__":
    main()
