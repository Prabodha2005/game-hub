"""Game Hub lobby endpoints for listing supported games and modes."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/api/lobby", tags=["Lobby"])


class GameCatalogItem(BaseModel):
    """Metadata describing a supported game in the Game Hub."""

    id: Literal["checkers", "chess", "poker"]
    name: str
    subtitle: str
    description: str
    min_players: int
    max_players: int
    modes: list[Literal["multiplayer", "bot"]]
    status: Literal["coming_soon", "available"]
    accent: str


GAME_CATALOG: list[GameCatalogItem] = [
    GameCatalogItem(
        id="checkers",
        name="Checkers (Dam)",
        subtitle="8x8 & International Tactical Board",
        description=(
            "Classic diagonal captures, king promotions, and multi-jump combos "
            "with real-time WebSocket rooms or solo play against a tactical bot."
        ),
        min_players=2,
        max_players=2,
        modes=["multiplayer", "bot"],
        status="coming_soon",
        accent="emerald",
    ),
    GameCatalogItem(
        id="chess",
        name="Chess",
        subtitle="Full FIDE Ruleset & Time Controls",
        description=(
            "Complete standard chess with castling, en passant, promotion, "
            "move history, and either room-code multiplayer or AI opponent."
        ),
        min_players=2,
        max_players=2,
        modes=["multiplayer", "bot"],
        status="coming_soon",
        accent="indigo",
    ),
    GameCatalogItem(
        id="poker",
        name="Texas Hold'em Poker",
        subtitle="No-Limit Tables & Blinds",
        description=(
            "Multi-seat tables with hole cards, community rounds, pot tracking, "
            "showdown evaluation, and configurable bot seats."
        ),
        min_players=2,
        max_players=6,
        modes=["multiplayer", "bot"],
        status="coming_soon",
        accent="amber",
    ),
]


@router.get("/games", response_model=list[GameCatalogItem])
async def list_games() -> list[GameCatalogItem]:
    """Return the catalog of supported games and available play modes."""
    return GAME_CATALOG
