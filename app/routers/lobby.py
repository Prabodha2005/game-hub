"""Game Hub lobby endpoints for listing supported games and managing rooms."""

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.core.rooms import (
    Difficulty,
    GameType,
    RoomMode,
    create_room,
    get_room_by_code,
    join_room,
    room_manager,
    serialize_room_for_client,
)

router = APIRouter(prefix="/api/lobby", tags=["Lobby"])


class GameCatalogItem(BaseModel):
    """Metadata describing a supported game in the Game Hub."""

    id: Literal["checkers", "chess", "poker", "omi", "tictactoe", "uno", "ludo", "304"]
    name: str
    subtitle: str
    description: str
    min_players: int
    max_players: int
    modes: list[Literal["multiplayer", "bot"]]
    status: Literal["coming_soon", "available"]
    accent: str


class CreateRoomRequest(BaseModel):
    """Request payload for creating a multiplayer or bot room."""

    game_type: GameType
    mode: RoomMode = "multiplayer"
    player_name: str = Field(default="Guest_01", min_length=1, max_length=24)
    player_id: str | None = None
    difficulty: Difficulty = "medium"
    bot_count: int = Field(default=3, ge=1, le=5)


class JoinRoomRequest(BaseModel):
    """Request payload for joining an existing room by code."""

    player_name: str = Field(default="Guest_02", min_length=1, max_length=24)
    player_id: str | None = None


class RoomSessionResponse(BaseModel):
    """Response returned when creating or joining a game room."""

    room_code: str
    game_type: GameType
    player_id: str
    color: str
    room: dict


GAME_CATALOG: list[GameCatalogItem] = [
    GameCatalogItem(
        id="checkers",
        name="Checkers (Dam)",
        subtitle="8x8 & Tactical Capture Rules",
        description=(
            "Classic diagonal captures, mandatory multi-jumps, king promotions, "
            "and real-time WebSocket rooms or solo play against a Minimax bot."
        ),
        min_players=2,
        max_players=2,
        modes=["multiplayer", "bot"],
        status="available",
        accent="emerald",
    ),
    GameCatalogItem(
        id="chess",
        name="Chess",
        subtitle="Full FIDE Ruleset & Stockfish AI",
        description=(
            "Complete standard chess with castling, en passant, promotion, "
            "SAN move history, and either room-code multiplayer or Stockfish opponent."
        ),
        min_players=2,
        max_players=2,
        modes=["multiplayer", "bot"],
        status="available",
        accent="indigo",
    ),
    GameCatalogItem(
        id="poker",
        name="Texas Hold'em Poker",
        subtitle="No-Limit Tables & Blinds",
        description=(
            "Multi-seat tables with hole cards, community rounds, pot tracking, "
            "7-card showdown evaluation, and configurable AI bot seats."
        ),
        min_players=2,
        max_players=6,
        modes=["multiplayer", "bot"],
        status="available",
        accent="amber",
    ),
    GameCatalogItem(
        id="omi",
        name="Omi (4-Player)",
        subtitle="Partnership Trick-Taking & Thurumpu",
        description=(
            "32-card 2v2 team trick-taking with two-phase dealing, trump selection, "
            "Kapothi sweeps, and a race to 10 match tokens with partner AI."
        ),
        min_players=4,
        max_players=4,
        modes=["multiplayer", "bot"],
        status="available",
        accent="emerald",
    ),
    GameCatalogItem(
        id="tictactoe",
        name="Tic-Tac-Toe",
        subtitle="3x3 Tactical Grid & Minimax",
        description=(
            "Classic 3x3 head-to-head strategy with real-time WebSocket rooms "
            "or solo play against Casual and Unbeatable Alpha-Beta Minimax AI."
        ),
        min_players=2,
        max_players=2,
        modes=["multiplayer", "bot"],
        status="available",
        accent="emerald",
    ),
    GameCatalogItem(
        id="uno",
        name="UNO",
        subtitle="108-Card Color & Action Shedding",
        description=(
            "Classic 2-4 player UNO with Skip, Reverse, +2, Wild +4, "
            "live Call UNO penalties, opponent card masking, and AI bots."
        ),
        min_players=2,
        max_players=4,
        modes=["multiplayer", "bot"],
        status="available",
        accent="amber",
    ),
    GameCatalogItem(
        id="ludo",
        name="Ludo",
        subtitle="Classic 4-Color Cross Race",
        description=(
            "2-4 player tactical race with 8 star safe zones, capture bonus rolls, "
            "three-6s forfeit rule, exact finish triangle, and smart AI bots."
        ),
        min_players=2,
        max_players=4,
        modes=["multiplayer", "bot"],
        status="available",
        accent="emerald",
    ),
    GameCatalogItem(
        id="304",
        name="304 (4-Player)",
        subtitle="Partnership Bidding & Hidden Trump",
        description=(
            "Sri Lankan 32-card 2v2 bidding game (160-304) with J-9-A-10 ranking, "
            "closed/open Trump reveal, 1.4s trick display, and 22-token bank."
        ),
        min_players=4,
        max_players=4,
        modes=["multiplayer", "bot"],
        status="available",
        accent="emerald",
    ),
]


@router.get("/games", response_model=list[GameCatalogItem])
async def list_games() -> list[GameCatalogItem]:
    """Return the catalog of supported games and available play modes."""
    return GAME_CATALOG


@router.post(
    "/rooms",
    response_model=RoomSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_game_room(payload: CreateRoomRequest) -> RoomSessionResponse:
    """Create a new game room in Redis and return the creator's seat details."""
    try:
        room, pid, color = await create_room(
            game_type=payload.game_type,
            mode=payload.mode,
            player_name=payload.player_name,
            player_id=payload.player_id,
            difficulty=payload.difficulty,
            bot_count=payload.bot_count,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    return RoomSessionResponse(
        room_code=room["room_code"],
        game_type=room["game_type"],
        player_id=pid,
        color=color,
        room=serialize_room_for_client(room, viewer_player_id=pid),
    )


@router.get("/rooms/{room_code}")
async def fetch_room(room_code: str, player_id: str | None = None) -> dict:
    """Fetch public room metadata and current state by 6-character room code."""
    room = await get_room_by_code(room_code)
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found or has expired.",
        )
    return serialize_room_for_client(room, viewer_player_id=player_id)


@router.post("/rooms/{room_code}/join", response_model=RoomSessionResponse)
async def join_game_room(
    room_code: str, payload: JoinRoomRequest
) -> RoomSessionResponse:
    """Join an existing room by code or reconnect an existing player."""
    try:
        room, pid, color = await join_room(
            room_code=room_code,
            player_name=payload.player_name,
            player_id=payload.player_id,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc

    await room_manager.broadcast_room_state(room)

    return RoomSessionResponse(
        room_code=room["room_code"],
        game_type=room["game_type"],
        player_id=pid,
        color=color,
        room=serialize_room_for_client(room, viewer_player_id=pid),
    )
