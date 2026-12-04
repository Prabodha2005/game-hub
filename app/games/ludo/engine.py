"""Complete 2-4 player Ludo rules engine with safe zones, bonus rolls, and exact finish."""

from __future__ import annotations

from copy import deepcopy
import random
from typing import Any
from uuid import uuid4

ALL_COLORS: tuple[str, ...] = ("red", "green", "yellow", "blue")
BOT_NAMES: tuple[str, ...] = ("bot_crimson", "bot_sage", "bot_amber", "bot_cobalt")

# 52 outer track (row, col) coordinates in clockwise order starting at Red's Start (6, 1)
MAIN_TRACK: tuple[tuple[int, int], ...] = (
    # Red -> up col 6 (0..10)
    (6, 1), (6, 2), (6, 3), (6, 4), (6, 5),
    (5, 6), (4, 6), (3, 6), (2, 6), (1, 6), (0, 6),
    # Top turn (11..12)
    (0, 7), (0, 8),
    # Green -> right row 6 (13..23)
    (1, 8), (2, 8), (3, 8), (4, 8), (5, 8),
    (6, 9), (6, 10), (6, 11), (6, 12), (6, 13), (6, 14),
    # Right turn (24..25)
    (7, 14), (8, 14),
    # Yellow -> down col 8 (26..36)
    (8, 13), (8, 12), (8, 11), (8, 10), (8, 9),
    (9, 8), (10, 8), (11, 8), (12, 8), (13, 8), (14, 8),
    # Bottom turn (37..38)
    (14, 7), (14, 6),
    # Blue -> left row 8 (39..49)
    (13, 6), (12, 6), (11, 6), (10, 6), (9, 6),
    (8, 5), (8, 4), (8, 3), (8, 2), (8, 1), (8, 0),
    # Left turn (50..51)
    (7, 0), (6, 0),
)

START_OFFSETS: dict[str, int] = {
    "red": 0,
    "green": 13,
    "yellow": 26,
    "blue": 39,
}

# 8 star safe squares: 4 start tiles + 4 mid-quadrant star tiles
SAFE_TRACK_INDICES: frozenset[int] = frozenset({0, 8, 13, 21, 26, 34, 39, 47})


def get_global_track_index(color: str, progress: int) -> int | None:
    """Map token progress (0..50) to global outer track index (0..51), or None."""
    if 0 <= progress <= 50:
        return (START_OFFSETS[color] + progress) % 52
    return None


def _color_sequence_for_count(player_count: int) -> list[str]:
    if player_count == 2:
        # Place 2 players diagonally opposite (Red vs Yellow) for symmetrical balance
        return ["red", "yellow"]
    if player_count == 3:
        return ["red", "green", "yellow"]
    return ["red", "green", "yellow", "blue"]


def create_initial_state(
    creator_id: str,
    creator_name: str,
    mode: str = "bot",
    bot_count: int = 3,
    difficulty: str = "medium",
) -> dict[str, Any]:
    """Create a 2-4 seat Ludo room in waiting (multiplayer) or playing (bot) phase."""
    clean_name = creator_name.strip()[:24] or "Guest_01"

    players: list[dict[str, Any]] = [
        {
            "seat": 0,
            "id": creator_id,
            "name": clean_name,
            "color": "red",
            "is_bot": False,
            "connected": True,
            "tokens": [-1, -1, -1, -1],
        }
    ]

    state: dict[str, Any] = {
        "phase": "waiting",
        "difficulty": difficulty,
        "players": players,
        "turn_seat": 0,
        "turn_stage": "roll",  # "roll" | "move"
        "dice_value": None,
        "last_roll": None,     # {"seat": int, "name": str, "value": int, "note": str}
        "consecutive_sixes": 0,
        "legal_tokens": [],
        "winner_seat": None,
        "winner_name": None,
        "winner_color": None,
        "last_event": "Waiting for players to join the Ludo board.",
        "action_log": [],
        "move_count": 0,
    }

    if mode == "bot":
        total_bots = max(1, min(3, int(bot_count or 3)))
        colors = _color_sequence_for_count(1 + total_bots)
        players[0]["color"] = colors[0]
        diff_label = difficulty.capitalize()
        for idx in range(total_bots):
            color = colors[idx + 1]
            players.append(
                {
                    "seat": idx + 1,
                    "id": f"ludo_bot_{idx + 1}_{uuid4().hex[:6]}",
                    "name": f"{color.capitalize()} Bot ({diff_label})",
                    "color": color,
                    "is_bot": True,
                    "connected": True,
                    "tokens": [-1, -1, -1, -1],
                }
            )
        return start_game(state)

    return state


def add_player_to_table(state: dict[str, Any], player_id: str, player_name: str) -> dict[str, Any]:
    """Add a human player to a waiting 2-4 seat Ludo board or reconnect existing seat."""
    next_state = deepcopy(state)
    clean_name = player_name.strip()[:24] or "Player"

    for p in next_state["players"]:
        if p["id"] == player_id:
            p["name"] = clean_name
            p["connected"] = True
            return next_state

    if next_state["phase"] != "waiting":
        raise ValueError("Match has already started.")
    if len(next_state["players"]) >= 4:
        raise ValueError("Ludo table is already full (4/4 players).")

    seat_idx = len(next_state["players"])
    next_state["players"].append(
        {
            "seat": seat_idx,
            "id": player_id,
            "name": clean_name,
            "color": ALL_COLORS[seat_idx],
            "is_bot": False,
            "connected": False,
            "tokens": [-1, -1, -1, -1],
        }
    )
    next_state["last_event"] = f"{clean_name} joined ({ALL_COLORS[seat_idx].capitalize()})."
    next_state["action_log"].append(next_state["last_event"])
    if len(next_state["players"]) == 4:
        return start_game(next_state)
    return next_state


def fill_vacant_seats_with_bots(state: dict[str, Any], difficulty: str = "medium") -> dict[str, Any]:
    """Fill remaining seats up to 4 with AI bots and start the Ludo game."""
    if state["phase"] != "waiting":
        return deepcopy(state)

    next_state = deepcopy(state)
    next_state["difficulty"] = difficulty
    diff_label = difficulty.capitalize()

    while len(next_state["players"]) < 4:
        seat_idx = len(next_state["players"])
        color = ALL_COLORS[seat_idx]
        next_state["players"].append(
            {
                "seat": seat_idx,
                "id": f"ludo_bot_{seat_idx}_{uuid4().hex[:6]}",
                "name": f"{color.capitalize()} Bot ({diff_label})",
                "color": color,
                "is_bot": True,
                "connected": True,
                "tokens": [-1, -1, -1, -1],
            }
        )
    return start_game(next_state)


def start_game(state: dict[str, Any]) -> dict[str, Any]:
    """Initialize tokens and begin Ludo turn rotation."""
    if len(state["players"]) < 2:
        raise ValueError("At least 2 players are needed to start Ludo.")

    next_state = deepcopy(state)
    colors = _color_sequence_for_count(len(next_state["players"]))
    for idx, p in enumerate(next_state["players"]):
        p["seat"] = idx
        p["color"] = colors[idx]
        p["tokens"] = [-1, -1, -1, -1]

    next_state["phase"] = "playing"
    next_state["turn_seat"] = 0
    next_state["turn_stage"] = "roll"
    next_state["dice_value"] = None
    next_state["last_roll"] = None
    next_state["consecutive_sixes"] = 0
    next_state["legal_tokens"] = []
    next_state["winner_seat"] = None
    next_state["winner_name"] = None
    next_state["winner_color"] = None
    next_state["move_count"] = 0

    first = next_state["players"][0]
    msg = f"Ludo started ({len(next_state['players'])} players). {first['name']} rolls first."
    next_state["last_event"] = msg
    next_state["action_log"] = [msg]
    return next_state


def reset_match(state: dict[str, Any]) -> dict[str, Any]:
    """Reset board tokens while keeping seated players/bots."""
    if len(state["players"]) < 2:
        next_state = deepcopy(state)
        next_state["phase"] = "waiting"
        for p in next_state["players"]:
            p["tokens"] = [-1, -1, -1, -1]
        next_state["winner_seat"] = None
        next_state["winner_name"] = None
        next_state["winner_color"] = None
        return next_state
    return start_game(state)


def compute_legal_tokens(tokens: list[int], dice_value: int) -> list[int]:
    """Return indices (0..3) of tokens that can legally move with dice_value."""
    legal: list[int] = []
    for idx, prog in enumerate(tokens):
        if prog == -1:
            if dice_value == 6:
                legal.append(idx)
        elif 0 <= prog < 56 and prog + dice_value <= 56:
            legal.append(idx)
    return legal


def _advance_turn(state: dict[str, Any]) -> None:
    count = len(state["players"])
    state["turn_seat"] = (state["turn_seat"] + 1) % count
    state["turn_stage"] = "roll"
    state["dice_value"] = None
    state["consecutive_sixes"] = 0
    state["legal_tokens"] = []


def roll_dice(state: dict[str, Any], player_id: str, forced_roll: int | None = None) -> dict[str, Any]:
    """Roll a 1-6 die for the active player, handling 3-sixes forfeit & auto-pass."""
    if state.get("phase") != "playing":
        raise ValueError("Match is not active.")

    next_state = deepcopy(state)
    players = next_state["players"]
    turn_seat = next_state["turn_seat"]
    player = next((p for p in players if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        raise ValueError("It is not your turn.")
    if next_state.get("turn_stage") != "roll":
        raise ValueError("Move one of your highlighted tokens before rolling again.")

    dice = forced_roll if forced_roll in (1, 2, 3, 4, 5, 6) else random.randint(1, 6)
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    if dice == 6:
        next_state["consecutive_sixes"] = int(next_state.get("consecutive_sixes", 0)) + 1
    else:
        next_state["consecutive_sixes"] = 0

    # Standard Ludo rule: three consecutive 6s forfeit the turn
    if next_state["consecutive_sixes"] >= 3:
        msg = f"{player['name']} rolled a third consecutive 6 — turn forfeited!"
        next_state["last_roll"] = {
            "seat": turn_seat,
            "name": player["name"],
            "value": dice,
            "note": "Three 6s forfeit",
        }
        next_state["last_event"] = msg
        next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
        _advance_turn(next_state)
        return next_state

    legal = compute_legal_tokens(player["tokens"], dice)
    if not legal:
        msg = f"{player['name']} rolled {dice} — no legal moves."
        next_state["last_roll"] = {
            "seat": turn_seat,
            "name": player["name"],
            "value": dice,
            "note": "No legal move",
        }
        next_state["last_event"] = msg
        next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
        _advance_turn(next_state)
        return next_state

    next_state["dice_value"] = dice
    next_state["turn_stage"] = "move"
    next_state["legal_tokens"] = legal
    next_state["last_roll"] = {
        "seat": turn_seat,
        "name": player["name"],
        "value": dice,
        "note": f"Rolled {dice}",
    }
    msg = f"{player['name']} rolled {dice}."
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
    return next_state


def move_token(state: dict[str, Any], player_id: str, token_index: int) -> dict[str, Any]:
    """Move a legal token according to the rolled dice value and resolve captures/bonus rolls."""
    if state.get("phase") != "playing":
        raise ValueError("Match is not active.")

    next_state = deepcopy(state)
    players = next_state["players"]
    turn_seat = next_state["turn_seat"]
    player = next((p for p in players if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        raise ValueError("It is not your turn.")
    if next_state.get("turn_stage") != "move" or next_state.get("dice_value") is None:
        raise ValueError("Roll the dice first.")

    if isinstance(token_index, bool) or not isinstance(token_index, int) or not (0 <= token_index <= 3):
        raise ValueError("Invalid token index (must be 0..3).")

    dice = int(next_state["dice_value"])
    legal = compute_legal_tokens(player["tokens"], dice)
    if token_index not in legal:
        raise ValueError("That token cannot legally move with the current dice roll.")

    cur_prog = player["tokens"][token_index]
    new_prog = 0 if cur_prog == -1 else cur_prog + dice
    player["tokens"][token_index] = new_prog
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    captured_names: list[str] = []
    global_idx = get_global_track_index(player["color"], new_prog)
    if global_idx is not None and global_idx not in SAFE_TRACK_INDICES:
        for opp in players:
            if opp["seat"] == player["seat"]:
                continue
            for opp_idx, opp_prog in enumerate(opp["tokens"]):
                opp_global = get_global_track_index(opp["color"], opp_prog)
                if opp_global == global_idx:
                    opp["tokens"][opp_idx] = -1
                    captured_names.append(opp["name"])

    # Check if all 4 tokens reached center finish (56)
    if all(p == 56 for p in player["tokens"]):
        next_state["phase"] = "finished"
        next_state["winner_seat"] = player["seat"]
        next_state["winner_name"] = player["name"]
        next_state["winner_color"] = player["color"]
        next_state["turn_stage"] = "finished"
        next_state["legal_tokens"] = []
        msg = f"{player['name']} brought all 4 tokens home and won Ludo!"
        next_state["last_event"] = msg
        next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
        return next_state

    # Describe move
    if cur_prog == -1:
        move_note = f"{player['name']} deployed a token onto the Start square"
    elif new_prog == 56:
        move_note = f"{player['name']} landed a token in the Finish triangle!"
    elif global_idx is not None and global_idx in SAFE_TRACK_INDICES:
        move_note = f"{player['name']} moved token #{token_index + 1} onto a Star Safe Zone"
    else:
        move_note = f"{player['name']} moved token #{token_index + 1} (+{dice})"

    if captured_names:
        move_note += f" and captured {', '.join(captured_names)}!"

    # Bonus roll on rolling 6 OR capturing an opponent
    bonus_roll = (dice == 6) or bool(captured_names)
    if bonus_roll:
        next_state["turn_stage"] = "roll"
        next_state["dice_value"] = None
        next_state["legal_tokens"] = []
        reason = "rolled 6" if dice == 6 else "capture bonus"
        move_note += f" (Bonus roll: {reason})"
    else:
        _advance_turn(next_state)

    next_state["last_event"] = move_note
    next_state["action_log"] = (next_state["action_log"] + [move_note])[-25:]
    return next_state
