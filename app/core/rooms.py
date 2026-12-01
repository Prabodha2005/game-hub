"""Redis-backed room manager and WebSocket connection coordinator."""

from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timezone
from typing import Any, Callable, Literal
from uuid import uuid4

from fastapi import WebSocket

from app.core.redis_client import get_redis
from app.games.checkers.engine import create_initial_state as create_checkers_state

logger = logging.getLogger(__name__)

ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 6
ROOM_TTL_SECONDS = 7200  # 2 hours

GameType = Literal["checkers", "chess", "poker"]
RoomMode = Literal["multiplayer", "bot"]
Difficulty = Literal["easy", "medium", "hard"]

GAME_STATE_FACTORIES: dict[str, Callable[[], dict[str, Any]]] = {
    "checkers": create_checkers_state,
}


def _room_key(game_type: str, room_code: str) -> str:
    return f"room:{game_type}:{room_code.upper()}"


def _lookup_key(room_code: str) -> str:
    return f"room_lookup:{room_code.upper()}"


def _generate_room_code() -> str:
    return "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))


def public_game_state(state: dict[str, Any]) -> dict[str, Any]:
    """Return a client-safe copy of the game state without internal search/hash maps."""
    return {
        key: value
        for key, value in state.items()
        if key not in ("position_counts", "pending_path")
    }


def serialize_room_for_client(room: dict[str, Any]) -> dict[str, Any]:
    """Return a client-friendly room payload with sanitized game_state."""
    return {
        "room_code": room["room_code"],
        "game_type": room["game_type"],
        "mode": room["mode"],
        "difficulty": room.get("difficulty"),
        "status": room["status"],
        "players": room["players"],
        "game_state": public_game_state(room["game_state"]),
    }


async def save_room(room: dict[str, Any]) -> None:
    """Persist room data and lookup index in Redis with refreshed TTL."""
    redis = get_redis()
    code = room["room_code"].upper()
    game_type = room["game_type"]
    pipe = redis.pipeline()
    pipe.set(_room_key(game_type, code), json.dumps(room), ex=ROOM_TTL_SECONDS)
    pipe.set(_lookup_key(code), game_type, ex=ROOM_TTL_SECONDS)
    await pipe.execute()


async def get_room(game_type: str, room_code: str) -> dict[str, Any] | None:
    """Fetch a room from Redis by game_type and room_code."""
    redis = get_redis()
    raw = await redis.get(_room_key(game_type, room_code))
    if not raw:
        return None
    return json.loads(raw)


async def get_room_by_code(room_code: str) -> dict[str, Any] | None:
    """Resolve a room from Redis using only its 6-character room code."""
    redis = get_redis()
    code = room_code.strip().upper()
    game_type = await redis.get(_lookup_key(code))
    if not game_type:
        return None
    return await get_room(game_type, code)


async def create_room(
    game_type: str,
    mode: RoomMode,
    player_name: str,
    player_id: str | None = None,
    difficulty: Difficulty = "medium",
) -> tuple[dict[str, Any], str, str]:
    """Create a new game room in Redis and return (room, player_id, seat_color)."""
    if game_type not in GAME_STATE_FACTORIES:
        raise ValueError(f"Game '{game_type}' is not available yet.")

    redis = get_redis()
    room_code = ""
    for _ in range(10):
        candidate = _generate_room_code()
        if not await redis.exists(_lookup_key(candidate)):
            room_code = candidate
            break
    if not room_code:
        raise RuntimeError("Unable to allocate a unique room code. Please retry.")

    clean_name = player_name.strip()[:24] or "Guest_01"
    pid = player_id.strip() if player_id else uuid4().hex

    players: dict[str, Any] = {
        "red": {
            "id": pid,
            "name": clean_name,
            "is_bot": False,
            "connected": False,
        },
        "black": None,
    }
    status = "waiting"

    if mode == "bot":
        players["black"] = {
            "id": "bot",
            "name": f"Bot ({difficulty.capitalize()})",
            "is_bot": True,
            "connected": True,
        }
        status = "playing"

    room: dict[str, Any] = {
        "room_code": room_code,
        "game_type": game_type,
        "mode": mode,
        "difficulty": difficulty if mode == "bot" else None,
        "status": status,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "players": players,
        "game_state": GAME_STATE_FACTORIES[game_type](),
    }

    await save_room(room)
    return room, pid, "red"


async def join_room(
    room_code: str,
    player_name: str,
    player_id: str | None = None,
) -> tuple[dict[str, Any], str, str]:
    """Join an existing room by code or reconnect an existing participant."""
    room = await get_room_by_code(room_code)
    if room is None:
        raise LookupError("Room not found or has expired.")

    clean_name = player_name.strip()[:24] or "Guest_02"
    players = room["players"]

    # Allow reconnection by matching player_id
    if player_id:
        for color in ("red", "black"):
            seat = players.get(color)
            if seat and not seat.get("is_bot") and seat.get("id") == player_id:
                seat["name"] = clean_name
                await save_room(room)
                return room, player_id, color

    if room["mode"] == "bot":
        raise ValueError("This is a single-player bot room.")

    if players.get("black") is None:
        new_pid = player_id.strip() if player_id else uuid4().hex
        players["black"] = {
            "id": new_pid,
            "name": clean_name,
            "is_bot": False,
            "connected": False,
        }
        room["status"] = "playing"
        await save_room(room)
        return room, new_pid, "black"

    raise PermissionError("Room is already full.")


async def restart_room_game(game_type: str, room_code: str) -> dict[str, Any] | None:
    """Reset the room's game state while preserving players."""
    room = await get_room(game_type, room_code)
    if room is None:
        return None
    if game_type not in GAME_STATE_FACTORIES:
        raise ValueError(f"Unsupported game type: {game_type}")

    room["game_state"] = GAME_STATE_FACTORIES[game_type]()
    players = room["players"]
    both_ready = players.get("red") is not None and players.get("black") is not None
    room["status"] = "playing" if both_ready else "waiting"
    await save_room(room)
    return room


async def set_player_connected(
    game_type: str,
    room_code: str,
    player_id: str | None,
    connected: bool,
) -> dict[str, Any] | None:
    """Update a player's WebSocket connection indicator in Redis."""
    room = await get_room(game_type, room_code)
    if room is None:
        return None

    if player_id:
        for seat in room["players"].values():
            if seat and not seat.get("is_bot") and seat.get("id") == player_id:
                seat["connected"] = connected
                await save_room(room)
                break
    return room


def find_player_color(room: dict[str, Any], player_id: str | None) -> str | None:
    """Return the seat color ('red' or 'black') assigned to player_id, or None."""
    if not player_id:
        return None
    for color, seat in room["players"].items():
        if seat and seat.get("id") == player_id:
            return color
    return None


class RoomConnectionManager:
    """In-process WebSocket connection registry per (game_type, room_code)."""

    def __init__(self) -> None:
        self._connections: dict[tuple[str, str], list[tuple[WebSocket, str | None]]] = {}

    def _key(self, game_type: str, room_code: str) -> tuple[str, str]:
        return (game_type, room_code.upper())

    async def connect(
        self,
        websocket: WebSocket,
        game_type: str,
        room_code: str,
        player_id: str | None,
    ) -> None:
        await websocket.accept()
        key = self._key(game_type, room_code)
        self._connections.setdefault(key, []).append((websocket, player_id))

    def disconnect(
        self,
        websocket: WebSocket,
        game_type: str,
        room_code: str,
    ) -> tuple[str | None, bool]:
        """Remove a WebSocket and return (player_id, has_other_sockets_for_player)."""
        key = self._key(game_type, room_code)
        entries = self._connections.get(key, [])
        removed_pid: str | None = None
        remaining: list[tuple[WebSocket, str | None]] = []

        for ws, pid in entries:
            if ws is websocket:
                removed_pid = pid
            else:
                remaining.append((ws, pid))

        if remaining:
            self._connections[key] = remaining
        else:
            self._connections.pop(key, None)

        still_connected = (
            removed_pid is not None
            and any(pid == removed_pid for _, pid in remaining)
        )
        return removed_pid, still_connected

    async def send_personal(self, websocket: WebSocket, payload: dict[str, Any]) -> None:
        await websocket.send_json(payload)

    async def broadcast(
        self, game_type: str, room_code: str, payload: dict[str, Any]
    ) -> None:
        key = self._key(game_type, room_code)
        entries = list(self._connections.get(key, []))
        dead: list[WebSocket] = []

        for ws, _ in entries:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)

        for ws in dead:
            self.disconnect(ws, game_type, room_code)


room_manager = RoomConnectionManager()
