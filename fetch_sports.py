"""
Sports Cards — Sample placeholder data for CardVault
Adds NBA, Football/Soccer, and Baseball sample cards.
"""

import sqlite3
import uuid
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).parent / "pokemon.db"


def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


NBA_CARDS = [
    {"name": "LeBron James", "rarity": "Legendary", "price_market": 250.00, "price_low": 180.00, "price_mid": 220.00, "price_high": 350.00, "set_name": "2023-24 Prizm", "number": "1"},
    {"name": "Stephen Curry", "rarity": "Ultra Rare", "price_market": 180.00, "price_low": 120.00, "price_mid": 160.00, "price_high": 280.00, "set_name": "2023-24 Prizm", "number": "2"},
    {"name": "Giannis Antetokounmpo", "rarity": "Ultra Rare", "price_market": 120.00, "price_low": 80.00, "price_mid": 100.00, "price_high": 180.00, "set_name": "2023-24 Prizm", "number": "3"},
    {"name": "Luka Doncic", "rarity": "Ultra Rare", "price_market": 150.00, "price_low": 100.00, "price_mid": 130.00, "price_high": 220.00, "set_name": "2023-24 Prizm", "number": "4"},
    {"name": "Nikola Jokic", "rarity": "Rare", "price_market": 95.00, "price_low": 60.00, "price_mid": 80.00, "price_high": 140.00, "set_name": "2023-24 Prizm", "number": "5"},
    {"name": "Kevin Durant", "rarity": "Rare", "price_market": 110.00, "price_low": 70.00, "price_mid": 90.00, "price_high": 160.00, "set_name": "2023-24 Select", "number": "6"},
    {"name": "Jayson Tatum", "rarity": "Rare", "price_market": 85.00, "price_low": 55.00, "price_mid": 70.00, "price_high": 120.00, "set_name": "2023-24 Select", "number": "7"},
    {"name": "Victor Wembanyama", "rarity": "Legendary", "price_market": 320.00, "price_low": 220.00, "price_mid": 280.00, "price_high": 500.00, "set_name": "2023-24 Prizm Rookie", "number": "8"},
    {"name": "Anthony Edwards", "rarity": "Ultra Rare", "price_market": 130.00, "price_low": 85.00, "price_mid": 110.00, "price_high": 190.00, "set_name": "2023-24 Select", "number": "9"},
    {"name": "Joel Embiid", "rarity": "Rare", "price_market": 75.00, "price_low": 50.00, "price_mid": 65.00, "price_high": 110.00, "set_name": "2023-24 Select", "number": "10"},
]

FOOTBALL_CARDS = [
    {"name": "Lionel Messi", "rarity": "Legendary", "price_market": 300.00, "price_low": 200.00, "price_mid": 260.00, "price_high": 450.00, "set_name": "2023-24 Topps Chrome", "number": "1"},
    {"name": "Cristiano Ronaldo", "rarity": "Legendary", "price_market": 280.00, "price_low": 190.00, "price_mid": 240.00, "price_high": 400.00, "set_name": "2023-24 Topps Chrome", "number": "2"},
    {"name": "Kylian Mbappe", "rarity": "Ultra Rare", "price_market": 200.00, "price_low": 140.00, "price_mid": 170.00, "price_high": 300.00, "set_name": "2023-24 Topps Chrome", "number": "3"},
    {"name": "Erling Haaland", "rarity": "Ultra Rare", "price_market": 220.00, "price_low": 150.00, "price_mid": 190.00, "price_high": 320.00, "set_name": "2023-24 Topps Chrome", "number": "4"},
    {"name": "Jude Bellingham", "rarity": "Ultra Rare", "price_market": 180.00, "price_low": 120.00, "price_mid": 155.00, "price_high": 260.00, "set_name": "2023-24 Topps Finest", "number": "5"},
    {"name": "Vinicius Jr", "rarity": "Rare", "price_market": 130.00, "price_low": 85.00, "price_mid": 110.00, "price_high": 190.00, "set_name": "2023-24 Topps Finest", "number": "6"},
    {"name": "Bukayo Saka", "rarity": "Rare", "price_market": 95.00, "price_low": 60.00, "price_mid": 80.00, "price_high": 140.00, "set_name": "2023-24 Topps Finest", "number": "7"},
    {"name": "Lamine Yamal", "rarity": "Legendary", "price_market": 250.00, "price_low": 170.00, "price_mid": 220.00, "price_high": 380.00, "set_name": "2023-24 Topps Chrome Rookie", "number": "8"},
    {"name": "Pedri", "rarity": "Rare", "price_market": 85.00, "price_low": 55.00, "price_mid": 70.00, "price_high": 125.00, "set_name": "2023-24 Topps Finest", "number": "9"},
    {"name": "Phil Foden", "rarity": "Rare", "price_market": 90.00, "price_low": 58.00, "price_mid": 75.00, "price_high": 130.00, "set_name": "2023-24 Topps Finest", "number": "10"},
]

BASEBALL_CARDS = [
    {"name": "Shohei Ohtani", "rarity": "Legendary", "price_market": 350.00, "price_low": 250.00, "price_mid": 300.00, "price_high": 500.00, "set_name": "2024 Topps Series 1", "number": "1"},
    {"name": "Mike Trout", "rarity": "Ultra Rare", "price_market": 200.00, "price_low": 140.00, "price_mid": 170.00, "price_high": 280.00, "set_name": "2024 Topps Series 1", "number": "2"},
    {"name": "Aaron Judge", "rarity": "Ultra Rare", "price_market": 180.00, "price_low": 120.00, "price_mid": 155.00, "price_high": 260.00, "set_name": "2024 Topps Series 1", "number": "3"},
    {"name": "Mookie Betts", "rarity": "Rare", "price_market": 110.00, "price_low": 70.00, "price_mid": 90.00, "price_high": 160.00, "set_name": "2024 Topps Chrome", "number": "4"},
    {"name": "Ronald Acuna Jr", "rarity": "Ultra Rare", "price_market": 160.00, "price_low": 105.00, "price_mid": 135.00, "price_high": 230.00, "set_name": "2024 Topps Chrome", "number": "5"},
    {"name": "Juan Soto", "rarity": "Rare", "price_market": 130.00, "price_low": 85.00, "price_mid": 110.00, "price_high": 190.00, "set_name": "2024 Topps Chrome", "number": "6"},
    {"name": "Freddie Freeman", "rarity": "Rare", "price_market": 85.00, "price_low": 55.00, "price_mid": 70.00, "price_high": 125.00, "set_name": "2024 Topps Series 1", "number": "7"},
    {"name": "Corey Seager", "rarity": "Rare", "price_market": 75.00, "price_low": 48.00, "price_mid": 62.00, "price_high": 110.00, "set_name": "2024 Topps Chrome", "number": "8"},
    {"name": "Julio Rodriguez", "rarity": "Ultra Rare", "price_market": 170.00, "price_low": 115.00, "price_mid": 145.00, "price_high": 245.00, "set_name": "2024 Topps Chrome Rookie", "number": "9"},
    {"name": "Yoshinobu Yamamoto", "rarity": "Rare", "price_market": 140.00, "price_low": 90.00, "price_mid": 115.00, "price_high": 200.00, "set_name": "2024 Topps Chrome Rookie", "number": "10"},
]


def insert_sports_cards():
    conn = get_db()
    now = datetime.now().isoformat()

    categories = [
        ("nba", NBA_CARDS),
        ("football", FOOTBALL_CARDS),
        ("baseball", BASEBALL_CARDS),
    ]

    total_inserted = 0

    for card_type, cards in categories:
        for card in cards:
            card_id = f"sports-{card_type}-{card['name'].lower().replace(' ', '-')}"

            # Skip if already exists
            existing = conn.execute("SELECT id FROM cards WHERE id = ?", (card_id,)).fetchone()
            if existing:
                print(f"  [skip] {card_id} already exists")
                continue

            # Use a basketball/football/baseball emoji placeholder image
            if card_type == "nba":
                placeholder_img = "https://placehold.co/245x342/1A1A2E/FF5BA3?text=" + card["name"].replace(" ", "+")
            elif card_type == "football":
                placeholder_img = "https://placehold.co/245x342/1A1A2E/10B981?text=" + card["name"].replace(" ", "+")
            else:
                placeholder_img = "https://placehold.co/245x342/1A1A2E/FBBF24?text=" + card["name"].replace(" ", "+")

            conn.execute("""
                INSERT INTO cards (id, name, set_id, set_name, number, rarity, supertype,
                                   image_small, image_large, price_low, price_mid, price_high,
                                   price_market, updated_at, card_type, language)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                card_id,
                card["name"],
                f"sports-{card_type}",
                card["set_name"],
                card["number"],
                card["rarity"],
                card_type.upper(),
                placeholder_img,
                placeholder_img,
                card["price_low"],
                card["price_mid"],
                card["price_high"],
                card["price_market"],
                now,
                card_type,
                "en",
            ))
            total_inserted += 1
            print(f"  [+] {card_id}: ${card['price_market']}")

    conn.commit()

    # Print summary
    for card_type, _ in categories:
        count = conn.execute("SELECT COUNT(*) FROM cards WHERE card_type = ?", (card_type,)).fetchone()[0]
        print(f"\n{card_type.upper()} cards in DB: {count}")

    total = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    print(f"\nTotal cards in DB: {total}")
    print(f"New cards inserted: {total_inserted}")

    conn.close()


if __name__ == "__main__":
    print("=== Sports Cards Importer ===\n")
    insert_sports_cards()
    print("\nDone!")
