"""WebSocket endpoint for real-time game room state synchronization."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.rooms import (
    GAME_SEATS,
    find_player_color,
    get_room,
    restart_room_game,
    room_manager,
    save_room,
    set_player_connected,
    sync_table_players_map,
    update_player_name,
)
from app.games.checkers.bot import Difficulty, choose_best_move as choose_checkers_move
from app.games.checkers.engine import (
    apply_step_move as apply_checkers_step_move,
    apply_turn_sequence as apply_checkers_sequence,
)
from app.games.chess.bot import choose_best_move as choose_chess_move
from app.games.chess.engine import apply_move as apply_chess_move
from app.games.ludo.bot import choose_token_move as choose_ludo_token
from app.games.ludo.engine import (
    fill_vacant_seats_with_bots as fill_ludo_bots,
    move_token as move_ludo_token,
    roll_dice as roll_ludo_dice,
    start_game as start_ludo_game,
)
from app.games.omi.bot import choose_card as choose_omi_card, choose_trump as choose_omi_trump
from app.games.omi.engine import (
    fill_vacant_seats_with_bots as fill_omi_bots,
    finalize_trick as finalize_omi_trick,
    play_card as play_omi_card,
    select_trump as select_omi_trump,
    start_round as start_omi_round,
)
from app.games.poker.bot import choose_bot_action as choose_poker_bot_action
from app.games.poker.engine import (
    apply_action as apply_poker_action,
    start_hand as start_poker_hand,
)
from app.games.three_oh_four.bot import (
    choose_bid as choose_304_bid,
    choose_card as choose_304_card,
    choose_hidden_trump as choose_304_hidden_trump,
    should_bot_reveal_trump as should_304_bot_reveal,
)
from app.games.three_oh_four.engine import (
    fill_vacant_seats_with_bots as fill_304_bots,
    finalize_trick as finalize_304_trick,
    place_bid as place_304_bid,
    play_card as play_304_card,
    reveal_trump as reveal_304_trump,
    select_hidden_trump as select_304_hidden_trump,
    start_round as start_304_round,
)
from app.games.tictactoe.bot import choose_best_move as choose_tictactoe_move
from app.games.tictactoe.engine import apply_move as apply_tictactoe_move
from app.games.uno.bot import (
    choose_uno_move,
    should_bot_call_uno,
    should_bot_catch_uno,
)
from app.games.uno.engine import (
    call_uno as call_uno_safe,
    catch_uno as catch_uno_penalty,
    draw_card as draw_uno_card,
    fill_vacant_seats_with_bots as fill_uno_bots,
    pass_turn as pass_uno_turn,
    play_card as play_uno_card,
    start_game as start_uno_game,
)
from app.routers.leaderboard import record_completed_room_match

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


async def _record_match_if_finished(room: dict[str, Any]) -> None:
    """Persist finished game outcomes to PostgreSQL once per completed match."""
    if room.get("status") == "finished" and not room.get("match_recorded"):
        if await record_completed_room_match(room):
            room["match_recorded"] = True


async def _resolve_304_trick_after_delay(
    room_code: str,
    expected_round: int,
    expected_trick: int,
    lock: asyncio.Lock,
) -> None:
    """Keep all 4 cards visible for 1.4s in 304 before sweeping to the winning player."""
    await asyncio.sleep(1.4)
    async with lock:
        latest = await get_room("304", room_code)
        if not latest:
            return
        lgs = latest["game_state"]
        if (
            not lgs.get("resolving_trick")
            or lgs.get("round_number") != expected_round
            or lgs.get("trick_number") != expected_trick
        ):
            return
        finalized = finalize_304_trick(lgs)
        latest["game_state"] = finalized
        if finalized["phase"] == "match_over":
            latest["status"] = "finished"
            await _record_match_if_finished(latest)
        await save_room(latest)
        await room_manager.broadcast_room_state(latest)


async def _run_304_bot_turns(room_code: str, lock: asyncio.Lock) -> None:
    """Execute sequential AI bot bids, Trump selection, optional reveal, and plays in 304."""
    for _ in range(40):
        resolve_info: tuple[int, int] | None = None
        async with lock:
            room = await get_room("304", room_code)
            if not room:
                return
            gs = room["game_state"]
            if gs.get("resolving_trick"):
                resolve_info = (gs.get("round_number", 0), gs.get("trick_number", 0))
            else:
                if gs.get("phase") not in ("bidding", "select_trump", "playing"):
                    return
                turn_seat = gs.get("turn_seat")
                turn_player = next(
                    (p for p in gs["players"] if p["seat"] == turn_seat), None
                )
                if not turn_player or not turn_player.get("is_bot"):
                    return
                expected_round = gs.get("round_number", 0)
                expected_move_count = gs.get("move_count", 0)
                expected_turn_seat = turn_seat
                difficulty: Difficulty = room.get("difficulty") or "medium"

        if resolve_info is not None:
            await _resolve_304_trick_after_delay(
                room_code, resolve_info[0], resolve_info[1], lock
            )
            continue

        await asyncio.sleep(0.95)

        trigger_resolve: tuple[int, int] | None = None
        async with lock:
            latest = await get_room("304", room_code)
            if not latest:
                return
            lgs = latest["game_state"]
            if (
                lgs.get("resolving_trick")
                or lgs.get("phase") not in ("bidding", "select_trump", "playing")
                or lgs.get("round_number", 0) != expected_round
                or lgs.get("move_count", 0) != expected_move_count
                or lgs.get("turn_seat") != expected_turn_seat
            ):
                return

            bot_player = next(
                (p for p in lgs["players"] if p["seat"] == expected_turn_seat), None
            )
            if not bot_player or not bot_player.get("is_bot"):
                return

            phase = lgs["phase"]
            if phase == "bidding":
                action, amount = choose_304_bid(lgs, bot_player, difficulty)
                next_state = place_304_bid(lgs, bot_player["id"], action, amount)
            elif phase == "select_trump":
                card = choose_304_hidden_trump(bot_player)
                next_state = select_304_hidden_trump(lgs, bot_player["id"], card)
            else:
                if should_304_bot_reveal(lgs, bot_player, difficulty):
                    lgs = reveal_304_trump(lgs, bot_player["id"])
                    bot_player = next(
                        p for p in lgs["players"] if p["seat"] == expected_turn_seat
                    )
                chosen_card = choose_304_card(lgs, bot_player, difficulty)
                next_state = play_304_card(lgs, bot_player["id"], chosen_card)
                if next_state.get("resolving_trick"):
                    trigger_resolve = (
                        next_state.get("round_number", 0),
                        next_state.get("trick_number", 0),
                    )

            latest["game_state"] = next_state
            if next_state["phase"] == "match_over":
                latest["status"] = "finished"
                await _record_match_if_finished(latest)
            await save_room(latest)
            await room_manager.broadcast_room_state(latest)

        if trigger_resolve is not None:
            await _resolve_304_trick_after_delay(
                room_code, trigger_resolve[0], trigger_resolve[1], lock
            )


async def _run_ludo_bot_turns(room_code: str, lock: asyncio.Lock) -> None:
    """Execute Ludo AI bot rolls and token moves with natural ~0.95s delays."""
    for _ in range(32):
        async with lock:
            room = await get_room("ludo", room_code)
            if not room:
                return
            gs = room["game_state"]
            if gs.get("phase") != "playing":
                return
            turn_seat = gs.get("turn_seat")
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == turn_seat), None
            )
            if not turn_player or not turn_player.get("is_bot"):
                return
            expected_move_count = gs.get("move_count", 0)
            expected_turn_seat = turn_seat
            difficulty: Difficulty = room.get("difficulty") or "medium"

        await asyncio.sleep(0.95)

        async with lock:
            latest = await get_room("ludo", room_code)
            if not latest:
                return
            lgs = latest["game_state"]
            if (
                lgs.get("phase") != "playing"
                or lgs.get("move_count", 0) != expected_move_count
                or lgs.get("turn_seat") != expected_turn_seat
            ):
                return

            bot_player = next(
                (p for p in lgs["players"] if p["seat"] == expected_turn_seat), None
            )
            if not bot_player or not bot_player.get("is_bot"):
                return

            if lgs.get("turn_stage") == "roll":
                next_state = roll_ludo_dice(lgs, bot_player["id"])
            else:
                token_idx = choose_ludo_token(
                    lgs, bot_player, int(lgs["dice_value"]), difficulty
                )
                next_state = move_ludo_token(lgs, bot_player["id"], token_idx)

            latest["game_state"] = next_state
            if next_state["phase"] == "finished":
                latest["status"] = "finished"
                await _record_match_if_finished(latest)
            await save_room(latest)
            await room_manager.broadcast_room_state(latest)


async def _run_uno_bot_turns(room_code: str, lock: asyncio.Lock) -> None:
    """Execute UNO bot catch checks and turns with natural ~0.95s delays."""
    for _ in range(40):
        async with lock:
            room = await get_room("uno", room_code)
            if not room:
                return
            gs = room["game_state"]
            if gs.get("phase") != "playing":
                return

            difficulty: Difficulty = room.get("difficulty") or "medium"
            vuln_seat = gs.get("uno_vulnerable_seat")
            catcher_bot = None
            if vuln_seat is not None:
                catcher_bot = next(
                    (
                        p
                        for p in gs["players"]
                        if p.get("is_bot") and p["seat"] != vuln_seat
                    ),
                    None,
                )

            turn_seat = gs.get("turn_seat")
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == turn_seat), None
            )
            bot_turn_needed = bool(turn_player and turn_player.get("is_bot"))

            if not catcher_bot and not bot_turn_needed:
                return

            expected_move_count = gs.get("move_count", 0)
            expected_turn_seat = turn_seat

        await asyncio.sleep(0.95)

        async with lock:
            latest = await get_room("uno", room_code)
            if not latest:
                return
            lgs = latest["game_state"]
            if lgs.get("phase") != "playing":
                return

            # Opportunistically penalize an unguarded 1-card opponent
            cur_vuln = lgs.get("uno_vulnerable_seat")
            if cur_vuln is not None:
                bot_catcher = next(
                    (
                        p
                        for p in lgs["players"]
                        if p.get("is_bot") and p["seat"] != cur_vuln
                    ),
                    None,
                )
                if bot_catcher and should_bot_catch_uno(difficulty):
                    try:
                        lgs = catch_uno_penalty(lgs, bot_catcher["id"])
                        latest["game_state"] = lgs
                        await save_room(latest)
                        await room_manager.broadcast_room_state(latest)
                        continue
                    except ValueError:
                        pass

            if (
                lgs.get("move_count", 0) != expected_move_count
                or lgs.get("turn_seat") != expected_turn_seat
            ):
                return

            bot_player = next(
                (p for p in lgs["players"] if p["seat"] == expected_turn_seat), None
            )
            if not bot_player or not bot_player.get("is_bot"):
                return

            action, data = choose_uno_move(lgs, bot_player, difficulty)
            if action == "play":
                if len(bot_player.get("hand", [])) == 2 and should_bot_call_uno(difficulty):
                    lgs = call_uno_safe(lgs, bot_player["id"])
                next_state = play_uno_card(
                    lgs,
                    bot_player["id"],
                    card=data["card"],
                    chosen_color=data.get("chosen_color"),
                )
            else:
                next_state = draw_uno_card(lgs, bot_player["id"])

            latest["game_state"] = next_state
            if next_state["phase"] == "finished":
                latest["status"] = "finished"
                await _record_match_if_finished(latest)
            await save_room(latest)
            await room_manager.broadcast_room_state(latest)


async def _run_poker_bot_turns(room_code: str, lock: asyncio.Lock) -> None:
    """Execute consecutive AI bot turns in Poker with realistic pauses."""
    for _ in range(30):
        async with lock:
            room = await get_room("poker", room_code)
            if not room:
                return
            gs = room["game_state"]
            if gs.get("phase") not in ("preflop", "flop", "turn", "river"):
                return
            turn_seat = gs.get("turn_seat")
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == turn_seat), None
            )
            if not turn_player or not turn_player.get("is_bot"):
                return
            expected_hand = gs.get("hand_number", 0)
            expected_turn_seat = turn_seat
            difficulty: Difficulty = room.get("difficulty") or "medium"

        await asyncio.sleep(0.95)

        async with lock:
            latest = await get_room("poker", room_code)
            if not latest:
                return
            lgs = latest["game_state"]
            if (
                lgs.get("phase") not in ("preflop", "flop", "turn", "river")
                or lgs.get("hand_number", 0) != expected_hand
                or lgs.get("turn_seat") != expected_turn_seat
            ):
                return

            bot_player = next(
                (p for p in lgs["players"] if p["seat"] == expected_turn_seat), None
            )
            if not bot_player or not bot_player.get("is_bot"):
                return

            bot_action, bot_amount = choose_poker_bot_action(
                lgs, bot_player, difficulty
            )
            next_state = apply_poker_action(
                lgs, bot_player["id"], bot_action, bot_amount
            )
            latest["game_state"] = next_state
            if next_state["phase"] == "match_over":
                latest["status"] = "finished"
                await _record_match_if_finished(latest)
            elif next_state["phase"] in ("preflop", "flop", "turn", "river"):
                latest["status"] = "playing"

            await save_room(latest)
            await room_manager.broadcast_room_state(latest)


async def _resolve_omi_trick_after_delay(
    room_code: str,
    expected_round: int,
    expected_trick: int,
    lock: asyncio.Lock,
) -> None:
    """Keep all 4 trick cards visible for 1.4s before sweeping and starting the next trick."""
    await asyncio.sleep(1.4)
    async with lock:
        latest = await get_room("omi", room_code)
        if not latest:
            return
        lgs = latest["game_state"]
        if (
            not lgs.get("resolving_trick")
            or lgs.get("round_number", 0) != expected_round
            or lgs.get("trick_number", 0) != expected_trick
        ):
            return

        finalized = finalize_omi_trick(lgs)
        latest["game_state"] = finalized
        if finalized["phase"] == "match_over":
            latest["status"] = "finished"
            await _record_match_if_finished(latest)
        elif finalized["phase"] in ("trump_selection", "playing"):
            latest["status"] = "playing"

        await save_room(latest)
        await room_manager.broadcast_room_state(latest)


async def _run_omi_bot_turns(room_code: str, lock: asyncio.Lock) -> None:
    """Execute consecutive AI bot turns in Omi (Trump selection and card plays)."""
    for _ in range(36):
        resolve_params: tuple[int, int] | None = None
        async with lock:
            room = await get_room("omi", room_code)
            if not room:
                return
            gs = room["game_state"]
            if gs.get("resolving_trick"):
                resolve_params = (
                    gs.get("round_number", 0),
                    gs.get("trick_number", 0),
                )
            else:
                phase = gs.get("phase")
                if phase not in ("trump_selection", "playing"):
                    return
                turn_seat = gs.get("turn_seat")
                turn_player = next(
                    (p for p in gs["players"] if p["seat"] == turn_seat), None
                )
                if not turn_player or not turn_player.get("is_bot"):
                    return
                expected_round = gs.get("round_number", 0)
                expected_trick = gs.get("trick_number", 0)
                expected_phase = phase
                expected_turn_seat = turn_seat

        if resolve_params is not None:
            await _resolve_omi_trick_after_delay(
                room_code, resolve_params[0], resolve_params[1], lock
            )
            continue

        await asyncio.sleep(0.95)

        async with lock:
            latest = await get_room("omi", room_code)
            if not latest:
                return
            lgs = latest["game_state"]
            if (
                lgs.get("resolving_trick")
                or lgs.get("phase") != expected_phase
                or lgs.get("round_number", 0) != expected_round
                or lgs.get("trick_number", 0) != expected_trick
                or lgs.get("turn_seat") != expected_turn_seat
            ):
                return

            bot_player = next(
                (p for p in lgs["players"] if p["seat"] == expected_turn_seat), None
            )
            if not bot_player or not bot_player.get("is_bot"):
                return

            if expected_phase == "trump_selection":
                suit_choice = choose_omi_trump(bot_player["hand"])
                next_state = select_omi_trump(lgs, bot_player["id"], suit_choice)
            else:
                card_choice = choose_omi_card(lgs, bot_player)
                next_state = play_omi_card(lgs, bot_player["id"], card_choice)

            latest["game_state"] = next_state
            if next_state["phase"] == "match_over":
                latest["status"] = "finished"
                await _record_match_if_finished(latest)
            elif next_state["phase"] in ("trump_selection", "playing"):
                latest["status"] = "playing"

            await save_room(latest)
            await room_manager.broadcast_room_state(latest)

            if next_state.get("resolving_trick"):
                resolve_params = (
                    next_state.get("round_number", 0),
                    next_state.get("trick_number", 0),
                )

        if resolve_params is not None:
            await _resolve_omi_trick_after_delay(
                room_code, resolve_params[0], resolve_params[1], lock
            )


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
        await room_manager.broadcast_room_state(updated_room)

    lock = _get_room_lock(game_type, code)

    # If a Poker/Omi match just opened and a bot is first to act, kick off bot loop
    if game_type == "poker" and updated_room:
        gs = updated_room["game_state"]
        if gs.get("phase") in ("preflop", "flop", "turn", "river"):
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == gs.get("turn_seat")), None
            )
            if turn_player and turn_player.get("is_bot"):
                asyncio.create_task(_run_poker_bot_turns(code, lock))
    elif game_type == "omi" and updated_room:
        gs = updated_room["game_state"]
        if gs.get("resolving_trick") or gs.get("phase") in ("trump_selection", "playing"):
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == gs.get("turn_seat")), None
            )
            if gs.get("resolving_trick") or (turn_player and turn_player.get("is_bot")):
                asyncio.create_task(_run_omi_bot_turns(code, lock))
    elif game_type == "uno" and updated_room:
        gs = updated_room["game_state"]
        if gs.get("phase") == "playing":
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == gs.get("turn_seat")), None
            )
            if turn_player and turn_player.get("is_bot"):
                asyncio.create_task(_run_uno_bot_turns(code, lock))
    elif game_type == "ludo" and updated_room:
        gs = updated_room["game_state"]
        if gs.get("phase") == "playing":
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == gs.get("turn_seat")), None
            )
            if turn_player and turn_player.get("is_bot"):
                asyncio.create_task(_run_ludo_bot_turns(code, lock))
    elif game_type == "304" and updated_room:
        gs = updated_room["game_state"]
        if gs.get("resolving_trick") or gs.get("phase") in ("bidding", "select_trump", "playing"):
            turn_player = next(
                (p for p in gs["players"] if p["seat"] == gs.get("turn_seat")), None
            )
            if gs.get("resolving_trick") or (turn_player and turn_player.get("is_bot")):
                asyncio.create_task(_run_304_bot_turns(code, lock))

    try:
        while True:
            payload: dict[str, Any] = await websocket.receive_json()
            msg_type = payload.get("type")

            if msg_type == "ping":
                await room_manager.send_personal(websocket, {"type": "pong"})
                continue

            if msg_type == "update_name":
                new_name = str(payload.get("name") or "").strip()[:24]
                if new_name:
                    updated = await update_player_name(
                        game_type, code, player_id, new_name
                    )
                    if updated:
                        await room_manager.broadcast_room_state(updated)
                continue

            if msg_type == "restart":
                run_poker_bots = False
                run_omi_bots = False
                run_uno_bots = False
                run_ludo_bots = False
                run_304_bots = False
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
                        await room_manager.broadcast_room_state(restarted)
                        if game_type == "poker":
                            run_poker_bots = True
                        elif game_type == "omi":
                            run_omi_bots = True
                        elif game_type == "uno":
                            run_uno_bots = True
                        elif game_type == "ludo":
                            run_ludo_bots = True
                        elif game_type == "304":
                            run_304_bots = True

                if run_poker_bots:
                    await _run_poker_bot_turns(code, lock)
                elif run_omi_bots:
                    await _run_omi_bot_turns(code, lock)
                elif run_uno_bots:
                    await _run_uno_bot_turns(code, lock)
                elif run_ludo_bots:
                    await _run_ludo_bot_turns(code, lock)
                elif run_304_bots:
                    await _run_304_bot_turns(code, lock)
                continue

            if game_type == "304" and msg_type in ("fill_bots", "bid", "select_trump", "reveal_trump", "play_card", "next_round"):
                run_304_bots = False
                resolve_304_params: tuple[int, int] | None = None
                async with lock:
                    current_room = await get_room("304", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if not player_id or find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this 304 table."},
                        )
                        continue

                    try:
                        sgs = current_room["game_state"]
                        if msg_type == "fill_bots":
                            diff = current_room.get("difficulty") or "medium"
                            next_sgs = fill_304_bots(sgs, difficulty=diff)
                            current_room["players"] = sync_table_players_map(next_sgs)
                        elif msg_type == "bid":
                            act = str(payload.get("action") or "pass")
                            amt = payload.get("amount")
                            next_sgs = place_304_bid(
                                sgs,
                                player_id=player_id,
                                action=act,
                                amount=int(amt) if amt is not None else None,
                            )
                        elif msg_type == "select_trump":
                            next_sgs = select_304_hidden_trump(
                                sgs, player_id=player_id, card=str(payload.get("card") or "")
                            )
                        elif msg_type == "reveal_trump":
                            next_sgs = reveal_304_trump(sgs, player_id=player_id)
                        elif msg_type == "play_card":
                            next_sgs = play_304_card(
                                sgs, player_id=player_id, card=str(payload.get("card") or "")
                            )
                        else:
                            if sgs["phase"] != "round_over":
                                raise ValueError("Next round can only start after the current round finishes.")
                            next_sgs = start_304_round(sgs)
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": str(exc)}
                        )
                        continue

                    current_room["game_state"] = next_sgs
                    if next_sgs["phase"] == "match_over":
                        current_room["status"] = "finished"
                        await _record_match_if_finished(current_room)
                    elif next_sgs["phase"] != "waiting":
                        current_room["status"] = "playing"

                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    if next_sgs.get("resolving_trick"):
                        resolve_304_params = (
                            next_sgs.get("round_number", 0),
                            next_sgs.get("trick_number", 0),
                        )
                    run_304_bots = next_sgs["phase"] in ("bidding", "select_trump", "playing")

                if resolve_304_params is not None:
                    await _resolve_304_trick_after_delay(
                        code, resolve_304_params[0], resolve_304_params[1], lock
                    )
                if run_304_bots:
                    await _run_304_bot_turns(code, lock)
                continue

            if game_type == "ludo" and msg_type in ("fill_bots", "start_game", "roll_dice", "move_token"):
                run_ludo_bots = False
                async with lock:
                    current_room = await get_room("ludo", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if not player_id or find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this Ludo board."},
                        )
                        continue

                    try:
                        lgs = current_room["game_state"]
                        if msg_type == "fill_bots":
                            diff = current_room.get("difficulty") or "medium"
                            next_lgs = fill_ludo_bots(lgs, difficulty=diff)
                            current_room["players"] = sync_table_players_map(next_lgs)
                        elif msg_type == "start_game":
                            next_lgs = start_ludo_game(lgs)
                        elif msg_type == "roll_dice":
                            next_lgs = roll_ludo_dice(lgs, player_id=player_id)
                        else:
                            token_idx = payload.get("token_index")
                            next_lgs = move_ludo_token(
                                lgs, player_id=player_id, token_index=token_idx
                            )
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": str(exc)}
                        )
                        continue

                    current_room["game_state"] = next_lgs
                    if next_lgs["phase"] == "finished":
                        current_room["status"] = "finished"
                        await _record_match_if_finished(current_room)
                    elif next_lgs["phase"] == "playing":
                        current_room["status"] = "playing"

                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    run_ludo_bots = next_lgs["phase"] == "playing"

                if run_ludo_bots:
                    await _run_ludo_bot_turns(code, lock)
                continue

            if game_type == "uno" and msg_type in ("fill_bots", "start_game", "play_card", "draw_card", "pass_turn", "call_uno", "catch_uno"):
                run_uno_bots = False
                async with lock:
                    current_room = await get_room("uno", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if not player_id or find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this UNO table."},
                        )
                        continue

                    try:
                        ugs = current_room["game_state"]
                        if msg_type == "fill_bots":
                            diff = current_room.get("difficulty") or "medium"
                            next_ugs = fill_uno_bots(ugs, difficulty=diff)
                            current_room["players"] = sync_table_players_map(next_ugs)
                        elif msg_type == "start_game":
                            next_ugs = start_uno_game(ugs)
                        elif msg_type == "play_card":
                            next_ugs = play_uno_card(
                                ugs,
                                player_id=player_id,
                                card=str(payload.get("card") or ""),
                                chosen_color=payload.get("chosen_color"),
                            )
                        elif msg_type == "draw_card":
                            next_ugs = draw_uno_card(ugs, player_id=player_id)
                        elif msg_type == "pass_turn":
                            next_ugs = pass_uno_turn(ugs, player_id=player_id)
                        elif msg_type == "call_uno":
                            next_ugs = call_uno_safe(ugs, player_id=player_id)
                        else:
                            next_ugs = catch_uno_penalty(ugs, catcher_id=player_id)
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": str(exc)}
                        )
                        continue

                    current_room["game_state"] = next_ugs
                    if next_ugs["phase"] == "finished":
                        current_room["status"] = "finished"
                        await _record_match_if_finished(current_room)
                    elif next_ugs["phase"] == "playing":
                        current_room["status"] = "playing"

                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    run_uno_bots = next_ugs["phase"] == "playing"

                if run_uno_bots:
                    await _run_uno_bot_turns(code, lock)
                continue

            if game_type == "omi" and msg_type == "fill_bots":
                run_omi_bots = False
                async with lock:
                    current_room = await get_room("omi", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this table."},
                        )
                        continue
                    diff = current_room.get("difficulty") or "medium"
                    next_ogs = fill_omi_bots(current_room["game_state"], difficulty=diff)
                    current_room["game_state"] = next_ogs
                    current_room["players"] = sync_table_players_map(next_ogs)
                    if next_ogs["phase"] != "waiting":
                        current_room["status"] = "playing"
                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    run_omi_bots = True

                if run_omi_bots:
                    await _run_omi_bot_turns(code, lock)
                continue

            if game_type == "omi" and msg_type == "select_trump":
                run_omi_bots = False
                async with lock:
                    current_room = await get_room("omi", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if not player_id or find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this table."},
                        )
                        continue
                    try:
                        suit_name = str(payload.get("suit") or "")
                        next_ogs = select_omi_trump(
                            current_room["game_state"], player_id, suit_name
                        )
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": str(exc)}
                        )
                        continue
                    current_room["game_state"] = next_ogs
                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    run_omi_bots = True

                if run_omi_bots:
                    await _run_omi_bot_turns(code, lock)
                continue

            if game_type == "omi" and msg_type == "next_round":
                run_omi_bots = False
                async with lock:
                    current_room = await get_room("omi", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this table."},
                        )
                        continue
                    ogs = current_room["game_state"]
                    if ogs.get("phase") != "round_over":
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "Current round has not ended yet."},
                        )
                        continue
                    next_ogs = start_omi_round(ogs)
                    current_room["game_state"] = next_ogs
                    current_room["status"] = "playing"
                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    run_omi_bots = True

                if run_omi_bots:
                    await _run_omi_bot_turns(code, lock)
                continue

            if game_type == "omi" and msg_type in ("play_card", "move"):
                run_omi_bots = False
                resolve_params: tuple[int, int] | None = None
                async with lock:
                    current_room = await get_room("omi", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if not player_id or find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this table."},
                        )
                        continue
                    try:
                        card_code = str(payload.get("card") or "")
                        next_ogs = play_omi_card(
                            current_room["game_state"], player_id, card_code
                        )
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": str(exc)}
                        )
                        continue
                    current_room["game_state"] = next_ogs
                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    if next_ogs.get("resolving_trick"):
                        resolve_params = (
                            next_ogs.get("round_number", 0),
                            next_ogs.get("trick_number", 0),
                        )
                    run_omi_bots = True

                if resolve_params is not None:
                    await _resolve_omi_trick_after_delay(
                        code, resolve_params[0], resolve_params[1], lock
                    )
                if run_omi_bots:
                    await _run_omi_bot_turns(code, lock)
                continue

            if game_type == "poker" and msg_type in ("start_hand", "deal_next"):
                run_poker_bots = False
                async with lock:
                    current_room = await get_room("poker", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this table."},
                        )
                        continue

                    pgs = current_room["game_state"]
                    if pgs["phase"] not in ("waiting", "showdown", "hand_over"):
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "Hand is already in progress."},
                        )
                        continue

                    eligible_count = sum(1 for p in pgs["players"] if p["chips"] > 0)
                    if eligible_count < 2:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "At least 2 funded players required to deal."},
                        )
                        continue

                    next_pgs = start_poker_hand(pgs)
                    current_room["game_state"] = next_pgs
                    current_room["status"] = "playing"
                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    run_poker_bots = True

                if run_poker_bots:
                    await _run_poker_bot_turns(code, lock)
                continue

            if game_type == "poker" and msg_type in ("action", "move"):
                run_poker_bots = False
                async with lock:
                    current_room = await get_room("poker", code)
                    if current_room is None:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": "Room not found."}
                        )
                        continue
                    if not player_id or find_player_color(current_room, player_id) is None:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": "You are not seated at this table."},
                        )
                        continue

                    try:
                        action_name = payload.get("action")
                        amount_val = payload.get("amount")
                        next_pgs = apply_poker_action(
                            current_room["game_state"],
                            player_id=player_id,
                            action=action_name,
                            amount=amount_val,
                        )
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket, {"type": "error", "message": str(exc)}
                        )
                        continue

                    current_room["game_state"] = next_pgs
                    if next_pgs["phase"] == "match_over":
                        current_room["status"] = "finished"
                        await _record_match_if_finished(current_room)
                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)
                    run_poker_bots = True

                if run_poker_bots:
                    await _run_poker_bot_turns(code, lock)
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

                    if game_type not in ("checkers", "chess", "tictactoe"):
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": f"{game_type} is not playable yet."},
                        )
                        continue

                    try:
                        if game_type == "checkers":
                            from_pos = payload.get("from")
                            to_pos = payload.get("to")
                            if not (isinstance(from_pos, list) and isinstance(to_pos, list)):
                                raise ValueError("Invalid move payload.")
                            next_state = apply_checkers_step_move(
                                game_state, from_pos, to_pos
                            )
                        elif game_type == "chess":
                            next_state = apply_chess_move(
                                game_state,
                                from_sq=payload.get("from"),
                                to_sq=payload.get("to"),
                                promotion=payload.get("promotion"),
                                uci=payload.get("uci"),
                            )
                        else:
                            cell_val = payload.get("cell")
                            next_state = apply_tictactoe_move(game_state, cell_val)
                    except ValueError as exc:
                        await room_manager.send_personal(
                            websocket,
                            {"type": "error", "message": str(exc)},
                        )
                        continue

                    current_room["game_state"] = next_state
                    if next_state.get("winner") is not None:
                        current_room["status"] = "finished"
                        await _record_match_if_finished(current_room)

                    await save_room(current_room)
                    await room_manager.broadcast_room_state(current_room)

                    bot_seat = GAME_SEATS.get(game_type, ("", "black"))[1]
                    if (
                        current_room["mode"] == "bot"
                        and current_room["status"] == "playing"
                        and next_state["turn"] == bot_seat
                    ):
                        bot_turn_needed = True
                        expected_move_count = next_state["move_count"]
                        difficulty = current_room.get("difficulty") or "medium"

                if bot_turn_needed:
                    await asyncio.sleep(0.95)
                    async with lock:
                        latest_room = await get_room(game_type, code)
                        bot_seat = GAME_SEATS.get(game_type, ("", "black"))[1]
                        if (
                            latest_room
                            and latest_room["status"] == "playing"
                            and latest_room["game_state"]["turn"] == bot_seat
                            and latest_room["game_state"]["move_count"] == expected_move_count
                        ):
                            if game_type == "checkers":
                                bot_seq = await asyncio.to_thread(
                                    choose_checkers_move,
                                    latest_room["game_state"]["board"],
                                    "black",
                                    difficulty,
                                )
                                bot_state = apply_checkers_sequence(
                                    latest_room["game_state"], bot_seq
                                )
                            elif game_type == "chess":
                                bot_uci = await asyncio.to_thread(
                                    choose_chess_move,
                                    latest_room["game_state"]["fen"],
                                    difficulty,
                                )
                                bot_state = apply_chess_move(
                                    latest_room["game_state"], uci=bot_uci
                                )
                            else:
                                bot_cell = await asyncio.to_thread(
                                    choose_tictactoe_move,
                                    latest_room["game_state"]["board"],
                                    bot_seat,
                                    difficulty,
                                )
                                bot_state = apply_tictactoe_move(
                                    latest_room["game_state"], bot_cell
                                )

                            latest_room["game_state"] = bot_state
                            if bot_state.get("winner") is not None:
                                latest_room["status"] = "finished"
                                await _record_match_if_finished(latest_room)
                            await save_room(latest_room)
                            await room_manager.broadcast_room_state(latest_room)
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
                await room_manager.broadcast_room_state(latest)
    except Exception as exc:
        logger.exception("Unexpected WebSocket error in room %s/%s: %s", game_type, code, exc)
        removed_pid, still_connected = room_manager.disconnect(websocket, game_type, code)
        if removed_pid and not still_connected:
            await set_player_connected(game_type, code, removed_pid, False)
