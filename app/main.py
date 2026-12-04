"""FastAPI entrypoint for the Online Game Hub."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.database import close_db, init_db
from app.core.redis_client import close_redis, init_redis
from app.routers import auth, health, leaderboard, lobby, ws

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
FRONTEND_INDEX = FRONTEND_DIR / "index.html"
FRONTEND_CHECKERS = FRONTEND_DIR / "checkers.html"
FRONTEND_CHESS = FRONTEND_DIR / "chess.html"
FRONTEND_POKER = FRONTEND_DIR / "poker.html"
FRONTEND_OMI = FRONTEND_DIR / "omi.html"
FRONTEND_TICTACTOE = FRONTEND_DIR / "tictactoe.html"
FRONTEND_UNO = FRONTEND_DIR / "uno.html"
FRONTEND_LUDO = FRONTEND_DIR / "ludo.html"
FRONTEND_304 = FRONTEND_DIR / "304.html"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage startup and graceful shutdown of shared infrastructure clients."""
    init_redis()
    await init_db()
    yield
    await close_redis()
    await close_db()


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(health.router)
app.include_router(lobby.router)
app.include_router(leaderboard.router)
app.include_router(ws.router)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR / "static"), name="static")


@app.get("/", include_in_schema=False)
async def serve_lobby() -> FileResponse:
    """Serve the Game Hub single-page Lobby UI."""
    return FileResponse(FRONTEND_INDEX)


@app.get("/checkers", include_in_schema=False)
@app.get("/checkers.html", include_in_schema=False)
async def serve_checkers() -> FileResponse:
    """Serve the Checkers (Dam) game page."""
    return FileResponse(FRONTEND_CHECKERS)


@app.get("/chess", include_in_schema=False)
@app.get("/chess.html", include_in_schema=False)
async def serve_chess() -> FileResponse:
    """Serve the Chess game page."""
    return FileResponse(FRONTEND_CHESS)


@app.get("/poker", include_in_schema=False)
@app.get("/poker.html", include_in_schema=False)
async def serve_poker() -> FileResponse:
    """Serve the Texas Hold'em Poker game page."""
    return FileResponse(FRONTEND_POKER)


@app.get("/omi", include_in_schema=False)
@app.get("/omi.html", include_in_schema=False)
async def serve_omi() -> FileResponse:
    """Serve the Omi 4-player trick-taking game page."""
    return FileResponse(FRONTEND_OMI)


@app.get("/tictactoe", include_in_schema=False)
@app.get("/tictactoe.html", include_in_schema=False)
async def serve_tictactoe() -> FileResponse:
    """Serve the Tic-Tac-Toe game page."""
    return FileResponse(FRONTEND_TICTACTOE)


@app.get("/uno", include_in_schema=False)
@app.get("/uno.html", include_in_schema=False)
async def serve_uno() -> FileResponse:
    """Serve the 2-4 player UNO card game page."""
    return FileResponse(FRONTEND_UNO)


@app.get("/ludo", include_in_schema=False)
@app.get("/ludo.html", include_in_schema=False)
async def serve_ludo() -> FileResponse:
    """Serve the 2-4 player Ludo board game page."""
    return FileResponse(FRONTEND_LUDO)


@app.get("/304", include_in_schema=False)
@app.get("/304.html", include_in_schema=False)
async def serve_304() -> FileResponse:
    """Serve the 304 4-player partnership bidding card game page."""
    return FileResponse(FRONTEND_304)
