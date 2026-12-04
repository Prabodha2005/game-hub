"""Full 108-card UNO rules engine for 2-4 players."""

from __future__ import annotations

from copy import deepcopy
import random
from typing import Any
from uuid import uuid4

COLORS: tuple[str, ...] = ("red", "yellow", "green", "blue")
NUMBER_VALUES: tuple[str, ...] = ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9")
ACTION_VALUES: tuple[str, ...] = ("skip", "reverse", "draw2")

BOT_NAMES: tuple[str, ...] = ("bot_aria", "bot_kael", "bot_mira")


def build_deck() -> list[str]:
    """Build and shuffle the standard 108-card UNO deck."""
    deck: list[str] = []
    for color in COLORS:
        deck.append(f"{color}:0")
        for val in NUMBER_VALUES[1:]:
            deck.append(f"{color}:{val}")
            deck.append(f"{color}:{val}")
        for act in ACTION_VALUES:
            deck.append(f"{color}:{act}")
            deck.append(f"{color}:{act}")
    for _ in range(4):
        deck.append("wild:wild")
        deck.append("wild:draw4")
    random.shuffle(deck)
    return deck


def parse_card(card: str) -> tuple[str, str]:
    """Return (color, value) tuple for a card code such as 'red:7' or 'wild:draw4'."""
    parts = card.split(":", 1)
    if len(parts) != 2:
        raise ValueError(f"Invalid UNO card code: {card}")
    return parts[0], parts[1]


def _draw_from_deck(state: dict[str, Any], count: int) -> list[str]:
    """Draw up to `count` cards, reshuffling the discard pile if the draw deck depletes."""
    drawn: list[str] = []
    deck = state["deck"]
    discard = state["discard_pile"]

    for _ in range(count):
        if not deck:
            if len(discard) <= 1:
                break
            top_card = discard[-1]
            recycled = list(discard[:-1])
            random.shuffle(recycled)
            deck.extend(recycled)
            discard[:] = [top_card]
        if deck:
            drawn.append(deck.pop())
    return drawn


def _advance_seat(players: list[dict[str, Any]], current_seat: int, direction: int, steps: int = 1) -> int:
    count = len(players)
    if count == 0:
        return 0
    return (current_seat + direction * steps) % count


def _card_sort_key(card: str) -> tuple[int, str]:
    color, value = parse_card(card)
    color_order = {"red": 0, "yellow": 1, "green": 2, "blue": 3, "wild": 4}
    return (color_order.get(color, 5), value)


def _format_card_label(card: str) -> str:
    color, val = parse_card(card)
    labels = {
        "skip": "Skip",
        "reverse": "Reverse",
        "draw2": "+2",
        "wild": "Wild",
        "draw4": "Wild +4",
    }
    val_label = labels.get(val, val)
    if color == "wild":
        return val_label
    return f"{color.capitalize()} {val_label}"


def create_initial_state(
    creator_id: str,
    creator_name: str,
    mode: str = "bot",
    bot_count: int = 3,
    difficulty: str = "medium",
) -> dict[str, Any]:
    """Create a 2-4 seat UNO table in waiting (multiplayer) or playing (bot) phase."""
    clean_name = creator_name.strip()[:24] or "Guest_01"
    players: list[dict[str, Any]] = [
        {
            "seat": 0,
            "id": creator_id,
            "name": clean_name,
            "is_bot": False,
            "connected": True,
            "hand": [],
            "said_uno": False,
        }
    ]

    state: dict[str, Any] = {
        "phase": "waiting",
        "difficulty": difficulty,
        "players": players,
        "deck": [],
        "discard_pile": [],
        "active_color": None,
        "direction": 1,
        "turn_seat": 0,
        "has_drawn_this_turn": False,
        "uno_vulnerable_seat": None,
        "winner_seat": None,
        "winner_name": None,
        "last_event": "Waiting for players to join the UNO table.",
        "action_log": [],
        "move_count": 0,
    }

    if mode == "bot":
        total_bots = max(1, min(3, int(bot_count or 3)))
        diff_label = difficulty.capitalize()
        for idx in range(total_bots):
            players.append(
                {
                    "seat": idx + 1,
                    "id": f"uno_bot_{idx + 1}_{uuid4().hex[:6]}",
                    "name": f"{BOT_NAMES[idx]} ({diff_label})",
                    "is_bot": True,
                    "connected": True,
                    "hand": [],
                    "said_uno": False,
                }
            )
        return start_game(state)

    return state


def add_player_to_table(state: dict[str, Any], player_id: str, player_name: str) -> dict[str, Any]:
    """Add a human player to a waiting 2-4 seat UNO room or reconnect existing seat."""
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
        raise ValueError("UNO table is already full (4/4 seats).")

    seat_idx = len(next_state["players"])
    next_state["players"].append(
        {
            "seat": seat_idx,
            "id": player_id,
            "name": clean_name,
            "is_bot": False,
            "connected": False,
            "hand": [],
            "said_uno": False,
        }
    )
    next_state["last_event"] = f"{clean_name} joined seat {seat_idx + 1}."
    next_state["action_log"].append(next_state["last_event"])
    if len(next_state["players"]) == 4:
        return start_game(next_state)
    return next_state


def fill_vacant_seats_with_bots(state: dict[str, Any], difficulty: str = "medium") -> dict[str, Any]:
    """Pad open seats up to 4 with AI bots and start the UNO game."""
    if state["phase"] != "waiting":
        return deepcopy(state)
    next_state = deepcopy(state)
    next_state["difficulty"] = difficulty
    diff_label = difficulty.capitalize()

    idx = 0
    while len(next_state["players"]) < 4:
        seat_num = len(next_state["players"])
        bot_name = BOT_NAMES[idx % len(BOT_NAMES)]
        idx += 1
        next_state["players"].append(
            {
                "seat": seat_num,
                "id": f"uno_bot_{seat_num}_{uuid4().hex[:6]}",
                "name": f"{bot_name} ({diff_label})",
                "is_bot": True,
                "connected": True,
                "hand": [],
                "said_uno": False,
            }
        )
    return start_game(next_state)


def start_game(state: dict[str, Any]) -> dict[str, Any]:
    """Deal 7 cards each, place starter discard, and begin play."""
    if len(state["players"]) < 2:
        raise ValueError("At least 2 players are needed to start UNO.")

    next_state = deepcopy(state)
    deck = build_deck()
    next_state["deck"] = deck
    next_state["discard_pile"] = []
    next_state["direction"] = 1
    next_state["turn_seat"] = 0
    next_state["has_drawn_this_turn"] = False
    next_state["uno_vulnerable_seat"] = None
    next_state["winner_seat"] = None
    next_state["winner_name"] = None
    next_state["phase"] = "playing"
    next_state["move_count"] = 0

    for idx, p in enumerate(next_state["players"]):
        p["seat"] = idx
        p["said_uno"] = False
        p["hand"] = sorted(_draw_from_deck(next_state, 7), key=_card_sort_key)

    # Pick a clean colored number card to start the discard pile
    starter_idx = next(
        (
            i
            for i in range(len(next_state["deck"]) - 1, -1, -1)
            if parse_card(next_state["deck"][i])[0] != "wild"
            and parse_card(next_state["deck"][i])[1] in NUMBER_VALUES
        ),
        len(next_state["deck"]) - 1,
    )
    starter = next_state["deck"].pop(starter_idx)
    next_state["discard_pile"].append(starter)
    starter_color, _ = parse_card(starter)
    next_state["active_color"] = starter_color if starter_color in COLORS else "red"

    msg = f"Dealt 7 cards to {len(next_state['players'])} players. Starter: {_format_card_label(starter)}."
    next_state["last_event"] = msg
    next_state["action_log"] = [msg]
    return next_state


def reset_match(state: dict[str, Any]) -> dict[str, Any]:
    """Reset the UNO match keeping the same seated players/bots."""
    if len(state["players"]) < 2:
        next_state = deepcopy(state)
        next_state["phase"] = "waiting"
        next_state["deck"] = []
        next_state["discard_pile"] = []
        next_state["winner_seat"] = None
        next_state["winner_name"] = None
        return next_state
    return start_game(state)


def is_card_playable(state: dict[str, Any], card: str) -> bool:
    """Return True if `card` is legal on the current discard and active color."""
    if not state.get("discard_pile"):
        return True
    color, value = parse_card(card)
    if color == "wild":
        return True
    top_color, top_value = parse_card(state["discard_pile"][-1])
    active_color = state.get("active_color") or top_color
    return color == active_color or value == top_value


def get_legal_cards(state: dict[str, Any], player_id: str) -> list[str]:
    """Return all cards in player_id's hand that can legally be played right now."""
    if state.get("phase") != "playing":
        return []
    turn_seat = state.get("turn_seat")
    player = next((p for p in state["players"] if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        return []
    return [c for c in player["hand"] if is_card_playable(state, c)]


def play_card(
    state: dict[str, Any],
    player_id: str,
    card: str,
    chosen_color: str | None = None,
) -> dict[str, Any]:
    """Play a card from player's hand, apply action/wild effects, and advance turn."""
    if state.get("phase") != "playing":
        raise ValueError("Game is not currently active.")

    next_state = deepcopy(state)
    players = next_state["players"]
    turn_seat = next_state["turn_seat"]
    player = next((p for p in players if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        raise ValueError("It is not your turn.")

    if card not in player["hand"]:
        raise ValueError("Card is not in your hand.")
    if not is_card_playable(next_state, card):
        raise ValueError("That card does not match the active color, value, or Wild rules.")

    color, value = parse_card(card)
    if color == "wild":
        if chosen_color not in COLORS:
            raise ValueError("Choose a valid Wild color: red, yellow, green, or blue.")
        next_color = chosen_color
    else:
        next_color = color

    # Remove played card and place on discard pile
    player["hand"].remove(card)
    next_state["discard_pile"].append(card)
    next_state["active_color"] = next_color
    next_state["has_drawn_this_turn"] = False
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    # Clear prior UNO vulnerability once play advances
    if next_state.get("uno_vulnerable_seat") == player["seat"] and len(player["hand"]) != 1:
        next_state["uno_vulnerable_seat"] = None

    # Check if player emptied their hand -> WIN!
    if len(player["hand"]) == 0:
        next_state["phase"] = "finished"
        next_state["winner_seat"] = player["seat"]
        next_state["winner_name"] = player["name"]
        next_state["uno_vulnerable_seat"] = None
        msg = f"{player['name']} played {_format_card_label(card)} and won the UNO match!"
        next_state["last_event"] = msg
        next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
        return next_state

    # Check UNO vulnerability if player dropped to 1 card without pre-calling UNO
    if len(player["hand"]) == 1:
        if not player.get("said_uno"):
            next_state["uno_vulnerable_seat"] = player["seat"]
    else:
        player["said_uno"] = False
        if next_state.get("uno_vulnerable_seat") == player["seat"]:
            next_state["uno_vulnerable_seat"] = None

    # Resolve special card mechanics
    direction = next_state["direction"]
    log_note = f"{player['name']} played {_format_card_label(card)}"
    if color == "wild":
        log_note += f" -> {next_color.capitalize()}"

    if value == "skip":
        skipped_seat = _advance_seat(players, turn_seat, direction, 1)
        skipped_name = players[skipped_seat]["name"]
        next_state["turn_seat"] = _advance_seat(players, turn_seat, direction, 2)
        log_note += f" (skipped {skipped_name})"
    elif value == "reverse":
        direction *= -1
        next_state["direction"] = direction
        if len(players) == 2:
            # Standard 2-player rule: Reverse acts as Skip
            next_state["turn_seat"] = turn_seat
            log_note += " (acts as Skip in 2P)"
        else:
            next_state["turn_seat"] = _advance_seat(players, turn_seat, direction, 1)
            dir_word = "clockwise" if direction == 1 else "counter-clockwise"
            log_note += f" (direction: {dir_word})"
    elif value == "draw2":
        victim_seat = _advance_seat(players, turn_seat, direction, 1)
        victim = players[victim_seat]
        drawn = _draw_from_deck(next_state, 2)
        victim["hand"] = sorted(victim["hand"] + drawn, key=_card_sort_key)
        victim["said_uno"] = False
        if next_state.get("uno_vulnerable_seat") == victim_seat:
            next_state["uno_vulnerable_seat"] = None
        next_state["turn_seat"] = _advance_seat(players, turn_seat, direction, 2)
        log_note += f" ({victim['name']} drew +2 & skipped)"
    elif value == "draw4":
        victim_seat = _advance_seat(players, turn_seat, direction, 1)
        victim = players[victim_seat]
        drawn = _draw_from_deck(next_state, 4)
        victim["hand"] = sorted(victim["hand"] + drawn, key=_card_sort_key)
        victim["said_uno"] = False
        if next_state.get("uno_vulnerable_seat") == victim_seat:
            next_state["uno_vulnerable_seat"] = None
        next_state["turn_seat"] = _advance_seat(players, turn_seat, direction, 2)
        log_note += f" ({victim['name']} drew +4 & skipped)"
    else:
        next_state["turn_seat"] = _advance_seat(players, turn_seat, direction, 1)

    next_state["last_event"] = log_note
    next_state["action_log"] = (next_state["action_log"] + [log_note])[-25:]
    return next_state


def draw_card(state: dict[str, Any], player_id: str) -> dict[str, Any]:
    """Draw 1 card for the current turn player; stay if playable or auto-pass if unplayable."""
    if state.get("phase") != "playing":
        raise ValueError("Game is not currently active.")

    next_state = deepcopy(state)
    players = next_state["players"]
    turn_seat = next_state["turn_seat"]
    player = next((p for p in players if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        raise ValueError("It is not your turn.")
    if next_state.get("has_drawn_this_turn"):
        raise ValueError("You already drew a card this turn. Play it or pass.")

    drawn = _draw_from_deck(next_state, 1)
    if not drawn:
        next_state["turn_seat"] = _advance_seat(players, turn_seat, next_state["direction"], 1)
        next_state["last_event"] = f"{player['name']} passed (deck empty)."
        next_state["action_log"] = (next_state["action_log"] + [next_state["last_event"]])[-25:]
        return next_state

    drawn_card = drawn[0]
    player["hand"] = sorted(player["hand"] + [drawn_card], key=_card_sort_key)
    player["said_uno"] = False
    if next_state.get("uno_vulnerable_seat") == player["seat"]:
        next_state["uno_vulnerable_seat"] = None

    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    if is_card_playable(next_state, drawn_card):
        next_state["has_drawn_this_turn"] = True
        msg = f"{player['name']} drew a playable card."
    else:
        next_state["has_drawn_this_turn"] = False
        next_state["turn_seat"] = _advance_seat(players, turn_seat, next_state["direction"], 1)
        msg = f"{player['name']} drew 1 card and passed."

    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
    return next_state


def pass_turn(state: dict[str, Any], player_id: str) -> dict[str, Any]:
    """Allow a player who drew a playable card to keep it and pass the turn."""
    if state.get("phase") != "playing":
        raise ValueError("Game is not currently active.")

    next_state = deepcopy(state)
    players = next_state["players"]
    turn_seat = next_state["turn_seat"]
    player = next((p for p in players if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        raise ValueError("It is not your turn.")
    if not next_state.get("has_drawn_this_turn"):
        raise ValueError("Draw a card before passing your turn.")

    next_state["has_drawn_this_turn"] = False
    next_state["turn_seat"] = _advance_seat(players, turn_seat, next_state["direction"], 1)
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1
    msg = f"{player['name']} kept the drawn card and passed."
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
    return next_state


def call_uno(state: dict[str, Any], player_id: str) -> dict[str, Any]:
    """Call UNO when holding 1-2 cards to protect from +2 penalty."""
    if state.get("phase") != "playing":
        raise ValueError("Game is not currently active.")

    next_state = deepcopy(state)
    player = next((p for p in next_state["players"] if p["id"] == player_id), None)
    if not player:
        raise ValueError("Player is not seated at this table.")

    hand_len = len(player["hand"])
    if hand_len > 2:
        raise ValueError("You can only call UNO when holding 1 or 2 cards.")

    player["said_uno"] = True
    if next_state.get("uno_vulnerable_seat") == player["seat"]:
        next_state["uno_vulnerable_seat"] = None

    msg = f"{player['name']} called UNO!"
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
    return next_state


def catch_uno(state: dict[str, Any], catcher_id: str) -> dict[str, Any]:
    """Penalize a player at 1 card who failed to call UNO with +2 cards."""
    if state.get("phase") != "playing":
        raise ValueError("Game is not currently active.")

    next_state = deepcopy(state)
    vuln_seat = next_state.get("uno_vulnerable_seat")
    if vuln_seat is None:
        raise ValueError("Nobody is currently unguarded on UNO.")

    catcher = next((p for p in next_state["players"] if p["id"] == catcher_id), None)
    if not catcher:
        raise ValueError("Player is not seated at this table.")
    if catcher["seat"] == vuln_seat:
        raise ValueError("You cannot penalize yourself — press UNO! to protect your hand.")

    victim = next((p for p in next_state["players"] if p["seat"] == vuln_seat), None)
    if not victim or len(victim["hand"]) != 1:
        next_state["uno_vulnerable_seat"] = None
        return next_state

    penalty = _draw_from_deck(next_state, 2)
    victim["hand"] = sorted(victim["hand"] + penalty, key=_card_sort_key)
    victim["said_uno"] = False
    next_state["uno_vulnerable_seat"] = None

    msg = f"{catcher['name']} caught {victim['name']} without UNO! (+2 penalty cards)"
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-25:]
    return next_state


def mask_state_for_viewer(state: dict[str, Any], viewer_player_id: str | None) -> dict[str, Any]:
    """Mask deck and opponents' hands while keeping card counts visible."""
    masked = {
        "phase": state.get("phase"),
        "difficulty": state.get("difficulty"),
        "discard_pile": state.get("discard_pile", [])[-4:],
        "top_card": state["discard_pile"][-1] if state.get("discard_pile") else None,
        "deck_count": len(state.get("deck", [])),
        "active_color": state.get("active_color"),
        "direction": state.get("direction", 1),
        "turn_seat": state.get("turn_seat", 0),
        "has_drawn_this_turn": bool(state.get("has_drawn_this_turn", False)),
        "uno_vulnerable_seat": state.get("uno_vulnerable_seat"),
        "winner_seat": state.get("winner_seat"),
        "winner_name": state.get("winner_name"),
        "last_event": state.get("last_event"),
        "action_log": state.get("action_log", []),
        "move_count": state.get("move_count", 0),
        "legal_cards": (
            get_legal_cards(state, viewer_player_id)
            if viewer_player_id and state.get("phase") == "playing"
            else []
        ),
        "players": [],
    }

    for p in state.get("players", []):
        is_self = viewer_player_id is not None and p["id"] == viewer_player_id
        hand_len = len(p.get("hand", []))
        masked["players"].append(
            {
                "seat": p["seat"],
                "id": p["id"],
                "name": p["name"],
                "is_bot": p.get("is_bot", False),
                "connected": p.get("connected", False),
                "said_uno": p.get("said_uno", False),
                "card_count": hand_len,
                "hand": list(p.get("hand", [])) if is_self else ["??"] * hand_len,
            }
        )
    return masked
