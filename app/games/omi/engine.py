"""Full Omi (4-player partnership trick-taking) game engine with 32-card deck, two-phase dealing, and 10-token scoring."""

from __future__ import annotations

from copy import deepcopy
import random
from typing import Any, Literal

RANKS = ["7", "8", "9", "10", "J", "Q", "K", "A"]
RANK_VALUES: dict[str, int] = {
    "7": 7,
    "8": 8,
    "9": 9,
    "10": 10,
    "J": 11,
    "Q": 12,
    "K": 13,
    "A": 14,
}

SUIT_NAMES: dict[str, str] = {
    "h": "hearts",
    "d": "diamonds",
    "c": "clubs",
    "s": "spades",
}
SUIT_CHAR_BY_NAME: dict[str, str] = {v: k for k, v in SUIT_NAMES.items()}
SUIT_SORT_ORDER: dict[str, int] = {"s": 0, "h": 1, "c": 2, "d": 3}

WIN_TOKENS_TARGET = 10
MAX_SEATS = 4

_RNG = random.SystemRandom()

SuitName = Literal["hearts", "diamonds", "clubs", "spades"]


def card_rank(card: str) -> str:
    return card[:-1]


def card_suit(card: str) -> str:
    return card[-1]


def card_value(card: str) -> int:
    return RANK_VALUES[card_rank(card)]


def normalize_suit_name(suit: str) -> SuitName:
    """Normalize either 'hearts' or 'h' into canonical full suit name."""
    s = suit.strip().lower()
    if s in SUIT_CHAR_BY_NAME:
        return s  # type: ignore[return-value]
    if s in SUIT_NAMES:
        return SUIT_NAMES[s]  # type: ignore[return-value]
    raise ValueError("Invalid suit. Must be hearts, diamonds, clubs, or spades.")


def team_of(seat: int) -> Literal["A", "B"]:
    """Team A = Seats 0 & 2; Team B = Seats 1 & 3."""
    return "A" if seat in (0, 2) else "B"


def sort_hand(cards: list[str]) -> list[str]:
    """Sort cards neatly by alternating suit color and descending rank."""
    return sorted(
        cards,
        key=lambda c: (SUIT_SORT_ORDER.get(card_suit(c), 9), -card_value(c)),
    )


def create_deck() -> list[str]:
    """Create and securely shuffle the 32-card Omi deck (7 through A)."""
    deck = [f"{r}{s}" for s in ("s", "h", "c", "d") for r in RANKS]
    _RNG.shuffle(deck)
    return deck


def _make_player_entry(
    seat: int,
    player_id: str,
    name: str,
    is_bot: bool = False,
    connected: bool = False,
) -> dict[str, Any]:
    return {
        "seat": seat,
        "team": team_of(seat),
        "id": player_id,
        "name": name,
        "is_bot": is_bot,
        "connected": connected,
        "hand": [],
    }


def _append_log(state: dict[str, Any], message: str) -> None:
    log = state.setdefault("action_log", [])
    log.append(message)
    if len(log) > 40:
        del log[:-40]


def create_initial_state(
    creator_id: str,
    creator_name: str,
    mode: str = "multiplayer",
    difficulty: str = "medium",
) -> dict[str, Any]:
    """Create a fresh Omi 4-player table state."""
    players: list[dict[str, Any]] = [
        _make_player_entry(
            seat=0,
            player_id=creator_id,
            name=creator_name,
            is_bot=False,
            connected=False,
        )
    ]

    if mode == "bot":
        bot_labels = {
            1: f"East Bot ({difficulty.capitalize()})",
            2: f"Partner Bot ({difficulty.capitalize()})",
            3: f"West Bot ({difficulty.capitalize()})",
        }
        for seat in (1, 2, 3):
            players.append(
                _make_player_entry(
                    seat=seat,
                    player_id=f"bot_{seat}",
                    name=bot_labels[seat],
                    is_bot=True,
                    connected=True,
                )
            )

    state: dict[str, Any] = {
        "players": players,
        "phase": "waiting",  # waiting | trump_selection | playing | round_over | match_over
        "round_number": 0,
        "trump_caller_seat": 0,
        "trump_caller_team": "A",
        "trump_suit": None,
        "trick_number": 0,
        "lead_seat": None,
        "turn_seat": None,
        "current_trick": [],
        "resolving_trick": False,
        "trick_winner_seat": None,
        "last_trick": None,
        "tricks_won": {"A": 0, "B": 0},
        "tokens": {"A": 0, "B": 0},
        "carryover_bonus": 0,
        "round_summary": None,
        "winner": None,  # "A" | "B" | None
        "deck": [],
        "action_log": ["Omi table opened. Waiting for 4 seats."],
    }

    if mode == "bot":
        return start_round(state)

    return state


def add_player_to_table(
    state: dict[str, Any],
    player_id: str,
    player_name: str,
) -> dict[str, Any]:
    """Seat a human player into the next open seat (0..3) or reconnect."""
    next_state = deepcopy(state)
    players = next_state["players"]

    for p in players:
        if p["id"] == player_id:
            p["name"] = player_name
            return next_state

    if len(players) >= MAX_SEATS:
        raise PermissionError("Table is already full (4/4 seats).")

    used_seats = {p["seat"] for p in players}
    free_seat = next(s for s in range(MAX_SEATS) if s not in used_seats)
    new_player = _make_player_entry(
        seat=free_seat,
        player_id=player_id,
        name=player_name,
        is_bot=False,
        connected=False,
    )
    players.append(new_player)
    players.sort(key=lambda item: item["seat"])
    _append_log(
        next_state,
        f"{player_name} joined Seat {free_seat + 1} (Team {team_of(free_seat)}).",
    )

    if len(players) == MAX_SEATS and next_state["phase"] == "waiting":
        return start_round(next_state)

    return next_state


def fill_vacant_seats_with_bots(
    state: dict[str, Any], difficulty: str = "medium"
) -> dict[str, Any]:
    """Fill any unoccupied seats (0..3) with AI bots and start round if waiting."""
    next_state = deepcopy(state)
    used_seats = {p["seat"] for p in next_state["players"]}
    bot_names = {
        1: f"East Bot ({difficulty.capitalize()})",
        2: f"Partner Bot ({difficulty.capitalize()})",
        3: f"West Bot ({difficulty.capitalize()})",
    }

    for seat in range(MAX_SEATS):
        if seat not in used_seats:
            next_state["players"].append(
                _make_player_entry(
                    seat=seat,
                    player_id=f"bot_{seat}",
                    name=bot_names.get(seat, f"Bot {seat + 1}"),
                    is_bot=True,
                    connected=True,
                )
            )

    next_state["players"].sort(key=lambda item: item["seat"])
    _append_log(next_state, "Filled remaining seats with AI bots.")
    if next_state["phase"] == "waiting" and len(next_state["players"]) == MAX_SEATS:
        return start_round(next_state)
    return next_state


def start_round(state: dict[str, Any]) -> dict[str, Any]:
    """Phase 1 dealing: deal 4 cards per player and prompt trump caller."""
    next_state = deepcopy(state)
    if len(next_state["players"]) < MAX_SEATS:
        raise ValueError("All 4 seats must be filled before starting an Omi round.")

    round_num = next_state.get("round_number", 0) + 1
    next_state["round_number"] = round_num

    caller_seat = 0 if round_num == 1 else (next_state["trump_caller_seat"] + 1) % 4
    next_state["trump_caller_seat"] = caller_seat
    next_state["trump_caller_team"] = team_of(caller_seat)
    next_state["trump_suit"] = None
    next_state["trick_number"] = 0
    next_state["lead_seat"] = None
    next_state["turn_seat"] = caller_seat
    next_state["current_trick"] = []
    next_state["resolving_trick"] = False
    next_state["trick_winner_seat"] = None
    next_state["last_trick"] = None
    next_state["tricks_won"] = {"A": 0, "B": 0}
    next_state["round_summary"] = None
    next_state["phase"] = "trump_selection"

    deck = create_deck()
    for p in next_state["players"]:
        first_four = [deck.pop() for _ in range(4)]
        p["hand"] = sort_hand(first_four)

    next_state["deck"] = deck
    caller = next(p for p in next_state["players"] if p["seat"] == caller_seat)
    _append_log(
        next_state,
        f"Round {round_num}: 4 cards dealt. {caller['name']} (Team {team_of(caller_seat)}) selects Trump.",
    )
    return next_state


def reset_match(state: dict[str, Any]) -> dict[str, Any]:
    """Reset tokens to 0-0 and start a fresh Omi match."""
    next_state = deepcopy(state)
    next_state["round_number"] = 0
    next_state["tokens"] = {"A": 0, "B": 0}
    next_state["carryover_bonus"] = 0
    next_state["winner"] = None
    next_state["action_log"] = ["Match reset to 0 - 0 tokens."]
    if len(next_state["players"]) == MAX_SEATS:
        return start_round(next_state)
    next_state["phase"] = "waiting"
    return next_state


def select_trump(
    state: dict[str, Any], player_id: str, suit: str
) -> dict[str, Any]:
    """Phase 2 dealing: record Trump suit and deal remaining 4 cards per player."""
    if state.get("phase") != "trump_selection":
        raise ValueError("Not currently in Trump selection phase.")

    caller_seat = state["trump_caller_seat"]
    caller = next((p for p in state["players"] if p["seat"] == caller_seat), None)
    if not caller or caller["id"] != player_id:
        raise ValueError("Only the designated Trump caller can choose Trump.")

    canonical_suit = normalize_suit_name(suit)
    next_state = deepcopy(state)
    next_state["trump_suit"] = canonical_suit

    deck = next_state["deck"]
    for p in next_state["players"]:
        remaining_four = [deck.pop() for _ in range(4)]
        p["hand"] = sort_hand(p["hand"] + remaining_four)

    next_state["phase"] = "playing"
    next_state["trick_number"] = 1
    next_state["lead_seat"] = caller_seat
    next_state["turn_seat"] = caller_seat

    _append_log(
        next_state,
        f"{caller['name']} chose {canonical_suit.capitalize()} as Trump. Remaining cards dealt.",
    )
    return next_state


def get_legal_cards(state: dict[str, Any], player_id: str | None) -> list[str]:
    """Return the list of legal playable card codes for player_id on their turn."""
    if state.get("phase") != "playing" or state.get("resolving_trick") or not player_id:
        return []
    turn_seat = state.get("turn_seat")
    player = next((p for p in state["players"] if p["seat"] == turn_seat), None)
    if not player or player["id"] != player_id:
        return []

    hand: list[str] = player.get("hand", [])
    current_trick = state.get("current_trick", [])
    if not current_trick:
        return list(hand)

    led_suit = card_suit(current_trick[0]["card"])
    matching = [c for c in hand if card_suit(c) == led_suit]
    return matching if matching else list(hand)


def determine_trick_winner(
    trick: list[dict[str, Any]], trump_suit_name: str
) -> int:
    """Determine the winning seat from a 4-card trick."""
    trump_char = SUIT_CHAR_BY_NAME[trump_suit_name]
    led_char = card_suit(trick[0]["card"])

    trump_plays = [play for play in trick if card_suit(play["card"]) == trump_char]
    if trump_plays:
        winning_play = max(trump_plays, key=lambda play: card_value(play["card"]))
        return int(winning_play["seat"])

    led_plays = [play for play in trick if card_suit(play["card"]) == led_char]
    winning_play = max(led_plays, key=lambda play: card_value(play["card"]))
    return int(winning_play["seat"])


def _resolve_round(state: dict[str, Any]) -> dict[str, Any]:
    """Score the completed 8-trick round and update 10-token match progress."""
    tricks_a = state["tricks_won"]["A"]
    tricks_b = state["tricks_won"]["B"]
    calling_team = state["trump_caller_team"]
    bonus = state.get("carryover_bonus", 0)

    if tricks_a == 4 and tricks_b == 4:
        state["carryover_bonus"] = bonus + 1
        state["round_summary"] = {
            "round_number": state["round_number"],
            "winner_team": "draw",
            "tokens_awarded": 0,
            "reason": "4-4 Tie — +1 bonus token carries over to next round.",
            "tricks_won": {"A": tricks_a, "B": tricks_b},
        }
        state["phase"] = "round_over"
        state["turn_seat"] = None
        _append_log(
            state,
            f"Round {state['round_number']} tied 4-4! Carryover bonus is now +{state['carryover_bonus']}.",
        )
        return state

    winner_team: Literal["A", "B"] = "A" if tricks_a > tricks_b else "B"
    winning_tricks = max(tricks_a, tricks_b)

    if winning_tricks == 8:
        base_tokens = 3
        reason = f"Kapothi! Team {winner_team} swept all 8 tricks (+3 base"
    elif winner_team == calling_team:
        base_tokens = 1
        reason = f"Team {winner_team} held Trump with {winning_tricks}-8 tricks (+1 base"
    else:
        base_tokens = 2
        reason = f"Team {winner_team} broke Trump with {winning_tricks}-8 tricks (+2 base"

    if bonus > 0:
        reason += f" + {bonus} tie bonus)."
    else:
        reason += ")."

    total_awarded = base_tokens + bonus
    state["carryover_bonus"] = 0
    state["tokens"][winner_team] += total_awarded
    state["round_summary"] = {
        "round_number": state["round_number"],
        "winner_team": winner_team,
        "tokens_awarded": total_awarded,
        "reason": reason,
        "tricks_won": {"A": tricks_a, "B": tricks_b},
    }

    _append_log(
        state,
        f"Round {state['round_number']} complete: Team {winner_team} earns +{total_awarded} token(s).",
    )

    if state["tokens"][winner_team] >= WIN_TOKENS_TARGET:
        state["phase"] = "match_over"
        state["winner"] = winner_team
        state["turn_seat"] = None
        _append_log(
            state,
            f"Match Over! Team {winner_team} reached {state['tokens'][winner_team]} tokens.",
        )
    else:
        state["phase"] = "round_over"
        state["turn_seat"] = None

    return state


def play_card(state: dict[str, Any], player_id: str, card: str) -> dict[str, Any]:
    """Validate follow-suit rules and play a card onto the current trick."""
    if state.get("phase") != "playing":
        raise ValueError("Cannot play a card right now.")
    if state.get("resolving_trick"):
        raise ValueError("Current trick is resolving.")

    turn_seat = state.get("turn_seat")
    player = next((p for p in state["players"] if p["seat"] == turn_seat), None)
    if not player or player["id"] != player_id:
        raise ValueError("It is not your turn.")

    clean_card = card.strip()
    if clean_card not in player["hand"]:
        raise ValueError("Card is not in your hand.")

    legal_cards = get_legal_cards(state, player_id)
    if clean_card not in legal_cards:
        raise ValueError("You must follow the led suit.")

    next_state = deepcopy(state)
    acting_player = next(
        p for p in next_state["players"] if p["seat"] == turn_seat
    )
    acting_player["hand"].remove(clean_card)
    next_state["current_trick"].append(
        {"seat": turn_seat, "name": acting_player["name"], "card": clean_card}
    )

    if len(next_state["current_trick"]) < 4:
        next_state["turn_seat"] = (turn_seat + 1) % 4
        return next_state

    # Keep all 4 cards visible on the center table while highlighting the winner
    trick = next_state["current_trick"]
    winner_seat = determine_trick_winner(trick, next_state["trump_suit"])
    winner_team = team_of(winner_seat)
    winner_player = next(
        p for p in next_state["players"] if p["seat"] == winner_seat
    )

    next_state["tricks_won"][winner_team] += 1
    next_state["resolving_trick"] = True
    next_state["trick_winner_seat"] = winner_seat
    next_state["turn_seat"] = None
    next_state["last_trick"] = {
        "trick_number": next_state["trick_number"],
        "cards": list(trick),
        "winner_seat": winner_seat,
        "winner_name": winner_player["name"],
        "winner_team": winner_team,
    }
    _append_log(
        next_state,
        f"Trick {next_state['trick_number']}: {winner_player['name']} (Team {winner_team}) wins.",
    )
    return next_state


def finalize_trick(state: dict[str, Any]) -> dict[str, Any]:
    """Sweep the 4-card trick after display delay and advance to next trick or round end."""
    if not state.get("resolving_trick"):
        return state

    next_state = deepcopy(state)
    winner_seat = next_state.get("trick_winner_seat")
    next_state["resolving_trick"] = False
    next_state["trick_winner_seat"] = None
    next_state["current_trick"] = []

    if next_state["trick_number"] >= 8:
        return _resolve_round(next_state)

    next_state["trick_number"] += 1
    next_state["lead_seat"] = winner_seat
    next_state["turn_seat"] = winner_seat
    return next_state


def mask_state_for_viewer(
    game_state: dict[str, Any], viewer_player_id: str | None
) -> dict[str, Any]:
    """Return a privacy-safe Omi state: mask opponents' & partner's unplayed hands."""
    masked = {
        key: deepcopy(value)
        for key, value in game_state.items()
        if key != "deck"
    }

    for p in masked.get("players", []):
        if p.get("id") != viewer_player_id:
            p["hand"] = ["??"] * len(p.get("hand", []))

    masked["legal_cards"] = get_legal_cards(game_state, viewer_player_id)
    return masked
