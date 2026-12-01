"""WebSocket endpoint for real-time game room state synchronization."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.rooms import (
    find_player_color,
    get_room,
    restart_room_game,
    room_manager,
    save_room,
    serialize_room_for_client,
    set_player_connected,
)
from app.games.checkers.bot import Difficulty, choose_best_move
from app.games.checkers.engine import apply_step_move, apply_turn_sequence

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket"])

_room_locks: dict[tuple[str, str], asyncio.Lock] = {}


def _get_room_lock(game_type: str, room_code: str) -> asyncio.Lock:
    key = (game_type, room_code.upper())
    lock = _room_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _room_locks[key] = lock
    return lock


@router.websocket("/ws/{game_type}/{room_code}")
async def game_room_ws(
    websocket: WebSocket,
    game_type: str,
    room_code: str,
    player_id: str | None = Query(default=None),
) -> None:
    """Handle real-time WebSocket communication for a specific game room."""
    code = room_code.strip().upper()
    room = await get_room(game_type, code)
    if room is None:
        await websocket.accept()
        await room_manager.send_personal(
            websocket,
            {"type": "error", "message": "Room not found or has expired."},
        )
        await websocket.close(code=4004)
        return

    await room_manager.connect(websocket, game_type, code, player_id)
    updated_room = await set_player_connected(game_type, code, player_id, True)
    if updated_room:
        await room_manager.broadcast(
            game_type,
            code,
            {
                "type": "state_update",
                "room": serialize_room_for_client(updated_room),
            },
        )

    lock = _get_room_lock(game_type, code)

    try:
        while True:
            payload: dict[str, Any] = await websocket.receive_json()
            msg_type = payload.get("type")

            if msg_type == "ping":
                await room_manager.send_personal(websocket, {"type": "pong"})
                continue

            if msg_type == "restart":
                async with lock:
                    current_room = await get_room(game_type, code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "Room no longer exists."},
                        )
                        continue
                    if find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "Only room players can restart."},
                        )
                        continue

                    restarted = await restart_room_game(game_type, code)
                    if restarted:
                        await room_manager.broadcast(
                            game_type,
                            code,
                            {
                                "type": "state_update",
                                "room": serialize_room_for_client(restarted),
                            },
                        )
                continue

            if msg_type == "move":
                bot_turn_needed = False
                expected_move_count = 0
                difficulty: Difficulty = "medium"

                async with lock:
                    current_room = await get_room(game_type, code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "Room not found."},
                        )
                        continue

                    if current_room["status"] != "playing":
                        await room_manager.send_personal(
                            websocket,
                            {
                                "type": "error",
                                "message": "Waiting for opponent or game already ended.",
                            },
                        )
                        continue

                    player_color = find_player_color(current_room, player_id)
                    if player_color is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated in this room."},
                        )
                        continue

                    game_state = current_room["game_state"]
                    if game_state["turn"] != player_color:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "It is not your turn."},
                        )
                        continue

                    if game_type != "checkers":
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": f"{game_type} is not playable yet."},
                        )
                        continue

                    try:
                        from_pos = payload.get("from")
                        to_pos = payload.get("to")
                        if not (isinstance(from_pos, list) and isinstance(to_pos, list)):
                            raise ValueError("Invalid move payload.")
                        next_state = apply_step_move(game_state, from_pos, to_pos)
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": str(exc)},
                        )
                        continue

                    current_room["game_state"] = next_state
                    if next_state.get("winner") is not None:
                        current_room["status"] = "finished"

                    await save_room(current_room)
                    await room_manager.broadcast(
                        game_type,
                        code,
                        {
                            "type": "state_update",
                            "room": serialize_room_for_client(current_room),
                        },
                    )

                    if (
                        current_room["mode"] == "bot"
                        and current_room["status"] == "playing"
                        and next_state["turn"] == "black"
                    ):
                        bot_turn_needed = True
                        expected_move_count = next_state["move_count"]
                        difficulty = current_room.get("difficulty") or "medium"

                if bot_turn_needed:
                    await asyncio.sleep(0.25)
                    async with lock:
                        latest_room = await get_room(game_type, code)
                        if (
                            latest_room
                            and latest_room["status"] == "playing"
                            and latest_room["game_state"]["turn"] == "black"
                            and latest_room["game_state"]["move_count"] == expected_move_count
                        ):
                            bot_seq = await asyncio.to_thread(
                                choose_best_move,
                                latest_room["game_state"]["board"],
                                "black",
                                difficulty,
                            )
                            bot_state = apply_turn_sequence(
                                latest_room["game_state"], bot_seq
                            )
                            latest_room["game_state"] = bot_state
                            if bot_state.get("winner") is not None:
                                latest_room["status"] = "finished"
                            await save_room(latest_room)
                            await room_manager.broadcast(
                                game_type,
                                code,
                                {
                                    "type": "state_update",
                                    "room": serialize_room_for_client(latest_room),
                                },
                            )
                continue

            await room_manager.send_personal(
                websocket,
                {"type": "error", "message": f"Unknown message type: {msg_type}"},
            )

    except WebSocketDisconnect:
        removed_pid, still_connected = room_manager.disconnect(websocket, game_type, code)
        if removed_pid and not still_connected:
            latest = await set_player_connected(game_type, code, removed_pid, False)
            if latest:
                await room_manager.broadcast(
                    game_type,
                    code,
                    {
                        "type": "state_update",
                        "room": serialize_room_for_client(latest),
                    },
                )
    except Exception as exc:
        logger.exception("Unexpected WebSocket error in room %s/%s: %s", game_type, code, exc)
        removed_pid, still_connected = room_manager.disconnect(websocket, game_type, code)
        if removed_pid and not still_connected:
            await set_player_connected(game_type, code, removed_pid, False)
