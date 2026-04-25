# CardVault

Pokemon trading card price tracker, portfolio manager, and price alert system.
39,956+ cards indexed with Thai Baht (THB) market pricing.

![CardVault screenshot](docs/screenshot.png)

## Features

- **39,956+ Pokemon cards** with THB pricing (Yu-Gi-Oh, Magic: The Gathering, One Piece TCG also supported)
- **Portfolio tracker** — track your collection value over time with daily snapshots
- **Configurable price alerts** — get notified via Telegram or LINE when cards hit your target price
- **4-language i18n** — Thai / English / Japanese / Chinese
- **PSA grading integration** — condition-aware pricing
- **Market trend charts** — 30-day price history visualization
- **Bulk-paste portfolio import** — paste a list, auto-match cards
- **Daily price snapshots** — automated nightly price history

## Demo

Live at [getwitly.com/cardvault.html](https://getwitly.com/cardvault.html)

## Stack

- **Backend:** Python / FastAPI
- **Database:** SQLite (39,956 cards, price history)
- **Frontend:** Single-page HTML + Chart.js (no framework)
- **Notifications:** Telegram Bot API + LINE Notify
- **Price data:** Pokemon TCG API, with scraper support for secondary market

## Run Locally

```bash
git clone https://github.com/esco-gabo/cardvault
cd cardvault

# Install dependencies
pip install fastapi uvicorn httpx python-dotenv

# Configure
cp .env.example .env
# Edit .env with your Telegram bot token (optional — alerts won't work without it)

# Start server
python app.py
# Open http://localhost:3200
```

## Configuration

All config via environment variables (see `.env.example`):

| Variable | Description | Required |
|----------|-------------|----------|
| `PORT` | Server port (default: 3200) | No |
| `DATABASE_PATH` | SQLite DB path (default: `./pokemon.db`) | No |
| `TG_BOT_TOKEN` | Telegram bot token for price alerts | No |
| `TG_CHAT_ID` | Telegram chat ID to receive alerts | No |
| `LINE_NOTIFY_TOKEN` | LINE Notify token (optional) | No |
| `WITLY_URL` | Public URL shown in alert messages | No |

## Known Issues

- **Price alert pipeline** has a known issue — alerts are not currently sent even when triggered. See [#1](../../issues/1). PRs welcome.
- **Snapshot timer** may show stale prices if the service restarts; trigger manually via `/api/snapshot`.

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /api/health` | Health check |
| `GET /api/cards` | Browse cards (supports `?q=`, `?type=`, `?page=`) |
| `POST /api/snapshot` | Trigger price snapshot |
| `GET /api/alerts/check` | Check price alerts |
| `GET /api/market/movers` | Cards with >10% price change |
| `GET /api/market/overview` | Market trend summary |
| `GET /api/portfolio` | Get portfolio |
| `POST /api/portfolio` | Add card to portfolio |

## Built With

- Beer × Claude Code (Anthropic) — 2026
- AI-assisted end-to-end development
- Part of [Witly's open-source AI-build portfolio](https://getwitly.com)

## Maintenance Status

**MAINTAINED in production** at getwitly.com/cardvault.html.

Active development paused. Community engagement review scheduled for **2026-10-25** — if there's community interest, development will resume; otherwise the project will be archived.

Contributions welcome! Bug reports, PRs, and feature requests are open.

## License

[AGPL-3.0](LICENSE) — free to use, modify, and self-host. If you deploy a modified version as a service, the AGPL requires you to open-source your changes.
