"""
Multi-Card Trading Platform — Phase 3
FastAPI backend with SQLite + single-page Thai UI
Port: 3200

Supported card types:
- Pokemon, Yu-Gi-Oh, Magic: The Gathering, One Piece TCG
- Sports cards (placeholder structure)

Features:
- Multi-card-type browsing with type filter
- Price Alerts system
- Thai card names mapping (Pokemon)
- Portfolio value tracker with daily snapshots
- Price history tracking
"""

import asyncio
import json
import sqlite3
import os
import re
import time
import threading
import uuid
from datetime import datetime, date, timedelta
from pathlib import Path
from contextlib import asynccontextmanager

import ipaddress
import httpx
from fastapi import FastAPI, Query, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

DB_PATH = Path(__file__).parent / "pokemon.db"
DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
PRICE_ALERTS_FILE = DATA_DIR / "price-alerts.json"
PORTFOLIO_FILE = DATA_DIR / "portfolio.json"
POKEMON_TCG_API = "https://api.pokemontcg.io/v2"


# --------------- JSON File Helpers ---------------

def _read_json_file(path: Path, default=None):
    """Read a JSON file, return default if not exists or invalid."""
    if default is None:
        default = []
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, IOError):
        pass
    return default


def _write_json_file(path: Path, data):
    """Write data to JSON file atomically."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.rename(path)

# --------------- Notification Config ---------------
_ENV_PATH = Path(__file__).parent / ".env"
def _load_env():
    if _ENV_PATH.exists():
        for line in _ENV_PATH.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip())
_load_env()

TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "")
LINE_NOTIFY_TOKEN = os.environ.get("LINE_NOTIFY_TOKEN", "")
WITLY_URL = os.environ.get("WITLY_URL", "http://localhost:3200")


async def send_price_alert(card_name: str, current_price: float, target_price: float, direction: str):
    """Send price alert via Telegram (primary) and LINE Notify (if configured)."""
    direction_th = "ต่ำกว่า" if direction == "below" else "สูงกว่า"
    msg = (
        f"🃏 CardVault Alert!\n"
        f"{card_name} ราคาถึง ${current_price:.2f} แล้ว!\n"
        f"เป้าหมาย: {direction_th} ${target_price:.2f}\n"
        f"ดูที่: {WITLY_URL}"
    )
    async with httpx.AsyncClient(timeout=10.0) as client:
        # Telegram (primary)
        if TG_BOT_TOKEN:
            try:
                await client.post(
                    f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
                    json={"chat_id": TG_CHAT_ID, "text": msg},
                )
            except Exception as e:
                print(f"[alert notify] TG error: {e}")
        # LINE Notify (optional fallback)
        if LINE_NOTIFY_TOKEN:
            try:
                await client.post(
                    "https://notify-api.line.me/api/notify",
                    headers={"Authorization": f"Bearer {LINE_NOTIFY_TOKEN}"},
                    data={"message": msg},
                )
            except Exception as e:
                print(f"[alert notify] LINE error: {e}")

# --------------- Currency ---------------
USD_TO_THB = 34.0  # fallback rate
_thb_rate: float = USD_TO_THB  # live rate, updated at startup


async def _fetch_thb_rate():
    """Fetch live USD→THB rate. Falls back to USD_TO_THB on any error."""
    global _thb_rate
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Open exchange rates (no-auth free endpoint via Frankfurt proxy)
            resp = await client.get("https://open.er-api.com/v6/latest/USD")
            if resp.status_code == 200:
                data = resp.json()
                rate = data.get("rates", {}).get("THB")
                if rate and isinstance(rate, (int, float)) and rate > 0:
                    _thb_rate = float(rate)
                    return
    except Exception:
        pass
    _thb_rate = USD_TO_THB


def thb(usd_val):
    """Convert a USD value to THB using the current live rate."""
    if usd_val is None:
        return None
    return round(float(usd_val) * _thb_rate, 2)


def add_thb(card: dict) -> dict:
    """Inject price_thb fields into a card dict (in-place, returns same dict)."""
    for key in ("price_market", "price_low", "price_mid", "price_high"):
        v = card.get(key)
        card[f"{key}_thb"] = thb(v) if v is not None else None
    return card

# --------------- Thai Pokemon Name Mapping ---------------

THAI_POKEMON_NAMES = {
    "ปิกาจู": "Pikachu",
    "ลิซาร์ดอน": "Charizard",
    "มิวทู": "Mewtwo",
    "มิว": "Mew",
    "อีวุย": "Eevee",
    "เก็นการ์": "Gengar",
    "ลูเกีย": "Lugia",
    "โฮโอ": "Ho-Oh",
    "เรย์ควาซ่า": "Rayquaza",
    "การ์ดี": "Growlithe",
    "ไข่เกีย": "Arceus",
    "กาลาดอส": "Gyarados",
    "สนอร์แลกซ์": "Snorlax",
    "ลาพรัส": "Lapras",
    "ดราก้อนไนท์": "Dragonite",
    "อเลคาซัม": "Alakazam",
    "แม็คเครโกร": "Machamp",
    "เลเจนดส์": "Legends",
    "ฟูชิงิดาเนะ": "Bulbasaur",
    "ฟูชิงิโซ": "Ivysaur",
    "ฟูชิงิบานะ": "Venusaur",
    "ฮิโตคาเงะ": "Charmander",
    "ลิซาร์โด": "Charmeleon",
    "เซนิกาเมะ": "Squirtle",
    "คาเมล": "Wartortle",
    "คาเม็กซ์": "Blastoise",
    "เมตะมอน": "Ditto",
    "คาบิกอน": "Snorlax",
    "โคดัก": "Psyduck",
    "โกลดัก": "Golduck",
    "คาร์ป": "Magikarp",
    "ซานเดอร์": "Jolteon",
    "บูสเตอร์": "Flareon",
    "ชาวเวอร์ส": "Vaporeon",
    "เอสปี้": "Espeon",
    "อัมเบรออน": "Umbreon",
    "ลีฟเฟีย": "Leafeon",
    "กลาเซีย": "Glaceon",
    "นิมเฟีย": "Sylveon",
    "ริซาร์ดอน": "Charizard",
    "พิเจียว": "Pidgeot",
    "เนียวธ": "Meowth",
    "เปอร์เชียน": "Persian",
    "อับโซล": "Absol",
    "ลูคาริโอ": "Lucario",
    "การ์โชมป์": "Garchomp",
    "ไดโนเสาร์": "Tyranitar",
    "โซลกาเลโอ": "Solgaleo",
    "ลูนาอาร่า": "Lunala",
    "เซเรน่า": "Serena",
    "ลิลลี่": "Lillie",
    "มาเรนี่": "Marnie",
    "ซินเทีย": "Cynthia",
    "เอ็น": "N",
    "โปเกมอน": "Pokemon",
    "เซเลบี": "Celebi",
    "จิราชิ": "Jirachi",
    "เดโอคิซิส": "Deoxys",
    "ดาร์คไร": "Darkrai",
    "เชย์มิน": "Shaymin",
    "วิกตินี่": "Victini",
    "เจเนเซ็ค": "Genesect",
    "เซอร์ไนท์": "Gardevoir",
    "มิมิคคิว": "Mimikyu",
    "โรโตม": "Rotom",
    "ไครโอกรี": "Cryogonal",
    "โซเบิล": "Sobble",
    "ซาจิกุมะ": "Urshifu",
}

# --------------- Thai Yu-Gi-Oh Name Mapping ---------------

THAI_YUGIOH_NAMES = {
    "มังกรตาขาว": "Blue-Eyes White Dragon",
    "มังกรตาขาวสีฟ้า": "Blue-Eyes White Dragon",
    "มังกรตาแดง": "Red-Eyes Black Dragon",
    "มังกรดำตาแดง": "Red-Eyes Black Dragon",
    "นักมายากลมืด": "Dark Magician",
    "เวทมนตร์มืด": "Dark Magician",
    "นักมายากลสาว": "Dark Magician Girl",
    "เอ็กโซเดีย": "Exodia the Forbidden One",
    "เอ็กโซเดียต้องห้าม": "Exodia the Forbidden One",
    "อัศวินมืด": "Dark Knight",
    "ฟาโรห์": "Pharaoh",
    "มังกรฟ้า": "Blue-Eyes Ultimate Dragon",
    "มังกรตาขาวสุดยอด": "Blue-Eyes Ultimate Dragon",
    "สตาร์ดัสท์": "Stardust Dragon",
    "สตาร์ดัสท์ดราก้อน": "Stardust Dragon",
    "มังกรฝุ่นดาว": "Stardust Dragon",
    "แบล็คโรสดราก้อน": "Black Rose Dragon",
    "มังกรกุหลาบดำ": "Black Rose Dragon",
    "เรดดราก้อนอาร์คไฟนด์": "Red Dragon Archfiend",
    "มังกรแดงอาร์คไฟนด์": "Red Dragon Archfiend",
    "ไซเบอร์ดราก้อน": "Cyber Dragon",
    "มังกรไซเบอร์": "Cyber Dragon",
    "ดราก้อนไนท์": "Dragon Knight",
    "เดสติเนย์ฮีโร่": "Destiny HERO",
    "อีวิลฮีโร่": "Evil HERO",
    "อีเลเม็นทัลฮีโร่": "Elemental HERO",
    "ยูเบล": "Yubel",
    "ฮาร์พี่เลดี้": "Harpie Lady",
    "นกยักษ์": "Harpie Lady",
    "ซัมมอนสคัล": "Summoned Skull",
    "หัวกะโหลกเรียก": "Summoned Skull",
    "มอนสเตอร์รีบอร์น": "Monster Reborn",
    "ฟิวชันเกต": "Fusion Gate",
    "มิร์เรอร์ฟอร์ซ": "Mirror Force",
    "โพลีเมอไรเซชั่น": "Polymerization",
    "กับดักรู": "Trap Hole",
    "ไทรเดนท์ดราก้อน": "Trident Dragon",
    "นีออสไนท์": "Neos Knight",
    "ยูกิ": "Yugi",
    "คาอิบะ": "Kaiba",
    "โจอี้": "Joey Wheeler",
    "มาริก": "Marik Ishtar",
    "ธันเดอร์ดราก้อน": "Thunder Dragon",
    "มังกรสายฟ้า": "Thunder Dragon",
    "ซีเฟอร์": "Zephyros the Elite",
}

# --------------- Thai Magic: The Gathering Name Mapping ---------------

THAI_MAGIC_NAMES = {
    "แบล็คโลตัส": "Black Lotus",
    "ดอกบัวดำ": "Black Lotus",
    "ไลท์นิ่งโบลท์": "Lightning Bolt",
    "สายฟ้าโบลท์": "Lightning Bolt",
    "เคาน์เตอร์สเปลล์": "Counterspell",
    "ต้านสเปลล์": "Counterspell",
    "แอนแซสทรัลรีคอล": "Ancestral Recall",
    "ไทม์วอล์ค": "Time Walk",
    "โซลริง": "Sol Ring",
    "ซอลริง": "Sol Ring",
    "มอก้สรูบี้": "Mox Ruby",
    "มอก้สเพิร์ล": "Mox Pearl",
    "มอก้สแซฟไฟร์": "Mox Sapphire",
    "มอก้สเอ็มเมอรัลด์": "Mox Emerald",
    "มอก้สเจ็ท": "Mox Jet",
    "มอก้สออปาล": "Mox Opal",
    "สตอร์มโครว์": "Storm Crow",
    "เซร่าแองเจิล": "Serra Angel",
    "นักรบทองคำ": "Serra Angel",
    "เอล์ฟป่า": "Llanowar Elves",
    "ลาโนวาร์เอล์ฟ": "Llanowar Elves",
    "อาร์มาเก็ดดอน": "Armageddon",
    "เรธออฟก็อด": "Wrath of God",
    "พายุพระเจ้า": "Wrath of God",
    "ไฟร์บอล": "Fireball",
    "ลูกไฟ": "Fireball",
    "เจส": "Jace, the Mind Sculptor",
    "เจสสแคลพเตอร์": "Jace, the Mind Sculptor",
    "ลิเลียนา": "Liliana of the Veil",
    "จันดร้า": "Chandra, Torch of Defiance",
    "นิสสา": "Nissa, Who Shakes the World",
    "เกดิออน": "Gideon Jura",
    "เทฟเนอรี": "Teferi, Hero of Dominaria",
    "เพลนส์วอล์คเกอร์": "Planeswalker",
}

# Reverse mapping for search
ENGLISH_TO_THAI = {v.lower(): k for k, v in THAI_POKEMON_NAMES.items()}
ENGLISH_TO_THAI_YUGIOH = {v.lower(): k for k, v in THAI_YUGIOH_NAMES.items()}
ENGLISH_TO_THAI_MAGIC = {v.lower(): k for k, v in THAI_MAGIC_NAMES.items()}

# --------------- Database helpers ---------------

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

    CREATE TABLE IF NOT EXISTS collection (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id TEXT NOT NULL,
        quantity INTEGER DEFAULT 1,
        condition TEXT DEFAULT 'NM',
        notes TEXT,
        added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (card_id) REFERENCES cards(id)
    );

    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id TEXT NOT NULL,
        card_name TEXT,
        target_price REAL NOT NULL,
        direction TEXT NOT NULL DEFAULT 'below',
        active INTEGER DEFAULT 1,
        triggered INTEGER DEFAULT 0,
        triggered_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (card_id) REFERENCES cards(id)
    );

    CREATE TABLE IF NOT EXISTS price_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id TEXT NOT NULL,
        date TEXT NOT NULL,
        price_market REAL,
        price_low REAL,
        price_mid REAL,
        price_high REAL,
        FOREIGN KEY (card_id) REFERENCES cards(id),
        UNIQUE(card_id, date)
    );

    CREATE TABLE IF NOT EXISTS portfolio_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL UNIQUE,
        total_cards INTEGER DEFAULT 0,
        total_value REAL DEFAULT 0,
        card_count_unique INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS price_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id TEXT NOT NULL,
        price_thb REAL,
        price_usd REAL,
        source TEXT,
        reporter_name TEXT,
        platform TEXT,
        reported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (card_id) REFERENCES cards(id)
    );

    CREATE TABLE IF NOT EXISTS ebay_cache (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id TEXT NOT NULL,
        search_query TEXT,
        results_json TEXT,
        fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(card_id)
    );

    CREATE TABLE IF NOT EXISTS psa_cache (
        card_id TEXT PRIMARY KEY,
        data_json TEXT,
        fetched_at TEXT
    );

    CREATE INDEX IF NOT EXISTS idx_cards_name ON cards(name);
    CREATE INDEX IF NOT EXISTS idx_cards_set ON cards(set_id);
    CREATE INDEX IF NOT EXISTS idx_cards_rarity ON cards(rarity);
    CREATE INDEX IF NOT EXISTS idx_cards_card_type ON cards(card_type);
    CREATE INDEX IF NOT EXISTS idx_collection_card ON collection(card_id);
    CREATE INDEX IF NOT EXISTS idx_alerts_card ON alerts(card_id);
    CREATE INDEX IF NOT EXISTS idx_alerts_active ON alerts(active);
    CREATE INDEX IF NOT EXISTS idx_price_history_card ON price_history(card_id, date);
    CREATE INDEX IF NOT EXISTS idx_portfolio_date ON portfolio_snapshots(date);
    CREATE INDEX IF NOT EXISTS idx_price_reports_card ON price_reports(card_id);
    CREATE INDEX IF NOT EXISTS idx_ebay_cache_card ON ebay_cache(card_id);

    CREATE TABLE IF NOT EXISTS ebay_graded_cache (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id TEXT NOT NULL,
        grade TEXT NOT NULL,
        search_query TEXT,
        results_json TEXT,
        fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(card_id, grade)
    );
    CREATE INDEX IF NOT EXISTS idx_ebay_graded_cache ON ebay_graded_cache(card_id, grade);

    CREATE TABLE IF NOT EXISTS fb_group_prices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_name TEXT NOT NULL,
        price_thb REAL NOT NULL,
        source_group TEXT,
        date TEXT,
        condition TEXT,
        card_id TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_fb_prices_name ON fb_group_prices(card_name);
    CREATE INDEX IF NOT EXISTS idx_fb_prices_card_id ON fb_group_prices(card_id);
    """)

    # Ensure card_type column exists (migration for existing DBs)
    cols = [row[1] for row in conn.execute("PRAGMA table_info(cards)").fetchall()]
    if "card_type" not in cols:
        conn.execute("ALTER TABLE cards ADD COLUMN card_type TEXT DEFAULT 'pokemon'")
        conn.execute("UPDATE cards SET card_type = 'pokemon' WHERE card_type IS NULL")
        conn.commit()

    # Ensure language column exists (migration for existing DBs)
    if "language" not in cols:
        conn.execute("ALTER TABLE cards ADD COLUMN language TEXT DEFAULT 'en'")
        conn.execute("UPDATE cards SET language = 'en' WHERE language IS NULL")
        conn.commit()
    conn.commit()

    # Populate Thai names for cards that match known Pokemon
    _populate_thai_names(conn)

    conn.close()


def _populate_thai_names(conn):
    """Set name_th for cards whose name matches known Thai names across all card types."""
    # (card_type filter, reverse-english-to-thai mapping)
    mappings = [
        ("pokemon", ENGLISH_TO_THAI),
        ("yugioh", ENGLISH_TO_THAI_YUGIOH),
        ("magic", ENGLISH_TO_THAI_MAGIC),
    ]
    for card_type, eng_to_thai in mappings:
        # Sort by longest English name first to avoid partial matches
        sorted_names = sorted(eng_to_thai.items(), key=lambda x: -len(x[0]))
        for eng_name, thai_name in sorted_names:
            # Match exact name or name followed by space (for variants like "Pikachu V", "Charizard ex")
            # This prevents short names (e.g. "N") from matching longer card names
            conn.execute(
                "UPDATE cards SET name_th = ? WHERE card_type = ? AND (LOWER(name) = ? OR LOWER(name) LIKE ?) AND name_th IS NULL",
                (thai_name, card_type, eng_name, eng_name + ' %')
            )
    conn.commit()


# --------------- Lifespan ---------------

async def _background_snapshot_loop():
    """Take price + portfolio snapshot once daily."""
    while True:
        try:
            _take_price_snapshot()
            _take_portfolio_snapshot()
        except Exception as e:
            print(f"[snapshot loop] error: {e}")
        await asyncio.sleep(24 * 60 * 60)  # 24 hours


async def _background_alert_loop():
    """Check price alerts every 30 minutes."""
    while True:
        await asyncio.sleep(30 * 60)  # 30 minutes
        try:
            conn = get_db()
            alerts = conn.execute("""
                SELECT a.id, a.card_id, a.target_price, a.direction, a.card_name,
                       c.price_market
                FROM alerts a
                JOIN cards c ON a.card_id = c.id
                WHERE a.active = 1 AND c.price_market IS NOT NULL
            """).fetchall()
            for a in alerts:
                price = a["price_market"]
                target = a["target_price"]
                hit = (a["direction"] == "below" and price <= target) or \
                      (a["direction"] == "above" and price >= target)
                if hit:
                    conn.execute(
                        "UPDATE alerts SET triggered = 1, triggered_at = CURRENT_TIMESTAMP, active = 0 WHERE id = ?",
                        (a["id"],)
                    )
                    await send_price_alert(a["card_name"], price, target, a["direction"])
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[alert loop] error: {e}")


async def _background_significant_change_loop():
    """Detect >10% price changes vs previous snapshot, send TG alerts.
    Runs every 6 hours. Compares current card prices against the most recent
    price_history snapshot to find significant movers."""
    while True:
        await asyncio.sleep(6 * 60 * 60)  # 6 hours
        try:
            conn = get_db()
            # Find cards where current price differs >10% from most recent snapshot
            movers = conn.execute("""
                SELECT c.id, c.name, c.card_type, c.price_market AS current_price,
                       ph.price_market AS old_price, ph.date AS snapshot_date
                FROM cards c
                JOIN price_history ph ON c.id = ph.card_id
                WHERE c.price_market IS NOT NULL
                  AND ph.price_market IS NOT NULL
                  AND ph.price_market > 0
                  AND ph.date = (
                      SELECT MAX(ph2.date) FROM price_history ph2
                      WHERE ph2.card_id = c.id AND ph2.date < date('now')
                  )
                  AND ABS(c.price_market - ph.price_market) / ph.price_market > 0.10
                  AND c.price_market > 1.0
                ORDER BY ABS(c.price_market - ph.price_market) / ph.price_market DESC
                LIMIT 20
            """).fetchall()
            conn.close()

            if movers and TG_BOT_TOKEN:
                lines = ["📊 CardVault — Significant Price Movers (>10%)\n"]
                for m in movers[:15]:
                    pct = ((m["current_price"] - m["old_price"]) / m["old_price"]) * 100
                    arrow = "📈" if pct > 0 else "📉"
                    lines.append(
                        f"{arrow} {m['name']} ({m['card_type']}): "
                        f"${m['old_price']:.2f} → ${m['current_price']:.2f} ({pct:+.1f}%)"
                    )
                lines.append(f"\nSnapshot: {movers[0]['snapshot_date']}")
                lines.append(f"🔗 {WITLY_URL}")
                msg = "\n".join(lines)

                async with httpx.AsyncClient(timeout=10.0) as client:
                    try:
                        await client.post(
                            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
                            json={"chat_id": TG_CHAT_ID, "text": msg},
                        )
                        print(f"[price mover] sent alert for {len(movers)} cards")
                    except Exception as e:
                        print(f"[price mover] TG error: {e}")
        except Exception as e:
            print(f"[price mover loop] error: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # Take daily snapshot on startup
    _take_price_snapshot()
    _take_portfolio_snapshot()
    # Fetch live exchange rate
    await _fetch_thb_rate()
    # Start background tasks
    asyncio.create_task(_background_snapshot_loop())
    asyncio.create_task(_background_alert_loop())
    asyncio.create_task(_background_significant_change_loop())
    yield


app = FastAPI(title="Multi-Card Trading Platform", version="3.0.0", lifespan=lifespan)

# ── Rate limiting middleware ──────────────────────────────────────────────
_CV_RATE_EXEMPT = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),  # Tailscale CGNAT
]
_CV_RATE_WINDOWS: dict = {}
_CV_RATE_LOCK = threading.Lock()

def _cv_rate_check(ip_str: str, max_per_min: int) -> bool:
    now = time.time()
    cutoff = now - 60.0
    with _CV_RATE_LOCK:
        window = _CV_RATE_WINDOWS.setdefault(ip_str, [])
        _CV_RATE_WINDOWS[ip_str] = [t for t in window if t > cutoff]
        if len(_CV_RATE_WINDOWS[ip_str]) >= max_per_min:
            return False
        _CV_RATE_WINDOWS[ip_str].append(now)
        return True

class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        client_ip = request.client.host if request.client else "unknown"
        try:
            ip_obj = ipaddress.ip_address(client_ip)
            exempt = any(ip_obj in net for net in _CV_RATE_EXEMPT)
        except ValueError:
            exempt = False
        if not exempt:
            limit = 30 if request.url.path.startswith("/api/") else 120
            if not _cv_rate_check(client_ip, limit):
                return JSONResponse(
                    {"error": "Too many requests", "retry_after": 60},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )
        return await call_next(request)

app.add_middleware(RateLimitMiddleware)

# --------------- Helpers ---------------

def _take_portfolio_snapshot():
    """Take a snapshot of the current portfolio value."""
    conn = get_db()
    today = date.today().isoformat()

    # Check if already taken today
    existing = conn.execute("SELECT id FROM portfolio_snapshots WHERE date = ?", (today,)).fetchone()
    if existing:
        conn.close()
        return

    rows = conn.execute("""
        SELECT c.quantity, k.price_market
        FROM collection c
        JOIN cards k ON c.card_id = k.id
    """).fetchall()

    total_cards = sum(r["quantity"] for r in rows)
    total_value = sum((r["price_market"] or 0) * r["quantity"] for r in rows)
    unique_count = len(rows)

    conn.execute(
        "INSERT OR REPLACE INTO portfolio_snapshots (date, total_cards, total_value, card_count_unique) VALUES (?, ?, ?, ?)",
        (today, total_cards, round(total_value, 2), unique_count)
    )
    conn.commit()
    conn.close()


def _take_price_snapshot():
    """Take price snapshots for all cards with prices."""
    conn = get_db()
    today = date.today().isoformat()

    # Only snapshot cards that have prices and aren't already snapshotted today
    conn.execute("""
        INSERT OR IGNORE INTO price_history (card_id, date, price_market, price_low, price_mid, price_high)
        SELECT id, ?, price_market, price_low, price_mid, price_high
        FROM cards WHERE price_market IS NOT NULL
    """, (today,))
    conn.commit()
    count = conn.execute("SELECT changes()").fetchone()[0]
    conn.close()
    return count


def _resolve_thai_search(q: str) -> str:
    """If query is Thai, try to resolve to English name for broader search.
    Checks Pokemon, Yu-Gi-Oh, and Magic: The Gathering name mappings.
    """
    q_lower = q.strip()

    # Exact match — check all three dictionaries
    for mapping in (THAI_POKEMON_NAMES, THAI_YUGIOH_NAMES, THAI_MAGIC_NAMES):
        if q_lower in mapping:
            return mapping[q_lower]

    # Partial match — check all three dictionaries
    for mapping in (THAI_POKEMON_NAMES, THAI_YUGIOH_NAMES, THAI_MAGIC_NAMES):
        for thai, eng in mapping.items():
            if thai in q_lower or q_lower in thai:
                return eng

    return q


# --------------- API Routes ---------------

@app.get("/health")
async def health():
    conn = get_db()
    card_count = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    collection_count = conn.execute("SELECT COUNT(*) FROM collection").fetchone()[0]
    alert_count = conn.execute("SELECT COUNT(*) FROM alerts WHERE active = 1").fetchone()[0]
    priced_count = conn.execute("SELECT COUNT(*) FROM cards WHERE price_market IS NOT NULL").fetchone()[0]

    # Per-type counts
    type_counts = {}
    rows = conn.execute("SELECT card_type, COUNT(*) as cnt FROM cards GROUP BY card_type ORDER BY cnt DESC").fetchall()
    for row in rows:
        type_counts[row["card_type"] or "unknown"] = row["cnt"]

    conn.close()
    return {
        "status": "ok",
        "cards_in_db": card_count,
        "cards_with_prices": priced_count,
        "collection_items": collection_count,
        "active_alerts": alert_count,
        "cards_by_type": type_counts,
    }


@app.get("/api/health")
async def api_health():
    conn = get_db()
    card_count = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    conn.close()
    return {"status": "ok", "service": "cardvault", "cards": card_count}


@app.get("/api/exchange-rate")
async def get_exchange_rate():
    return {"usd_to_thb": _thb_rate, "source": "open.er-api.com", "fallback": USD_TO_THB}


@app.get("/api/cards")
async def search_cards(
    q: str = Query(default="", description="Search by name"),
    card_type: str = Query(default="", description="Filter by card type (pokemon/yugioh/magic/onepiece/sports)"),
    set_id: str = Query(default="", description="Filter by set"),
    rarity: str = Query(default="", description="Filter by rarity"),
    language: str = Query(default="", description="Filter by language (en/ja/th)"),
    supertype: str = Query(default="", description="Filter by supertype (Pokemon/Trainer/Energy)"),
    condition: str = Query(default="raw", description="Price condition: raw|psa8|psa9|psa10"),
    sort: str = Query(default="name", description="Sort field"),
    order: str = Query(default="asc", description="asc or desc"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=40, ge=1, le=100),
):
    conn = get_db()
    conditions = []
    params = []

    if q:
        # Try resolving Thai name to English
        resolved = _resolve_thai_search(q)
        if resolved != q:
            # Search both original Thai and resolved English
            conditions.append("(name LIKE ? OR name_th LIKE ? OR id LIKE ? OR name LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%", f"%{resolved}%"])
        else:
            conditions.append("(name LIKE ? OR name_th LIKE ? OR id LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
    if card_type:
        if card_type == "sports":
            conditions.append("card_type IN ('nba', 'football', 'baseball')")
        else:
            conditions.append("card_type = ?")
            params.append(card_type)
    if language:
        conditions.append("language = ?")
        params.append(language)
    if set_id:
        conditions.append("set_id = ?")
        params.append(set_id)
    if rarity:
        conditions.append("rarity = ?")
        params.append(rarity)
    if supertype:
        conditions.append("supertype = ?")
        params.append(supertype)

    where = "WHERE " + " AND ".join(conditions) if conditions else ""

    # Validate sort field
    allowed_sorts = {"name", "rarity", "set_name", "price_market", "price_low", "updated_at", "hp"}
    if sort not in allowed_sorts:
        sort = "name"
    order_dir = "DESC" if order.lower() == "desc" else "ASC"

    # Handle NULL prices in sort
    null_sort = "NULLS LAST" if sort.startswith("price") else ""

    offset = (page - 1) * limit

    total = conn.execute(f"SELECT COUNT(*) FROM cards {where}", params).fetchone()[0]

    rows = conn.execute(
        f"SELECT * FROM cards {where} ORDER BY {sort} {order_dir} {null_sort} LIMIT ? OFFSET ?",
        params + [limit, offset]
    ).fetchall()

    conn.close()

    # Validate condition parameter
    valid_conditions = {"raw", "psa8", "psa9", "psa10"}
    if condition not in valid_conditions:
        condition = "raw"

    cards = []
    for r in rows:
        card = dict(r)
        if card.get("types"):
            try:
                card["types"] = json.loads(card["types"])
            except:
                card["types"] = []
        add_thb(card)

        # Calculate PSA prices and set display_price based on condition
        psa = _calc_psa_prices(card)
        card["psa_prices"] = psa
        if condition == "raw":
            card["display_price"] = card.get("price_market")
            card["display_price_thb"] = card.get("price_market_thb")
        else:
            price_key = f"price_{condition}"
            card["display_price"] = psa.get(price_key)
            card["display_price_thb"] = psa.get(f"{price_key}_thb")
        card["condition"] = condition

        cards.append(card)

    return {
        "cards": cards,
        "total": total,
        "page": page,
        "pages": (total + limit - 1) // limit,
        "condition": condition,
    }


@app.get("/api/cards/{card_id}")
async def get_card(card_id: str):
    conn = get_db()
    row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found")
    card = dict(row)
    if card.get("types"):
        try:
            card["types"] = json.loads(card["types"])
        except:
            card["types"] = []
    add_thb(card)

    # Get price history
    history = conn.execute(
        "SELECT date, price_market, price_low FROM price_history WHERE card_id = ? ORDER BY date DESC LIMIT 30",
        (card_id,)
    ).fetchall()
    card["price_history"] = [dict(h) for h in history]

    # Check alert status
    alert = conn.execute(
        "SELECT id, target_price, direction, active FROM alerts WHERE card_id = ? AND active = 1 ORDER BY created_at DESC LIMIT 1",
        (card_id,)
    ).fetchone()
    card["alert"] = dict(alert) if alert else None

    conn.close()

    # Inject PSA price estimates
    psa = _calc_psa_prices(card)
    card.update(psa)

    return card


@app.get("/api/sets")
async def get_sets(card_type: str = Query(default="", description="Filter by card type")):
    conn = get_db()
    if card_type:
        if card_type == "sports":
            rows = conn.execute(
                "SELECT set_id, set_name, COUNT(*) as card_count FROM cards WHERE set_id != '' AND set_id IS NOT NULL AND card_type IN ('nba', 'football', 'baseball') GROUP BY set_id, set_name ORDER BY set_name"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT set_id, set_name, COUNT(*) as card_count FROM cards WHERE set_id != '' AND set_id IS NOT NULL AND card_type = ? GROUP BY set_id, set_name ORDER BY set_name",
                (card_type,)
            ).fetchall()
    else:
        rows = conn.execute(
            "SELECT set_id, set_name, COUNT(*) as card_count FROM cards WHERE set_id != '' AND set_id IS NOT NULL GROUP BY set_id, set_name ORDER BY set_name"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/rarities")
async def get_rarities(card_type: str = Query(default="", description="Filter by card type")):
    conn = get_db()
    if card_type:
        if card_type == "sports":
            rows = conn.execute(
                "SELECT rarity, COUNT(*) as count FROM cards WHERE rarity IS NOT NULL AND card_type IN ('nba', 'football', 'baseball') GROUP BY rarity ORDER BY count DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT rarity, COUNT(*) as count FROM cards WHERE rarity IS NOT NULL AND card_type = ? GROUP BY rarity ORDER BY count DESC",
                (card_type,)
            ).fetchall()
    else:
        rows = conn.execute(
            "SELECT rarity, COUNT(*) as count FROM cards WHERE rarity IS NOT NULL GROUP BY rarity ORDER BY count DESC"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/top-cards")
async def get_top_cards(
    limit: int = Query(default=10, ge=1, le=50),
    card_type: str = Query(default="", description="Filter by card type"),
):
    """Get most valuable cards."""
    conn = get_db()
    if card_type:
        if card_type == "sports":
            rows = conn.execute(
                "SELECT * FROM cards WHERE price_market IS NOT NULL AND card_type IN ('nba', 'football', 'baseball') ORDER BY price_market DESC LIMIT ?",
                (limit,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM cards WHERE price_market IS NOT NULL AND card_type = ? ORDER BY price_market DESC LIMIT ?",
                (card_type, limit,)
            ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM cards WHERE price_market IS NOT NULL ORDER BY price_market DESC LIMIT ?",
            (limit,)
        ).fetchall()
    conn.close()
    cards = []
    for r in rows:
        card = dict(r)
        if card.get("types"):
            try:
                card["types"] = json.loads(card["types"])
            except:
                card["types"] = []
        add_thb(card)
        cards.append(card)
    return cards


# --------------- Collection CRUD ---------------

@app.get("/api/collection")
async def get_collection():
    conn = get_db()
    rows = conn.execute("""
        SELECT c.*, k.name, k.name_th, k.set_name, k.rarity, k.image_small,
               k.price_market, k.price_low, k.price_mid, k.price_high
        FROM collection c
        JOIN cards k ON c.card_id = k.id
        ORDER BY c.added_at DESC
    """).fetchall()
    conn.close()

    items = []
    for r in rows:
        item = dict(r)
        add_thb(item)
        items.append(item)
    total_value = sum((i.get("price_market") or 0) * i.get("quantity", 1) for i in items)

    return {
        "items": items,
        "total_items": len(items),
        "total_cards": sum(i.get("quantity", 1) for i in items),
        "total_value_usd": round(total_value, 2),
        "total_value_thb": round(total_value * _thb_rate, 2),
    }


@app.post("/api/collection")
async def add_to_collection(data: dict):
    card_id = data.get("card_id")
    quantity = data.get("quantity", 1)
    condition = data.get("condition", "NM")
    notes = data.get("notes", "")

    if not card_id:
        raise HTTPException(status_code=400, detail="card_id required")

    conn = get_db()
    card = conn.execute("SELECT id FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found in database")

    existing = conn.execute("SELECT id, quantity FROM collection WHERE card_id = ?", (card_id,)).fetchone()
    if existing:
        new_qty = existing["quantity"] + quantity
        conn.execute("UPDATE collection SET quantity = ? WHERE id = ?", (new_qty, existing["id"]))
    else:
        conn.execute(
            "INSERT INTO collection (card_id, quantity, condition, notes) VALUES (?, ?, ?, ?)",
            (card_id, quantity, condition, notes)
        )
    conn.commit()
    conn.close()

    # Update portfolio snapshot
    _take_portfolio_snapshot()

    return {"status": "ok", "message": "Added to collection"}


@app.delete("/api/collection/{card_id}")
async def remove_from_collection(card_id: str):
    conn = get_db()
    conn.execute("DELETE FROM collection WHERE card_id = ?", (card_id,))
    conn.commit()
    conn.close()

    # Update portfolio snapshot
    _take_portfolio_snapshot()

    return {"status": "ok", "message": "Removed from collection"}


# --------------- Alerts CRUD ---------------

@app.get("/api/alerts")
async def get_alerts():
    conn = get_db()
    rows = conn.execute("""
        SELECT a.*, c.name, c.image_small, c.price_market, c.set_name
        FROM alerts a
        JOIN cards c ON a.card_id = c.id
        ORDER BY a.active DESC, a.created_at DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/alerts")
async def create_alert(data: dict):
    card_id = data.get("card_id")
    target_price = data.get("target_price")
    direction = data.get("direction", "below")

    if not card_id or target_price is None:
        raise HTTPException(status_code=400, detail="card_id and target_price required")

    if direction not in ("above", "below"):
        raise HTTPException(status_code=400, detail="direction must be 'above' or 'below'")

    conn = get_db()
    card = conn.execute("SELECT id, name FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found")

    conn.execute(
        "INSERT INTO alerts (card_id, card_name, target_price, direction) VALUES (?, ?, ?, ?)",
        (card_id, card["name"], float(target_price), direction)
    )
    conn.commit()
    alert_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()

    return {"status": "ok", "alert_id": alert_id, "message": f"Alert set for {card['name']}"}


@app.delete("/api/alerts/{alert_id}")
async def delete_alert(alert_id: int):
    conn = get_db()
    conn.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
    conn.commit()
    conn.close()
    return {"status": "ok", "message": "Alert removed"}


@app.post("/api/alerts/check")
async def check_alerts():
    """Check all active alerts against current prices. Returns triggered alerts."""
    conn = get_db()
    alerts = conn.execute("""
        SELECT a.id, a.card_id, a.target_price, a.direction, a.card_name,
               c.price_market
        FROM alerts a
        JOIN cards c ON a.card_id = c.id
        WHERE a.active = 1 AND c.price_market IS NOT NULL
    """).fetchall()

    triggered = []
    for a in alerts:
        price = a["price_market"]
        target = a["target_price"]
        hit = False

        if a["direction"] == "below" and price <= target:
            hit = True
        elif a["direction"] == "above" and price >= target:
            hit = True

        if hit:
            conn.execute(
                "UPDATE alerts SET triggered = 1, triggered_at = CURRENT_TIMESTAMP, active = 0 WHERE id = ?",
                (a["id"],)
            )
            triggered.append({
                "alert_id": a["id"],
                "card_id": a["card_id"],
                "card_name": a["card_name"],
                "direction": a["direction"],
                "target_price": target,
                "current_price": price,
            })
            await send_price_alert(a["card_name"], price, target, a["direction"])

    conn.commit()
    conn.close()
    return {"triggered": triggered, "checked": len(alerts)}


# --------------- Price History ---------------

@app.post("/api/snapshot")
async def take_snapshot():
    """Manually trigger price + portfolio snapshot."""
    price_count = _take_price_snapshot()
    _take_portfolio_snapshot()
    return {"status": "ok", "prices_snapshotted": price_count}


@app.get("/api/price-history/{card_id}")
async def get_price_history(card_id: str):
    conn = get_db()
    rows = conn.execute(
        "SELECT date, price_market, price_low, price_mid, price_high FROM price_history WHERE card_id = ? ORDER BY date ASC",
        (card_id,)
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        row = dict(r)
        row["price_market_thb"] = thb(row.get("price_market"))
        row["price_low_thb"] = thb(row.get("price_low"))
        row["price_mid_thb"] = thb(row.get("price_mid"))
        row["price_high_thb"] = thb(row.get("price_high"))
        result.append(row)
    return result


# --------------- eBay Sold Prices ---------------

EBAY_CACHE_TTL = 24 * 60 * 60  # 24 hours in seconds


async def _scrape_ebay_sold(query: str, limit: int = 10) -> list:
    """Scrape eBay sold listings for a card. Returns list of {title, price, date, url}."""
    results = []
    try:
        search_q = query.replace(" ", "+")
        url = f"https://www.ebay.com/sch/i.html?_nkw={search_q}&LH_Complete=1&LH_Sold=1&_sop=13&rt=nc"
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            })
            if resp.status_code != 200:
                return results

            html = resp.text

            # Parse sold items from eBay search results
            # Look for s-item containers
            item_blocks = re.findall(r'<li[^>]*class="s-item[^"]*"[^>]*>(.*?)</li>', html, re.DOTALL)

            for block in item_blocks[:limit + 2]:  # grab extra to skip header
                # Extract title
                title_match = re.search(r'<div class="s-item__title"[^>]*><span[^>]*>(.*?)</span>', block, re.DOTALL)
                if not title_match:
                    title_match = re.search(r'class="s-item__title"[^>]*>(.*?)</(?:div|h3)', block, re.DOTALL)
                title = re.sub(r'<[^>]+>', '', title_match.group(1)).strip() if title_match else ""

                if not title or title.lower() == "shop on ebay":
                    continue

                # Extract price
                price_match = re.search(r'class="s-item__price"[^>]*>.*?\$([0-9,]+\.?\d*)', block, re.DOTALL)
                price = 0.0
                if price_match:
                    try:
                        price = float(price_match.group(1).replace(",", ""))
                    except ValueError:
                        continue

                if price <= 0:
                    continue

                # Extract date (sold date)
                date_match = re.search(r'class="s-item__endedDate"[^>]*>(.*?)<', block, re.DOTALL)
                if not date_match:
                    date_match = re.search(r'class="s-item__ended-date[^"]*"[^>]*>(.*?)<', block, re.DOTALL)
                sold_date = date_match.group(1).strip() if date_match else ""

                # Extract URL
                url_match = re.search(r'class="s-item__link"[^>]*href="([^"]+)"', block, re.DOTALL)
                item_url = url_match.group(1).split("?")[0] if url_match else ""

                results.append({
                    "title": title[:120],
                    "price_usd": round(price, 2),
                    "sold_date": sold_date,
                    "url": item_url,
                })

                if len(results) >= limit:
                    break

    except Exception as e:
        print(f"[ebay scrape] error: {e}")

    return results


@app.get("/api/cards/{card_id}/ebay-prices")
async def get_ebay_prices(card_id: str, grade: str = Query(default=None)):
    """Get recently sold eBay prices for a card. Cached for 24 hours.
    Optional ?grade=PSA10|PSA9|PSA8 for graded card searches."""
    conn = get_db()
    card = conn.execute("SELECT name, set_name, card_type FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found")

    card_name = card["name"]
    set_name = card["set_name"] or ""
    card_type = card["card_type"] or "pokemon"

    # If a specific grade is requested, use graded cache
    if grade and grade.upper() in ("PSA10", "PSA9", "PSA8"):
        grade_upper = grade.upper()
        grade_label = f"PSA {grade_upper[3:]}"  # "PSA 10", "PSA 9", "PSA 8"

        cached = conn.execute(
            "SELECT results_json, fetched_at FROM ebay_graded_cache WHERE card_id = ? AND grade = ?",
            (card_id, grade_upper)
        ).fetchone()

        if cached:
            fetched_at = datetime.fromisoformat(cached["fetched_at"]) if cached["fetched_at"] else None
            if fetched_at and (datetime.now() - fetched_at).total_seconds() < EBAY_CACHE_TTL:
                conn.close()
                results = json.loads(cached["results_json"])
                avg_price = sum(r["price_usd"] for r in results) / len(results) if results else None
                return {
                    "card_id": card_id,
                    "grade": grade_upper,
                    "results": results,
                    "average_usd": round(avg_price, 2) if avg_price else None,
                    "average_thb": round(avg_price * _thb_rate, 2) if avg_price else None,
                    "cached": True,
                    "count": len(results),
                }
        conn.close()

        query = f"{card_name} {grade_label} {card_type} card"
        results = await _scrape_ebay_sold(query, limit=10)

        conn = get_db()
        conn.execute(
            "INSERT OR REPLACE INTO ebay_graded_cache (card_id, grade, search_query, results_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (card_id, grade_upper, query, json.dumps(results), datetime.now().isoformat())
        )
        conn.commit()
        conn.close()

        avg_price = sum(r["price_usd"] for r in results) / len(results) if results else None
        return {
            "card_id": card_id,
            "grade": grade_upper,
            "results": results,
            "average_usd": round(avg_price, 2) if avg_price else None,
            "average_thb": round(avg_price * _thb_rate, 2) if avg_price else None,
            "cached": False,
            "count": len(results),
        }

    # Default: ungraded search (original behavior)
    cached = conn.execute(
        "SELECT results_json, fetched_at FROM ebay_cache WHERE card_id = ?", (card_id,)
    ).fetchone()

    if cached:
        fetched_at = datetime.fromisoformat(cached["fetched_at"]) if cached["fetched_at"] else None
        if fetched_at and (datetime.now() - fetched_at).total_seconds() < EBAY_CACHE_TTL:
            conn.close()
            results = json.loads(cached["results_json"])
            avg_price = sum(r["price_usd"] for r in results) / len(results) if results else None
            return {
                "card_id": card_id,
                "results": results,
                "average_usd": round(avg_price, 2) if avg_price else None,
                "average_thb": round(avg_price * _thb_rate, 2) if avg_price else None,
                "cached": True,
                "count": len(results),
                "graded_prices": None,  # placeholder, loaded separately
            }

    conn.close()

    query = f"{card_name} {set_name} {card_type} card"
    results = await _scrape_ebay_sold(query, limit=10)

    # Cache results
    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO ebay_cache (card_id, search_query, results_json, fetched_at) VALUES (?, ?, ?, ?)",
        (card_id, query, json.dumps(results), datetime.now().isoformat())
    )
    conn.commit()
    conn.close()

    avg_price = sum(r["price_usd"] for r in results) / len(results) if results else None
    return {
        "card_id": card_id,
        "results": results,
        "average_usd": round(avg_price, 2) if avg_price else None,
        "average_thb": round(avg_price * _thb_rate, 2) if avg_price else None,
        "cached": False,
        "count": len(results),
        "graded_prices": None,
    }


@app.get("/api/cards/{card_id}/ebay-graded")
async def get_ebay_graded_prices(card_id: str):
    """Get PSA 8/9/10 graded prices from eBay sold listings. All grades in one call."""
    conn = get_db()
    card = conn.execute("SELECT name, set_name, card_type FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found")

    card_name = card["name"]
    card_type = card["card_type"] or "pokemon"
    conn.close()

    graded = {}
    for grade in ("PSA8", "PSA9", "PSA10"):
        grade_label = f"PSA {grade[3:]}"

        # Check cache first
        conn = get_db()
        cached = conn.execute(
            "SELECT results_json, fetched_at FROM ebay_graded_cache WHERE card_id = ? AND grade = ?",
            (card_id, grade)
        ).fetchone()
        conn.close()

        if cached and cached["fetched_at"]:
            fetched_at = datetime.fromisoformat(cached["fetched_at"])
            if (datetime.now() - fetched_at).total_seconds() < EBAY_CACHE_TTL:
                results = json.loads(cached["results_json"])
                avg = sum(r["price_usd"] for r in results) / len(results) if results else None
                graded[grade] = {
                    "results": results,
                    "average_usd": round(avg, 2) if avg else None,
                    "average_thb": round(avg * _thb_rate, 2) if avg else None,
                    "count": len(results),
                    "cached": True,
                }
                continue

        # Fetch from eBay
        query = f"{card_name} {grade_label} {card_type} card"
        results = await _scrape_ebay_sold(query, limit=8)

        conn = get_db()
        conn.execute(
            "INSERT OR REPLACE INTO ebay_graded_cache (card_id, grade, search_query, results_json, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (card_id, grade, query, json.dumps(results), datetime.now().isoformat())
        )
        conn.commit()
        conn.close()

        avg = sum(r["price_usd"] for r in results) / len(results) if results else None
        graded[grade] = {
            "results": results,
            "average_usd": round(avg, 2) if avg else None,
            "average_thb": round(avg * _thb_rate, 2) if avg else None,
            "count": len(results),
            "cached": False,
        }

    return {"card_id": card_id, "card_name": card_name, "graded": graded}


# --------------- Community Price Reports ---------------

THAI_MARKUP_FACTORS = {
    "pokemon": 1.35,
    "yugioh": 1.1,
    "magic": 1.2,
    "onepiece": 1.3,
    "sports": 1.15,
    "dragonball": 1.25,
}


@app.post("/api/cards/{card_id}/report-price")
async def report_price(card_id: str, data: dict):
    """Submit a community price report for a card."""
    price_thb = data.get("price_thb")
    price_usd = data.get("price_usd")
    source = data.get("source", "")
    reporter_name = data.get("reporter_name", "ไม่ระบุ")
    platform = data.get("platform", "")

    if not price_thb and not price_usd:
        raise HTTPException(status_code=400, detail="price_thb or price_usd required")

    conn = get_db()
    card = conn.execute("SELECT id FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found")

    # Convert if only one currency provided
    if price_thb and not price_usd:
        price_usd = round(float(price_thb) / _thb_rate, 2)
    elif price_usd and not price_thb:
        price_thb = round(float(price_usd) * _thb_rate, 2)

    conn.execute(
        "INSERT INTO price_reports (card_id, price_thb, price_usd, source, reporter_name, platform, reported_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (card_id, float(price_thb), float(price_usd), source, reporter_name, platform, datetime.now().isoformat())
    )
    conn.commit()
    conn.close()

    return {"status": "ok", "message": "รายงานราคาสำเร็จ"}


@app.get("/api/cards/{card_id}/community-prices")
async def get_community_prices(card_id: str):
    """Get all community price reports for a card."""
    conn = get_db()
    card = conn.execute("SELECT id, name, price_market, card_type FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found")

    reports = conn.execute(
        "SELECT * FROM price_reports WHERE card_id = ? ORDER BY reported_at DESC LIMIT 50",
        (card_id,)
    ).fetchall()
    conn.close()

    reports_list = [dict(r) for r in reports]

    avg_thb = None
    avg_usd = None
    if reports_list:
        thb_prices = [r["price_thb"] for r in reports_list if r["price_thb"]]
        usd_prices = [r["price_usd"] for r in reports_list if r["price_usd"]]
        if thb_prices:
            avg_thb = round(sum(thb_prices) / len(thb_prices), 2)
        if usd_prices:
            avg_usd = round(sum(usd_prices) / len(usd_prices), 2)

    # Thai market estimation
    card_type = card["card_type"] or "pokemon"
    market_price_usd = card["price_market"]
    thai_estimate_thb = None
    thai_estimate_usd = None
    markup_factor = THAI_MARKUP_FACTORS.get(card_type, 1.2)

    if market_price_usd:
        thai_estimate_thb = round(float(market_price_usd) * _thb_rate * markup_factor, 2)
        thai_estimate_usd = round(float(market_price_usd) * markup_factor, 2)

    return {
        "card_id": card_id,
        "reports": reports_list,
        "count": len(reports_list),
        "average_thb": avg_thb,
        "average_usd": avg_usd,
        "thai_estimate_thb": thai_estimate_thb,
        "thai_estimate_usd": thai_estimate_usd,
        "markup_factor": markup_factor,
        "card_type": card_type,
    }


@app.get("/api/cards/{card_id}/price-comparison")
async def get_price_comparison(card_id: str):
    """Get full price comparison: TCGPlayer, eBay, Community, Thai estimate."""
    conn = get_db()
    card = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Card not found")

    card_dict = dict(card)
    card_type = card_dict.get("card_type") or "pokemon"
    market_price = card_dict.get("price_market")

    # TCGPlayer prices
    tcg_usd = market_price
    tcg_thb = round(float(market_price) * _thb_rate, 2) if market_price else None

    # eBay cache
    ebay_avg_usd = None
    ebay_avg_thb = None
    cached = conn.execute(
        "SELECT results_json, fetched_at FROM ebay_cache WHERE card_id = ?", (card_id,)
    ).fetchone()
    if cached and cached["results_json"]:
        try:
            ebay_results = json.loads(cached["results_json"])
            if ebay_results:
                ebay_avg_usd = round(sum(r["price_usd"] for r in ebay_results) / len(ebay_results), 2)
                ebay_avg_thb = round(ebay_avg_usd * _thb_rate, 2)
        except Exception:
            pass

    # Community prices
    reports = conn.execute(
        "SELECT price_thb, price_usd FROM price_reports WHERE card_id = ?", (card_id,)
    ).fetchall()
    community_avg_thb = None
    community_avg_usd = None
    if reports:
        thb_vals = [r["price_thb"] for r in reports if r["price_thb"]]
        usd_vals = [r["price_usd"] for r in reports if r["price_usd"]]
        if thb_vals:
            community_avg_thb = round(sum(thb_vals) / len(thb_vals), 2)
        if usd_vals:
            community_avg_usd = round(sum(usd_vals) / len(usd_vals), 2)

    conn.close()

    # Thai market estimation
    markup_factor = THAI_MARKUP_FACTORS.get(card_type, 1.2)
    thai_estimate_thb = round(float(market_price) * _thb_rate * markup_factor, 2) if market_price else None
    thai_estimate_usd = round(float(market_price) * markup_factor, 2) if market_price else None

    # Price verdict (compared to Thai estimate)
    verdict = None
    if community_avg_thb and thai_estimate_thb:
        ratio = community_avg_thb / thai_estimate_thb
        if ratio < 0.85:
            verdict = "ถูกมาก"
        elif ratio < 0.95:
            verdict = "ถูกกว่าตลาด"
        elif ratio <= 1.05:
            verdict = "ราคาตลาด"
        elif ratio <= 1.15:
            verdict = "แพงกว่าตลาด"
        else:
            verdict = "แพงมาก"

    return {
        "card_id": card_id,
        "card_name": card_dict.get("name"),
        "tcgplayer": {"usd": tcg_usd, "thb": tcg_thb},
        "ebay": {"usd": ebay_avg_usd, "thb": ebay_avg_thb},
        "community": {"usd": community_avg_usd, "thb": community_avg_thb, "count": len(reports)},
        "thai_estimate": {"usd": thai_estimate_usd, "thb": thai_estimate_thb, "markup": markup_factor},
        "verdict": verdict,
    }


# --------------- Portfolio ---------------

@app.get("/api/portfolio/history")
async def get_portfolio_history():
    conn = get_db()
    rows = conn.execute(
        "SELECT date, total_cards, total_value, card_count_unique FROM portfolio_snapshots ORDER BY date ASC"
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        row = dict(r)
        row["total_value_thb"] = round(float(row["total_value"] or 0) * _thb_rate, 2)
        result.append(row)
    return result


# --------------- PSA Grade Price Estimation ---------------

LIMITED_KEYWORDS = [
    "1st edition", "first edition", "1st ed", "limited",
    "holo", "full art", "secret rare", "alt art", "rainbow",
    "gold", "shining", "radiant", "illustration rare",
]


def _is_limited(name: str, set_name: str = "", rarity: str = "") -> bool:
    """Detect if a card is Limited / 1st Edition based on name, set, or rarity."""
    combined = " ".join([
        (name or "").lower(),
        (set_name or "").lower(),
        (rarity or "").lower(),
    ])
    return any(kw in combined for kw in LIMITED_KEYWORDS)


def _get_psa_multipliers(price_market: float) -> dict:
    """Return PSA grade multipliers based on the card's market price tier."""
    if price_market < 1.0:
        return {"psa8": 2.0, "psa9": 3.0, "psa10": 5.0}
    elif price_market < 10.0:
        return {"psa8": 2.5, "psa9": 5.0, "psa10": 15.0}
    elif price_market < 50.0:
        return {"psa8": 3.0, "psa9": 6.0, "psa10": 25.0}
    else:
        return {"psa8": 3.0, "psa9": 8.0, "psa10": 40.0}


def _calc_psa_prices(card: dict, pc_raw: float = None) -> dict:
    """Calculate PSA grade price estimates for a card dict.

    Args:
        card: card dict with at least price_market
        pc_raw: optional PriceCharting raw price — if pc_raw > 5× price_market,
                use pc_raw as the base for PSA multipliers (Bug #1 fix)

    Returns a dict with keys:
        is_limited, price_raw, price_psa8, price_psa9, price_psa10,
        price_raw_thb, price_psa8_thb, price_psa9_thb, price_psa10_thb
    """
    price_market = card.get("price_market")
    if price_market is None:
        return {
            "is_limited": _is_limited(
                card.get("name", ""),
                card.get("set_name", ""),
                card.get("rarity", ""),
            ),
            "price_raw": None,
            "price_psa8": None,
            "price_psa9": None,
            "price_psa10": None,
            "price_raw_thb": None,
            "price_psa8_thb": None,
            "price_psa9_thb": None,
            "price_psa10_thb": None,
        }

    limited = _is_limited(
        card.get("name", ""),
        card.get("set_name", ""),
        card.get("rarity", ""),
    )

    # Bug #1 fix: if PriceCharting raw >> market price (>5×), use pc_raw as base
    # so PSA grades are never cheaper than the raw price
    price_base = float(price_market)
    if pc_raw is not None and float(pc_raw) > price_base * 5:
        price_base = float(pc_raw)

    mults = _get_psa_multipliers(price_base)

    # Apply limited premium (×1.5) on top of PSA multipliers
    limited_bonus = 1.5 if limited else 1.0

    p_raw = round(float(price_market), 2)
    p_psa8 = round(price_base * mults["psa8"] * limited_bonus, 2)
    p_psa9 = round(price_base * mults["psa9"] * limited_bonus, 2)
    p_psa10 = round(price_base * mults["psa10"] * limited_bonus, 2)

    return {
        "is_limited": limited,
        "price_raw": p_raw,
        "price_psa8": p_psa8,
        "price_psa9": p_psa9,
        "price_psa10": p_psa10,
        "price_raw_thb": thb(p_raw),
        "price_psa8_thb": thb(p_psa8),
        "price_psa9_thb": thb(p_psa9),
        "price_psa10_thb": thb(p_psa10),
    }


PSA_CACHE_TTL = 24 * 60 * 60  # 24 hours


async def _fetch_pricecharting(card_name: str, card_type: str) -> dict:
    """Scrape PriceCharting.com for real PSA grade prices."""
    result = {}
    try:
        search_q = card_name.replace(" ", "+")
        search_url = f"https://www.pricecharting.com/search-products?q={search_q}&type=prices"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        }
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(search_url, headers=headers)
            if resp.status_code != 200:
                return result
            html = resp.text

            # Parse price table — PriceCharting shows prices in a table
            # Look for price values next to grade labels
            import re as _re
            # Try to find "Ungraded" / "Grade" prices
            for label, key in [
                (r"(?:Ungraded|Loose|Raw)", "raw"),
                (r"PSA\s*8", "psa8"),
                (r"PSA\s*9", "psa9"),
                (r"PSA\s*10", "psa10"),
                (r"(?:Complete|Graded)", "graded"),
            ]:
                pattern = rf'{label}.*?\$([0-9,]+\.?\d*)'
                match = _re.search(pattern, html, _re.IGNORECASE | _re.DOTALL)
                if match:
                    try:
                        price = float(match.group(1).replace(",", ""))
                        if price > 0:
                            result[key] = price
                    except (ValueError, IndexError):
                        pass
    except Exception as e:
        print(f"[psa] PriceCharting scrape error: {e}")
    return result


async def _get_psa_with_cache(card_id: str, card_name: str, card_type: str) -> dict:
    """Get PSA prices with 24h cache."""
    conn = get_db()
    cached = conn.execute(
        "SELECT data_json, fetched_at FROM psa_cache WHERE card_id = ?", (card_id,)
    ).fetchone()
    if cached and cached["fetched_at"]:
        fetched_at = datetime.fromisoformat(cached["fetched_at"])
        if (datetime.now() - fetched_at).total_seconds() < PSA_CACHE_TTL:
            conn.close()
            return json.loads(cached["data_json"])
    conn.close()

    # Fetch fresh data
    data = await _fetch_pricecharting(card_name, card_type)
    if data:
        conn = get_db()
        conn.execute(
            "INSERT OR REPLACE INTO psa_cache (card_id, data_json, fetched_at) VALUES (?, ?, ?)",
            (card_id, json.dumps(data), datetime.now().isoformat())
        )
        conn.commit()
        conn.close()
    return data


@app.get("/api/cards/{card_id}/psa")
async def get_psa_prices(card_id: str):
    """Get PSA grade prices — real PriceCharting data + estimated fallback."""
    conn = get_db()
    row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Card not found")
    card = dict(row)
    card_name = card.get("name", "")
    card_type = card.get("card_type", "pokemon")

    # Fetch real PSA prices from PriceCharting (cached 24h)
    real_data = await _get_psa_with_cache(card_id, card_name, card_type)
    # Bug #1 fix: pass pc_raw so estimates use the higher base when pc_raw >> market
    pc_raw = real_data.get("raw") if real_data else None
    estimated = _calc_psa_prices(card, pc_raw=pc_raw)
    has_real = len(real_data) > 0

    result = {
        "card_id": card_id,
        "card_name": card_name,
        "is_limited": estimated["is_limited"],
        "source": "pricecharting" if has_real else "estimated",
    }

    # Map PriceCharting keys to our keys
    # Bug #2 fix: use per-grade source label — only "pricecharting" if that
    # specific grade was actually scraped; otherwise "estimated"
    mapping = [
        ("raw", "price_raw"),
        ("psa8", "price_psa8"),
        ("psa9", "price_psa9"),
        ("psa10", "price_psa10"),
    ]
    for real_key, out_key in mapping:
        if real_key in real_data and real_data[real_key]:
            val = real_data[real_key]
            result[out_key] = val
            result[f"{out_key}_thb"] = thb(val)
            result[f"{out_key}_source"] = "pricecharting"
        else:
            result[out_key] = estimated.get(out_key)
            result[f"{out_key}_thb"] = estimated.get(f"{out_key}_thb")
            result[f"{out_key}_source"] = "estimated"  # Bug #2: always "estimated" when not scraped

    result["disclaimer"] = "ราคาจาก PriceCharting.com" if has_real else "ราคาประเมิน (ไม่พบข้อมูลขายจริง)"
    return result


# --------------- FB Group Prices ---------------

from pydantic import BaseModel
from typing import Optional, List


class FBPriceItem(BaseModel):
    card_name: str
    price_thb: float
    source_group: Optional[str] = None
    date: Optional[str] = None
    condition: Optional[str] = None
    card_id: Optional[str] = None


@app.post("/api/fb-prices")
async def import_fb_prices(items: List[FBPriceItem]):
    """Bulk import prices from FB groups."""
    conn = get_db()
    inserted = 0
    for item in items:
        # Try to auto-match card_id if not provided
        cid = item.card_id
        if not cid and item.card_name:
            row = conn.execute(
                "SELECT id FROM cards WHERE name LIKE ? LIMIT 1",
                (f"%{item.card_name}%",)
            ).fetchone()
            if row:
                cid = row["id"]

        conn.execute(
            "INSERT INTO fb_group_prices (card_name, price_thb, source_group, date, condition, card_id) VALUES (?, ?, ?, ?, ?, ?)",
            (item.card_name, item.price_thb, item.source_group, item.date or datetime.now().strftime("%Y-%m-%d"), item.condition, cid)
        )
        inserted += 1
    conn.commit()
    conn.close()
    return {"imported": inserted, "total_submitted": len(items)}


@app.get("/api/fb-prices")
async def search_fb_prices(q: str = Query(default=""), card_id: str = Query(default="")):
    """Search FB-sourced prices by card name or card_id."""
    conn = get_db()
    if card_id:
        rows = conn.execute(
            "SELECT * FROM fb_group_prices WHERE card_id = ? ORDER BY created_at DESC LIMIT 20",
            (card_id,)
        ).fetchall()
    elif q:
        rows = conn.execute(
            "SELECT * FROM fb_group_prices WHERE card_name LIKE ? ORDER BY created_at DESC LIMIT 20",
            (f"%{q}%",)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM fb_group_prices ORDER BY created_at DESC LIMIT 50"
        ).fetchall()
    conn.close()

    results = [dict(r) for r in rows]
    avg_thb = None
    if results:
        prices = [r["price_thb"] for r in results if r["price_thb"]]
        avg_thb = round(sum(prices) / len(prices), 2) if prices else None

    return {
        "results": results,
        "count": len(results),
        "average_thb": avg_thb,
        "average_usd": round(avg_thb / _thb_rate, 2) if avg_thb else None,
    }


# --------------- JSON-based Price Alerts (/api/alerts JSON file) ---------------

def _get_json_alerts() -> list:
    return _read_json_file(PRICE_ALERTS_FILE, [])


def _save_json_alerts(alerts: list):
    _write_json_file(PRICE_ALERTS_FILE, alerts)


@app.get("/api/json-alerts")
async def get_json_alerts():
    """List all JSON-file price alerts."""
    return _get_json_alerts()


@app.post("/api/json-alerts")
async def create_json_alert(data: dict):
    """Create a price alert stored in JSON file.
    Body: {card_name, condition: "above"|"below", price, notify_tg: true}
    """
    card_name = data.get("card_name", "").strip()
    condition = data.get("condition", "below")
    price = data.get("price")
    notify_tg = data.get("notify_tg", True)

    if not card_name or price is None:
        raise HTTPException(status_code=400, detail="card_name and price required")
    if condition not in ("above", "below"):
        raise HTTPException(status_code=400, detail="condition must be 'above' or 'below'")

    alerts = _get_json_alerts()
    alert = {
        "id": str(uuid.uuid4())[:8],
        "card_name": card_name,
        "condition": condition,
        "price": float(price),
        "notify_tg": bool(notify_tg),
        "active": True,
        "triggered": False,
        "triggered_at": None,
        "created_at": datetime.now().isoformat(),
    }
    alerts.append(alert)
    _save_json_alerts(alerts)
    return {"status": "ok", "alert": alert}


@app.delete("/api/json-alerts/{alert_id}")
async def delete_json_alert(alert_id: str):
    """Remove a JSON-file price alert by id."""
    alerts = _get_json_alerts()
    new_alerts = [a for a in alerts if a.get("id") != alert_id]
    if len(new_alerts) == len(alerts):
        raise HTTPException(status_code=404, detail="Alert not found")
    _save_json_alerts(new_alerts)
    return {"status": "ok", "message": "Alert removed"}


def _check_json_alerts_sync():
    """Background check: compare JSON alerts against current card prices in DB."""
    try:
        alerts = _get_json_alerts()
        if not alerts:
            return
        conn = get_db()
        changed = False
        hits = []  # collected for TG after DB work
        for alert in alerts:
            if not alert.get("active"):
                continue
            if alert.get("triggered"):
                # Dedupe: don't re-fire an already-triggered alert
                continue
            name = alert.get("card_name", "")
            row = conn.execute(
                "SELECT price_market FROM cards WHERE name LIKE ? AND price_market IS NOT NULL ORDER BY price_market DESC LIMIT 1",
                (f"%{name}%",)
            ).fetchone()
            if not row:
                continue
            current_price = row["price_market"]
            target = alert["price"]
            hit = False
            if alert["condition"] == "below" and current_price <= target:
                hit = True
            elif alert["condition"] == "above" and current_price >= target:
                hit = True
            if hit:
                alert["active"] = False
                alert["triggered"] = True
                alert["triggered_at"] = datetime.now().isoformat()
                changed = True
                print(f"[json-alert] TRIGGERED: {name} ${current_price:.2f} {alert['condition']} ${target:.2f}")
                if alert.get("notify_tg", True):
                    hits.append({
                        "name": name,
                        "current": float(current_price),
                        "target": float(target),
                        "condition": alert["condition"],
                    })
        conn.close()
        if changed:
            _save_json_alerts(alerts)
        # Fire TG notifications synchronously from this background thread
        for h in hits:
            try:
                asyncio.run(send_price_alert(h["name"], h["current"], h["target"], h["condition"]))
            except Exception as e:
                print(f"[json-alert notify] error: {e}")
    except Exception as e:
        print(f"[json-alert check] error: {e}")


def _json_alert_background_loop():
    """Background thread that checks JSON alerts every 5 minutes."""
    while True:
        time.sleep(300)  # 5 minutes
        _check_json_alerts_sync()


# Start the background thread for JSON alert checking
_json_alert_thread = threading.Thread(target=_json_alert_background_loop, daemon=True)
_json_alert_thread.start()


# --------------- Portfolio Tracker (JSON file) ---------------

def _get_portfolio() -> list:
    return _read_json_file(PORTFOLIO_FILE, [])


def _save_portfolio(items: list):
    _write_json_file(PORTFOLIO_FILE, items)


@app.post("/api/portfolio")
async def add_portfolio_item(data: dict):
    """Add a card to portfolio: {card_name, quantity, purchase_price, condition}."""
    card_name = data.get("card_name", "").strip()
    quantity = data.get("quantity", 1)
    purchase_price = data.get("purchase_price")
    condition = data.get("condition", "NM")

    if not card_name:
        raise HTTPException(status_code=400, detail="card_name required")
    if purchase_price is None:
        raise HTTPException(status_code=400, detail="purchase_price required")

    portfolio = _get_portfolio()

    # Try to find card in DB for current price
    conn = get_db()
    row = conn.execute(
        "SELECT id, name, price_market, image_small, card_type FROM cards WHERE name LIKE ? ORDER BY price_market DESC LIMIT 1",
        (f"%{card_name}%",)
    ).fetchone()
    conn.close()

    item = {
        "id": str(uuid.uuid4())[:8],
        "card_name": row["name"] if row else card_name,
        "card_id": row["id"] if row else None,
        "card_type": row["card_type"] if row else None,
        "image_small": row["image_small"] if row else None,
        "quantity": int(quantity),
        "purchase_price": float(purchase_price),
        "condition": condition,
        "current_price": float(row["price_market"]) if row and row["price_market"] else None,
        "added_at": datetime.now().isoformat(),
    }
    portfolio.append(item)
    _save_portfolio(portfolio)
    return {"status": "ok", "item": item}


@app.get("/api/portfolio")
async def get_portfolio():
    """List portfolio with current values."""
    portfolio = _get_portfolio()
    conn = get_db()

    # Refresh current prices from DB
    for item in portfolio:
        if item.get("card_id"):
            row = conn.execute(
                "SELECT price_market FROM cards WHERE id = ?", (item["card_id"],)
            ).fetchone()
            if row and row["price_market"]:
                item["current_price"] = float(row["price_market"])
        elif item.get("card_name"):
            row = conn.execute(
                "SELECT price_market FROM cards WHERE name LIKE ? AND price_market IS NOT NULL LIMIT 1",
                (f"%{item['card_name']}%",)
            ).fetchone()
            if row:
                item["current_price"] = float(row["price_market"])

    conn.close()

    # Calculate per-item P/L
    for item in portfolio:
        cp = item.get("current_price") or 0
        pp = item.get("purchase_price") or 0
        qty = item.get("quantity", 1)
        item["current_value"] = round(cp * qty, 2)
        item["total_cost"] = round(pp * qty, 2)
        item["profit_loss"] = round((cp - pp) * qty, 2)
        item["profit_pct"] = round(((cp - pp) / pp) * 100, 2) if pp > 0 else 0
        # Add THB values
        item["current_price_thb"] = thb(cp) if cp else None
        item["purchase_price_thb"] = thb(pp) if pp else None
        item["current_value_thb"] = thb(item["current_value"])
        item["total_cost_thb"] = thb(item["total_cost"])
        item["profit_loss_thb"] = thb(item["profit_loss"])

    return {"items": portfolio, "count": len(portfolio)}


@app.get("/api/portfolio/summary")
async def get_portfolio_summary():
    """Portfolio summary: total value, total cost, profit/loss."""
    resp = await get_portfolio()
    items = resp["items"]

    total_value = sum(i.get("current_value", 0) for i in items)
    total_cost = sum(i.get("total_cost", 0) for i in items)
    total_pl = total_value - total_cost
    total_cards = sum(i.get("quantity", 1) for i in items)
    unique_cards = len(items)

    return {
        "total_value_usd": round(total_value, 2),
        "total_value_thb": round(total_value * _thb_rate, 2),
        "total_cost_usd": round(total_cost, 2),
        "total_cost_thb": round(total_cost * _thb_rate, 2),
        "profit_loss_usd": round(total_pl, 2),
        "profit_loss_thb": round(total_pl * _thb_rate, 2),
        "profit_pct": round((total_pl / total_cost) * 100, 2) if total_cost > 0 else 0,
        "total_cards": total_cards,
        "unique_cards": unique_cards,
    }


@app.delete("/api/portfolio/{item_id}")
async def delete_portfolio_item(item_id: str):
    """Remove item from portfolio."""
    portfolio = _get_portfolio()
    new_portfolio = [p for p in portfolio if p.get("id") != item_id]
    if len(new_portfolio) == len(portfolio):
        raise HTTPException(status_code=404, detail="Portfolio item not found")
    _save_portfolio(new_portfolio)
    return {"status": "ok", "message": "Removed from portfolio"}


# --------------- Market Trends ---------------

@app.get("/api/market/trends")
async def get_market_trends():
    """Return price history for top 10 most valuable cards, grouped by category,
    with 7-day price change percentage."""
    conn = get_db()

    # Get top 10 most valuable cards
    top_cards = conn.execute("""
        SELECT id, name, card_type, price_market, image_small, rarity
        FROM cards
        WHERE price_market IS NOT NULL
        ORDER BY price_market DESC
        LIMIT 10
    """).fetchall()

    results = []
    categories = {}

    for card in top_cards:
        card_id = card["id"]
        card_type = card["card_type"] or "other"

        # Get price history (last 30 days)
        history = conn.execute("""
            SELECT date, price_market
            FROM price_history
            WHERE card_id = ? AND price_market IS NOT NULL
            ORDER BY date ASC
        """, (card_id,)).fetchall()

        history_data = [{"date": h["date"], "price": h["price_market"]} for h in history]

        # Calculate 7-day change
        current_price = card["price_market"]
        seven_days_ago = (date.today() - timedelta(days=7)).isoformat()
        old_price_row = conn.execute("""
            SELECT price_market FROM price_history
            WHERE card_id = ? AND date <= ? AND price_market IS NOT NULL
            ORDER BY date DESC LIMIT 1
        """, (card_id, seven_days_ago)).fetchone()

        price_7d_ago = old_price_row["price_market"] if old_price_row else current_price
        change_7d_pct = round(((current_price - price_7d_ago) / price_7d_ago) * 100, 2) if price_7d_ago else 0

        card_data = {
            "card_id": card_id,
            "name": card["name"],
            "card_type": card_type,
            "rarity": card["rarity"],
            "image_small": card["image_small"],
            "current_price": current_price,
            "current_price_thb": thb(current_price),
            "price_7d_ago": price_7d_ago,
            "change_7d_pct": change_7d_pct,
            "price_history": history_data,
        }
        results.append(card_data)

        # Group by category
        if card_type not in categories:
            categories[card_type] = []
        categories[card_type].append(card_data)

    conn.close()

    return {
        "cards": results,
        "categories": categories,
        "updated_at": datetime.now().isoformat(),
    }


# --------------- Significant Movers API ---------------

@app.get("/api/market/movers")
async def get_significant_movers(
    threshold: float = Query(default=0.10, description="Min % change (0.10 = 10%)"),
    limit_count: int = Query(default=20, ge=1, le=100, alias="limit"),
):
    """Get cards with significant price changes vs their last snapshot."""
    conn = get_db()
    rows = conn.execute("""
        SELECT c.id, c.name, c.card_type, c.rarity, c.image_small,
               c.price_market AS current_price,
               ph.price_market AS old_price, ph.date AS snapshot_date
        FROM cards c
        JOIN price_history ph ON c.id = ph.card_id
        WHERE c.price_market IS NOT NULL
          AND ph.price_market IS NOT NULL
          AND ph.price_market > 0
          AND ph.date = (
              SELECT MAX(ph2.date) FROM price_history ph2
              WHERE ph2.card_id = c.id AND ph2.date < date('now')
          )
          AND ABS(c.price_market - ph.price_market) / ph.price_market > ?
          AND c.price_market > 0.50
        ORDER BY ABS(c.price_market - ph.price_market) / ph.price_market DESC
        LIMIT ?
    """, (threshold, limit_count)).fetchall()
    conn.close()

    movers = []
    for r in rows:
        pct = ((r["current_price"] - r["old_price"]) / r["old_price"]) * 100
        movers.append({
            "card_id": r["id"],
            "name": r["name"],
            "card_type": r["card_type"],
            "rarity": r["rarity"],
            "image_small": r["image_small"],
            "current_price": r["current_price"],
            "current_price_thb": thb(r["current_price"]),
            "old_price": r["old_price"],
            "old_price_thb": thb(r["old_price"]),
            "change_pct": round(pct, 2),
            "snapshot_date": r["snapshot_date"],
        })

    return {
        "movers": movers,
        "threshold_pct": round(threshold * 100, 1),
        "count": len(movers),
    }


@app.get("/api/market/overview")
async def get_market_overview():
    """Market overview: avg prices by card type, total value, price distribution."""
    conn = get_db()

    # Average price by card type
    type_stats = conn.execute("""
        SELECT card_type,
               COUNT(*) as total,
               COUNT(CASE WHEN price_market IS NOT NULL THEN 1 END) as priced,
               AVG(CASE WHEN price_market IS NOT NULL THEN price_market END) as avg_price,
               MAX(price_market) as max_price,
               SUM(CASE WHEN price_market IS NOT NULL THEN price_market ELSE 0 END) as total_value
        FROM cards GROUP BY card_type
    """).fetchall()

    # Price distribution buckets
    buckets = conn.execute("""
        SELECT
            CASE
                WHEN price_market < 1 THEN '<$1'
                WHEN price_market < 5 THEN '$1-5'
                WHEN price_market < 10 THEN '$5-10'
                WHEN price_market < 50 THEN '$10-50'
                WHEN price_market < 100 THEN '$50-100'
                WHEN price_market < 500 THEN '$100-500'
                ELSE '$500+'
            END as bucket,
            COUNT(*) as count
        FROM cards WHERE price_market IS NOT NULL
        GROUP BY bucket
        ORDER BY MIN(price_market)
    """).fetchall()

    conn.close()

    return {
        "by_type": [
            {
                "card_type": r["card_type"],
                "total": r["total"],
                "priced": r["priced"],
                "avg_price": round(r["avg_price"], 2) if r["avg_price"] else 0,
                "avg_price_thb": thb(r["avg_price"]) if r["avg_price"] else 0,
                "max_price": r["max_price"],
                "max_price_thb": thb(r["max_price"]) if r["max_price"] else None,
                "total_value": round(r["total_value"], 2),
                "total_value_thb": thb(r["total_value"]),
            }
            for r in type_stats
        ],
        "price_distribution": [{"bucket": r["bucket"], "count": r["count"]} for r in buckets],
    }


# --------------- Serve Frontend ---------------

@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    html_path = Path(__file__).parent / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


# --------------- Run ---------------

if __name__ == "__main__":
    import uvicorn
    print("CardVault v3 starting on http://localhost:3200")
    uvicorn.run(app, host="0.0.0.0", port=3200, log_level="info")
