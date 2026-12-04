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
from app.games.chess.engine import create_initial_state as create_chess_state
from app.games.tictactoe.engine import create_initial_state as create_tictactoe_state
from app.games.ludo.engine import (
    add_player_to_table as add_ludo_player,
    create_initial_state as create_ludo_state,
    reset_match as reset_ludo_match,
)
from app.games.omi.engine import (
    add_player_to_table as add_omi_player,
    create_initial_state as create_omi_state,
    mask_state_for_viewer as mask_omi_state,
    reset_match as reset_omi_match,
)
from app.games.poker.engine import (
    add_player_to_table as add_poker_player,
    create_initial_state as create_poker_state,
    mask_state_for_viewer as mask_poker_state,
    reset_table_match as reset_poker_match,
)
from app.games.three_oh_four.engine import (
    add_player_to_table as add_304_player,
    create_initial_state as create_304_state,
    mask_state_for_viewer as mask_304_state,
    reset_match as reset_304_match,
)
from app.games.uno.engine import (
    add_player_to_table as add_uno_player,
    create_initial_state as create_uno_state,
    mask_state_for_viewer as mask_uno_state,
    reset_match as reset_uno_match,
)

logger = logging.getLogger(__name__)

ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 6
ROOM_TTL_SECONDS = 7200  # 2 hours

GameType = Literal["checkers", "chess", "poker", "omi", "tictactoe", "uno", "ludo", "304"]
RoomMode = Literal["multiplayer", "bot"]
Difficulty = Literal["easy", "medium", "hard", "casual", "unbeatable"]

MULTI_SEAT_GAMES: tuple[str, ...] = ("poker", "omi", "uno", "ludo", "304")

GAME_STATE_FACTORIES: dict[str, Callable[[], dict[str, Any]]] = {
    "checkers": create_checkers_state,
    "chess": create_chess_state,
    "tictactoe": create_tictactoe_state,
}

GAME_SEATS: dict[str, tuple[str, str]] = {
    "checkers": ("red", "black"),
    "chess": ("white", "black"),
    "tictactoe": ("x", "o"),
}


def _room_key(game_type: str, room_code: str) -> str:
    return f"room:{game_type}:{room_code.upper()}"


def _lookup_key(room_code: str) -> str:
    return f"room_lookup:{room_code.upper()}"


def _generate_room_code() -> str:
    return "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))


def public_game_state(
    state: dict[str, Any],
    game_type: str = "",
    viewer_player_id: str | None = None,
) -> dict[str, Any]:
    """Return a client-safe copy of the game state with private fields masked."""
    if game_type == "poker":
        return mask_poker_state(state, viewer_player_id)
    if game_type == "omi":
        return mask_omi_state(state, viewer_player_id)
    if game_type == "uno":
        return mask_uno_state(state, viewer_player_id)
    if game_type == "304":
        return mask_304_state(state, viewer_player_id)
    return {
        key: value
        for key, value in state.items()
        if key not in ("position_counts", "pending_path", "deck")
    }


def serialize_room_for_client(
    room: dict[str, Any],
    viewer_player_id: str | None = None,
) -> dict[str, Any]:
    """Return a client-friendly room payload with sanitized/masked game_state."""
    return {
        "room_code": room["room_code"],
        "game_type": room["game_type"],
        "mode": room["mode"],
        "difficulty": room.get("difficulty"),
        "status": room["status"],
        "players": room["players"],
        "game_state": public_game_state(
            room["game_state"],
            game_type=room["game_type"],
            viewer_player_id=viewer_player_id,
        ),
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


def sync_table_players_map(game_state: dict[str, Any]) -> dict[str, Any]:
    """Mirror multi-seat (Poker/Omi) table seats into room['players'] dictionary."""
    return {
        f"seat_{p['seat']}": {
            "id": p["id"],
            "name": p["name"],
            "is_bot": p["is_bot"],
            "connected": p["connected"],
            "seat": p["seat"],
        }
        for p in game_state.get("players", [])
    }


async def create_room(
    game_type: str,
    mode: RoomMode,
    player_name: str,
    player_id: str | None = None,
    difficulty: Difficulty = "medium",
    bot_count: int = 3,
) -> tuple[dict[str, Any], str, str]:
    """Create a new game room in Redis and return (room, player_id, seat_key)."""
    if game_type not in GAME_STATE_FACTORIES and game_type not in MULTI_SEAT_GAMES:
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

    if game_type == "poker":
        poker_state = create_poker_state(
            creator_id=pid,
            creator_name=clean_name,
            mode=mode,
            bot_count=bot_count,
            difficulty=difficulty,
        )
        room = {
            "room_code": room_code,
            "game_type": "poker",
            "mode": mode,
            "difficulty": difficulty if mode == "bot" else None,
            "status": "playing" if mode == "bot" else "waiting",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "players": sync_table_players_map(poker_state),
            "game_state": poker_state,
        }
        await save_room(room)
        return room, pid, "seat_0"

    if game_type == "omi":
        omi_state = create_omi_state(
            creator_id=pid,
            creator_name=clean_name,
            mode=mode,
            difficulty=difficulty,
        )
        room = {
            "room_code": room_code,
            "game_type": "omi",
            "mode": mode,
            "difficulty": difficulty,
            "status": "playing" if mode == "bot" else "waiting",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "players": sync_table_players_map(omi_state),
            "game_state": omi_state,
        }
        await save_room(room)
        return room, pid, "seat_0"

    if game_type == "uno":
        uno_state = create_uno_state(
            creator_id=pid,
            creator_name=clean_name,
            mode=mode,
            bot_count=bot_count,
            difficulty=difficulty,
        )
        room = {
            "room_code": room_code,
            "game_type": "uno",
            "mode": mode,
            "difficulty": difficulty if mode == "bot" else None,
            "status": "playing" if mode == "bot" else "waiting",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "players": sync_table_players_map(uno_state),
            "game_state": uno_state,
        }
        await save_room(room)
        return room, pid, "seat_0"

    if game_type == "ludo":
        ludo_state = create_ludo_state(
            creator_id=pid,
            creator_name=clean_name,
            mode=mode,
            bot_count=bot_count,
            difficulty=difficulty,
        )
        room = {
            "room_code": room_code,
            "game_type": "ludo",
            "mode": mode,
            "difficulty": difficulty if mode == "bot" else None,
            "status": "playing" if mode == "bot" else "waiting",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "players": sync_table_players_map(ludo_state),
            "game_state": ludo_state,
        }
        await save_room(room)
        return room, pid, "seat_0"

    if game_type == "304":
        state_304 = create_304_state(
            creator_id=pid,
            creator_name=clean_name,
            mode=mode,
            difficulty=difficulty,
        )
        room = {
            "room_code": room_code,
            "game_type": "304",
            "mode": mode,
            "difficulty": difficulty if mode == "bot" else None,
            "status": "playing" if mode == "bot" else "waiting",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "players": sync_table_players_map(state_304),
            "game_state": state_304,
        }
        await save_room(room)
        return room, pid, "seat_0"

    first_seat, second_seat = GAME_SEATS[game_type]

    players: dict[str, Any] = {
        first_seat: {
            "id": pid,
            "name": clean_name,
            "is_bot": False,
            "connected": False,
        },
        second_seat: None,
    }
    status = "waiting"

    if mode == "bot":
        bot_label = "Stockfish" if game_type == "chess" else "Bot"
        players[second_seat] = {
            "id": "bot",
            "name": f"{bot_label} ({difficulty.capitalize()})",
            "is_bot": True,
            "connected": True,
        }
        status = "playing"

    room = {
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
    return room, pid, first_seat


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

    if room["game_type"] in MULTI_SEAT_GAMES:
        add_fn_map = {
            "poker": add_poker_player,
            "omi": add_omi_player,
            "uno": add_uno_player,
            "ludo": add_ludo_player,
            "304": add_304_player,
        }
        add_fn = add_fn_map[room["game_type"]]
        if player_id:
            for seat_key, seat in players.items():
                if seat and not seat.get("is_bot") and seat.get("id") == player_id:
                    room["game_state"] = add_fn(
                        room["game_state"], player_id, clean_name
                    )
                    room["players"] = sync_table_players_map(room["game_state"])
                    await save_room(room)
                    return room, player_id, seat_key

        if room["mode"] == "bot":
            raise ValueError("This is a single-player bot table.")

        new_pid = player_id.strip() if player_id else uuid4().hex
        room["game_state"] = add_fn(room["game_state"], new_pid, clean_name)
        room["players"] = sync_table_players_map(room["game_state"])
        if room["game_type"] in ("omi", "uno", "ludo", "304") and room["game_state"].get("phase") != "waiting":
            room["status"] = "playing"
        await save_room(room)
        seat_key = next(
            k for k, v in room["players"].items() if v["id"] == new_pid
        )
        return room, new_pid, seat_key

    first_seat, second_seat = GAME_SEATS.get(room["game_type"], ("red", "black"))

    # Allow reconnection by matching player_id
    if player_id:
        for color in (first_seat, second_seat):
            seat = players.get(color)
            if seat and not seat.get("is_bot") and seat.get("id") == player_id:
                seat["name"] = clean_name
                await save_room(room)
                return room, player_id, color

    if room["mode"] == "bot":
        raise ValueError("This is a single-player bot room.")

    if players.get(second_seat) is None:
        new_pid = player_id.strip() if player_id else uuid4().hex
        players[second_seat] = {
            "id": new_pid,
            "name": clean_name,
            "is_bot": False,
            "connected": False,
        }
        room["status"] = "playing"
        await save_room(room)
        return room, new_pid, second_seat

    raise PermissionError("Room is already full.")


async def restart_room_game(game_type: str, room_code: str) -> dict[str, Any] | None:
    """Reset the room's game state while preserving players."""
    room = await get_room(game_type, room_code)
    if room is None:
        return None

    if game_type == "poker":
        room["game_state"] = reset_poker_match(room["game_state"])
        room["players"] = sync_table_players_map(room["game_state"])
        room["match_recorded"] = False
        room["status"] = (
            "playing"
            if room["game_state"]["phase"] in ("preflop", "flop", "turn", "river")
            else "waiting"
        )
        await save_room(room)
        return room

    if game_type == "omi":
        room["game_state"] = reset_omi_match(room["game_state"])
        room["players"] = sync_table_players_map(room["game_state"])
        room["match_recorded"] = False
        room["status"] = (
            "playing" if room["game_state"]["phase"] != "waiting" else "waiting"
        )
        await save_room(room)
        return room

    if game_type == "uno":
        room["game_state"] = reset_uno_match(room["game_state"])
        room["players"] = sync_table_players_map(room["game_state"])
        room["match_recorded"] = False
        room["status"] = (
            "playing" if room["game_state"]["phase"] == "playing" else "waiting"
        )
        await save_room(room)
        return room

    if game_type == "ludo":
        room["game_state"] = reset_ludo_match(room["game_state"])
        room["players"] = sync_table_players_map(room["game_state"])
        room["match_recorded"] = False
        room["status"] = (
            "playing" if room["game_state"]["phase"] == "playing" else "waiting"
        )
        await save_room(room)
        return room

    if game_type == "304":
        room["game_state"] = reset_304_match(room["game_state"])
        room["players"] = sync_table_players_map(room["game_state"])
        room["match_recorded"] = False
        room["status"] = (
            "playing" if room["game_state"]["phase"] != "waiting" else "waiting"
        )
        await save_room(room)
        return room

    if game_type not in GAME_STATE_FACTORIES:
        raise ValueError(f"Unsupported game type: {game_type}")

    room["game_state"] = GAME_STATE_FACTORIES[game_type]()
    room["match_recorded"] = False
    players = room["players"]
    seats = GAME_SEATS.get(game_type, ("red", "black"))
    both_ready = all(players.get(seat) is not None for seat in seats)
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
        changed = False
        for seat in room["players"].values():
            if seat and not seat.get("is_bot") and seat.get("id") == player_id:
                seat["connected"] = connected
                changed = True
                break
        if game_type in MULTI_SEAT_GAMES:
            for p in room["game_state"].get("players", []):
                if not p.get("is_bot") and p.get("id") == player_id:
                    p["connected"] = connected
                    changed = True
                    break
        if changed:
            await save_room(room)
    return room


async def update_player_name(
    game_type: str,
    room_code: str,
    player_id: str | None,
    new_name: str,
) -> dict[str, Any] | None:
    """Update an active player's display name in Redis room and table state."""
    room = await get_room(game_type, room_code)
    if room is None or not player_id:
        return None

    cleaned = new_name.strip()[:24]
    if not cleaned:
        return None

    changed = False
    for seat in room["players"].values():
        if seat and not seat.get("is_bot") and seat.get("id") == player_id:
            if seat.get("name") != cleaned:
                seat["name"] = cleaned
                changed = True
            break

    if game_type in MULTI_SEAT_GAMES:
        for p in room["game_state"].get("players", []):
            if not p.get("is_bot") and p.get("id") == player_id:
                if p.get("name") != cleaned:
                    p["name"] = cleaned
                    changed = True
                break

    if changed:
        await save_room(room)
    return room if changed else None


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

    async def broadcast_room_state(self, room: dict[str, Any]) -> None:
        """Broadcast room state, personalizing per recipient when state privacy applies."""
        game_type = room["game_type"]
        code = room["room_code"].upper()
        if game_type not in MULTI_SEAT_GAMES:
            await self.broadcast(
                game_type,
                code,
                {
                    "type": "state_update",
                    "room": serialize_room_for_client(room),
                },
            )
            return

        key = self._key(game_type, code)
        entries = list(self._connections.get(key, []))
        dead: list[WebSocket] = []

        for ws, pid in entries:
            try:
                await ws.send_json(
                    {
                        "type": "state_update",
                        "room": serialize_room_for_client(room, viewer_player_id=pid),
                    }
                )
            except Exception:
                dead.append(ws)

        for ws in dead:
            self.disconnect(ws, game_type, code)


room_manager = RoomConnectionManager()
