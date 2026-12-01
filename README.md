# Online Game Hub — Modern Tabletop Club

A modular, real-time multiplayer and AI-bot tabletop gaming platform built with **FastAPI**, **WebSockets**, **Redis**, **PostgreSQL**, **Stockfish**, and **Tailwind CSS** — featuring a unified **"Modern Tabletop Club"** aesthetic with persistent Light/Dark mode and synthesized **Web Audio API** sound effects.

---
Live Demo: [https://game-pub.up.railway.app](https://game-pub.up.railway.app)
## Supported Games

| Game | Modes | Engine & AI |
| :--- | :--- | :--- |
| **Checkers (Dam)** | 2P Room Code / Solo vs. Bot | Full 8x8 mandatory-capture & multi-jump rules, King promotion, 40-move & repetition draw detection, and **Minimax + Alpha-Beta** AI (`Easy / Medium / Hard`). |
| **Chess** | 2P Room Code / Solo vs. Stockfish | Complete FIDE rules via `python-chess` (castling, en passant, selectable pawn promotion, SAN history, check/checkmate/draw detection) powered by native **Stockfish UCI** (with pure-Python fallback). |
| **Texas Hold'em Poker** | 2–6P Room Code / Solo vs. Bots | No-Limit Hold'em with Dealer button, blinds, 7-card best-5 evaluator, side-pot & split-pot resolution, **per-recipient hole-card privacy masking**, and pot-odds AI bots. |
| **Omi (4-Player)** | 4P 2v2 Partnership / Solo vs. Bots | 32-card deck (`7`–`A`), two-phase dealing, Trump (`Thurumpu`) selection, strict follow-suit enforcement, Kapothi sweeps (`+3`), carryover ties, **10-token race**, and **partner-aware AI**. |

---

## System Architecture

```mermaid
flowchart LR
    Client["Browser UI\n(Tailwind CSS, Vanilla JS, SoundFX)"]
    API["FastAPI Backend\n(REST + /ws/{game_type}/{room_code})"]
    Redis[("Redis\nLive Room & Board State")]
    PG[("PostgreSQL\nMatchHistory & Leaderboard")]
    SF["Stockfish Engine\n(UCI Subprocess)"]

    Client <-- "JSON / Personalized WebSockets" --> API
    API <-- "Room Lookup & State Sync" --> Redis
    API <-- "Async SQLAlchemy" --> PG
    API <-- "python-chess" --> SF
```

### Engineering Highlights
- **Real-Time WebSocket Room Manager (`app/core/rooms.py`):** Generates collision-checked 6-character room codes stored in Redis with TTL, supports tab-safe session reconnection, and serializes per-recipient state payloads so hidden cards in **Poker** (`["??", "??"]`) and **Omi** are never leaked over the wire.
- **Zero-Asset Synthesized Audio (`frontend/static/js/sound.js`):** Procedural Web Audio API synthesizer generating tactile piece thuds, double-snap captures, check chimes, card dealing swishes, ceramic chip clinks, wood knocks, and win/loss cadences with `localStorage` mute persistence.
- **Persistent Match Ledger (`app/models/match.py`, `app/routers/leaderboard.py`):** Automatically records finished matches from all 4 games into PostgreSQL on completion and serves filterable leaderboard standings and recent match history.
- **Cloud-Ready Config (`app/core/config.py`, `render.yaml`):** Normalizes `postgres://` and `postgresql://` connection strings to `postgresql+asyncpg://` automatically and includes a Render Blueprint (`render.yaml`).

---

## Tech Stack

- **Backend:** Python 3.12, FastAPI, Uvicorn, WebSockets, SQLAlchemy (Async), `asyncpg`, `python-chess`
- **State & Persistence:** Redis 7 (live rooms & game state), PostgreSQL 16 (match history & leaderboard)
- **AI Engines:** Native Stockfish UCI, Minimax with Alpha-Beta Pruning, Pot-Odds Poker Heuristics, Partner-Aware Omi AI
- **Frontend:** HTML5, Tailwind CSS (CDN, `darkMode: 'class'`), Vanilla JavaScript, Lucide Icons, Web Audio API
- **Infrastructure:** Docker, Docker Compose, Render Blueprint (`render.yaml`)

---

## Project Structure

```text
game-hub/
├── app/
│   ├── core/
│   │   ├── config.py          # Environment config & postgres:// -> asyncpg normalization
│   │   ├── database.py        # Async SQLAlchemy engine, health check & auto-migration
│   │   ├── redis_client.py    # Async Redis pool & PING health check
│   │   └── rooms.py           # Redis room manager & personalized WebSocket broadcaster
│   ├── games/
│   │   ├── checkers/          # Checkers engine & Minimax Alpha-Beta bot
│   │   ├── chess/             # python-chess FIDE engine & Stockfish UCI bot
│   │   ├── poker/             # No-Limit Hold'em engine, 7-card evaluator & bot
│   │   └── omi/               # 4-player Omi rules engine & partner-aware AI bot
│   ├── models/
│   │   └── match.py           # MatchHistory SQLAlchemy ORM model
│   ├── routers/
│   │   ├── health.py          # GET /health (PostgreSQL + Redis verification)
│   │   ├── leaderboard.py     # POST /api/matches & GET /api/leaderboard
│   │   ├── lobby.py           # Game catalog & room create/join/fetch endpoints
│   │   └── ws.py              # Unified /ws/{game_type}/{room_code} endpoint
│   └── main.py                # FastAPI entrypoint, static mount & HTML routes
├── frontend/
│   ├── static/js/sound.js     # Shared Web Audio API SoundFX synthesizer
│   ├── index.html             # Lobby, Room Join, & Club Standings Leaderboard
│   ├── checkers.html          # Checkers arena
│   ├── chess.html             # Chess arena + Pawn Promotion modal
│   ├── poker.html             # Texas Hold'em felt table
│   └── omi.html               # 4-seat Omi partnership felt table
├── Dockerfile
├── docker-compose.yml
├── render.yaml
├── requirements.txt
└── .env.example
```

---

## Local Setup (Docker Compose)

1. **Clone the repository and configure environment variables (optional — Compose includes working defaults):**
   ```bash
   cp .env.example .env
   ```

2. **Build and launch FastAPI, PostgreSQL, Redis, and Stockfish:**
   ```bash
   docker compose up --build
   ```

3. **Open the application:**
   - **Game Hub Lobby & Leaderboard:** `http://localhost:8000/`
   - **Direct Game Pages:** `/checkers`, `/chess`, `/poker`, `/omi`
   - **Health Check:** `http://localhost:8000/health`
   - **Interactive API Docs:** `http://localhost:8000/docs`

---

## Cloud Deployment (Render Blueprint)

This repository includes a [`render.yaml`](render.yaml) Blueprint defining:
- A Docker Web Service (`online-game-hub`) with `/health` check and automatic `$PORT` binding
- Managed PostgreSQL (`gamehub-postgres`)
- Managed Redis (`gamehub-redis`)

Deploy by connecting the repository in the Render Dashboard as a **Blueprint** — `DATABASE_URL` and `REDIS_URL` are wired automatically, and `MatchHistory` tables auto-migrate on startup.

---

## Screenshots

| Game Hub Lobby & Leaderboard | Chess vs. Stockfish |
| :---: | :---: |
| ![Lobby](docs/screenshots/lobby.png) | ![Chess](docs/screenshots/chess.png) |

| Texas Hold'em Poker | Omi (4-Player Partnership) |
| :---: | :---: |
| ![Poker](docs/screenshots/poker.png) | ![Omi](docs/screenshots/omi.png) |
