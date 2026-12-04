"""Sri Lankan 304 partnership bidding trick-taking rules engine."""

from __future__ import annotations

from copy import deepcopy
import random
from typing import Any
from uuid import uuid4

SUITS: tuple[str, ...] = ("spades", "hearts", "clubs", "diamonds")
SUIT_CHAR: dict[str, str] = {
    "spades": "s",
    "hearts": "h",
    "clubs": "c",
    "diamonds": "d",
}
CHAR_TO_SUIT: dict[str, str] = {v: k for k, v in SUIT_CHAR.items()}

RANKS: tuple[str, ...] = ("7", "8", "Q", "K", "10", "A", "9", "J")
TRICK_STRENGTH: dict[str, int] = {
    "7": 1,
    "8": 2,
    "Q": 3,
    "K": 4,
    "10": 5,
    "A": 6,
    "9": 7,
    "J": 8,
}
POINT_VALUES: dict[str, int] = {
    "J": 30,
    "9": 20,
    "A": 11,
    "10": 10,
    "K": 3,
    "Q": 2,
    "8": 0,
    "7": 0,
}

STARTING_TOKENS = 11
TARGET_TOKENS = 22
MIN_BID = 160
MAX_BID = 304

BOT_NAMES: tuple[str, ...] = ("bot_kavi", "bot_nimal", "bot_sara")


def build_deck() -> list[str]:
    """Build and shuffle the 32-card (7-A) deck."""
    deck = [f"{rank}{SUIT_CHAR[suit]}" for suit in SUITS for rank in RANKS]
    random.shuffle(deck)
    return deck


def card_suit(card: str) -> str:
    """Return full suit name for a card code such as 'Js' or '10h'."""
    return CHAR_TO_SUIT[card[-1]]


def card_rank(card: str) -> str:
    """Return rank string ('7'..'A') for a card code."""
    return card[:-1]


def card_points(card: str) -> int:
    """Return 304 point value for a card (J=30, 9=20, A=11, 10=10, K=3, Q=2, 8/7=0)."""
    return POINT_VALUES[card_rank(card)]


def _hand_sort_key(card: str) -> tuple[int, int]:
    suit_order = {"s": 0, "h": 1, "c": 2, "d": 3}
    return (suit_order.get(card[-1], 9), -TRICK_STRENGTH[card_rank(card)])


def _team_for_seat(seat: int) -> str:
    return "A" if seat in (0, 2) else "B"


def create_initial_state(
    creator_id: str,
    creator_name: str,
    mode: str = "bot",
    difficulty: str = "medium",
) -> dict[str, Any]:
    """Create a 4-seat 304 table in waiting (multiplayer) or bidding (bot) phase."""
    clean_name = creator_name.strip()[:24] or "Guest_01"
    players: list[dict[str, Any]] = [
        {
            "seat": 0,
            "team": "A",
            "id": creator_id,
            "name": clean_name,
            "is_bot": False,
            "connected": True,
            "hand": [],
        }
    ]

    state: dict[str, Any] = {
        "phase": "waiting",  # waiting | bidding | select_trump | playing | round_over | match_over
        "difficulty": difficulty,
        "players": players,
        "deck": [],
        "dealer_seat": 0,
        "turn_seat": 0,
        "round_number": 0,
        "trick_number": 0,
        "highest_bid": None,
        "highest_bidder_seat": None,
        "highest_bidder_team": None,
        "passed_seats": [],
        "bid_history": [],
        "trump_suit": None,
        "hidden_trump_card": None,
        "trump_revealed": False,
        "trump_revealed_by": None,
        "current_trick": [],
        "resolving_trick": False,
        "trick_winner_seat": None,
        "last_trick": None,
        "points": {"A": 0, "B": 0},
        "tricks_won": {"A": 0, "B": 0},
        "tokens": {"A": STARTING_TOKENS, "B": STARTING_TOKENS},
        "round_summary": None,
        "winner": None,
        "last_event": "Waiting for 4 players to fill Seats 1-4.",
        "action_log": [],
        "move_count": 0,
    }

    if mode == "bot":
        return fill_vacant_seats_with_bots(state, difficulty=difficulty)

    return state


def add_player_to_table(state: dict[str, Any], player_id: str, player_name: str) -> dict[str, Any]:
    """Seat a joining human player into the 4-seat 304 table or reconnect existing seat."""
    next_state = deepcopy(state)
    clean_name = player_name.strip()[:24] or "Player"

    for p in next_state["players"]:
        if p["id"] == player_id:
            p["name"] = clean_name
            p["connected"] = True
            return next_state

    if len(next_state["players"]) >= 4:
        raise ValueError("304 table is already full (4/4 seats).")
    if next_state["phase"] != "waiting":
        raise ValueError("Match has already started.")

    seat_idx = len(next_state["players"])
    next_state["players"].append(
        {
            "seat": seat_idx,
            "team": _team_for_seat(seat_idx),
            "id": player_id,
            "name": clean_name,
            "is_bot": False,
            "connected": False,
            "hand": [],
        }
    )
    msg = f"{clean_name} joined Seat {seat_idx + 1} (Team {_team_for_seat(seat_idx)})."
    next_state["last_event"] = msg
    next_state["action_log"].append(msg)

    if len(next_state["players"]) == 4:
        return start_round(next_state)
    return next_state


def fill_vacant_seats_with_bots(state: dict[str, Any], difficulty: str = "medium") -> dict[str, Any]:
    """Fill vacant seats up to 4 with partnership AI bots and deal Round 1."""
    if len(state["players"]) >= 4 and state["phase"] != "waiting":
        return deepcopy(state)

    next_state = deepcopy(state)
    next_state["difficulty"] = difficulty
    diff_label = difficulty.capitalize()

    bot_idx = 0
    while len(next_state["players"]) < 4:
        seat_idx = len(next_state["players"])
        bname = BOT_NAMES[bot_idx % len(BOT_NAMES)]
        bot_idx += 1
        next_state["players"].append(
            {
                "seat": seat_idx,
                "team": _team_for_seat(seat_idx),
                "id": f"304_bot_{seat_idx}_{uuid4().hex[:6]}",
                "name": f"{bname} ({diff_label})",
                "is_bot": True,
                "connected": True,
                "hand": [],
            }
        )

    if next_state["phase"] == "waiting":
        return start_round(next_state)
    return next_state


def start_round(state: dict[str, Any]) -> dict[str, Any]:
    """Phase 1 deal: deal 4 cards to each of the 4 players and start the bidding auction."""
    if len(state["players"]) != 4:
        raise ValueError("304 requires exactly 4 seated players.")

    next_state = deepcopy(state)
    deck = build_deck()
    next_state["round_number"] = int(next_state.get("round_number", 0)) + 1
    if next_state["round_number"] > 1:
        next_state["dealer_seat"] = (next_state["dealer_seat"] + 1) % 4

    for idx, p in enumerate(next_state["players"]):
        p["seat"] = idx
        p["team"] = _team_for_seat(idx)
        p["hand"] = sorted(deck[:4], key=_hand_sort_key)
        deck = deck[4:]

    first_bidder = (next_state["dealer_seat"] + 1) % 4
    next_state["deck"] = deck
    next_state["phase"] = "bidding"
    next_state["turn_seat"] = first_bidder
    next_state["trick_number"] = 0
    next_state["highest_bid"] = None
    next_state["highest_bidder_seat"] = None
    next_state["highest_bidder_team"] = None
    next_state["passed_seats"] = []
    next_state["bid_history"] = []
    next_state["trump_suit"] = None
    next_state["hidden_trump_card"] = None
    next_state["trump_revealed"] = False
    next_state["trump_revealed_by"] = None
    next_state["current_trick"] = []
    next_state["resolving_trick"] = False
    next_state["trick_winner_seat"] = None
    next_state["last_trick"] = None
    next_state["points"] = {"A": 0, "B": 0}
    next_state["tricks_won"] = {"A": 0, "B": 0}
    next_state["round_summary"] = None

    starter = next_state["players"][first_bidder]
    msg = f"Round {next_state['round_number']}: 4 cards dealt. Bidding opens with {starter['name']}."
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-30:]
    return next_state


def reset_match(state: dict[str, Any]) -> dict[str, Any]:
    """Reset tokens to 11-11 and start a fresh Round 1 with the same players."""
    next_state = deepcopy(state)
    next_state["tokens"] = {"A": STARTING_TOKENS, "B": STARTING_TOKENS}
    next_state["winner"] = None
    next_state["round_number"] = 0
    next_state["dealer_seat"] = 0
    next_state["action_log"] = []
    if len(next_state["players"]) == 4:
        return start_round(next_state)
    next_state["phase"] = "waiting"
    return next_state


def _next_active_bidder(passed_seats: list[int], current_seat: int) -> int | None:
    passed = set(passed_seats)
    for step in range(1, 5):
        cand = (current_seat + step) % 4
        if cand not in passed:
            return cand
    return None


def place_bid(
    state: dict[str, Any],
    player_id: str,
    action: str,
    amount: int | None = None,
) -> dict[str, Any]:
    """Process a bid (160-304) or pass during the Phase 1 auction."""
    if state.get("phase") != "bidding":
        raise ValueError("Bidding auction is not active.")

    next_state = deepcopy(state)
    players = next_state["players"]
    turn_seat = next_state["turn_seat"]
    player = next((p for p in players if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        raise ValueError("It is not your turn to bid.")

    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    if action == "pass":
        if turn_seat not in next_state["passed_seats"]:
            next_state["passed_seats"].append(turn_seat)
        next_state["bid_history"].append({"seat": turn_seat, "name": player["name"], "bid": "Pass"})
        log_msg = f"{player['name']} passed."

        active_seats = [s for s in range(4) if s not in next_state["passed_seats"]]
        highest_seat = next_state["highest_bidder_seat"]

        # Everyone passed with no bid -> redeal cleanly
        if not active_seats and highest_seat is None:
            redeal = start_round(next_state)
            redeal["last_event"] = "All players passed — redealing 4 cards."
            redeal["action_log"] = (redeal["action_log"] + [redeal["last_event"]])[-30:]
            return redeal

        # Auction concludes when only the highest bidder hasn't passed (or 3 passed after bid)
        if highest_seat is not None and len(active_seats) <= 1:
            winner = players[highest_seat]
            next_state["phase"] = "select_trump"
            next_state["turn_seat"] = highest_seat
            msg = f"{winner['name']} won the contract at {next_state['highest_bid']}! Choose hidden Trump card."
            next_state["last_event"] = msg
            next_state["action_log"] = (next_state["action_log"] + [log_msg, msg])[-30:]
            return next_state

        nxt = _next_active_bidder(next_state["passed_seats"], turn_seat)
        if nxt is None:
            redeal = start_round(next_state)
            return redeal
        next_state["turn_seat"] = nxt
        next_state["last_event"] = log_msg
        next_state["action_log"] = (next_state["action_log"] + [log_msg])[-30:]
        return next_state

    if action != "bid":
        raise ValueError("Invalid bid action.")
    if amount is None or isinstance(amount, bool) or not isinstance(amount, int):
        raise ValueError("Provide a valid integer bid amount.")

    cur_high = next_state.get("highest_bid")
    min_allowed = MIN_BID if cur_high is None else cur_high + 1
    if amount < min_allowed or amount > MAX_BID:
        raise ValueError(f"Bid must be between {min_allowed} and {MAX_BID}.")

    next_state["highest_bid"] = amount
    next_state["highest_bidder_seat"] = turn_seat
    next_state["highest_bidder_team"] = player["team"]
    next_state["bid_history"].append({"seat": turn_seat, "name": player["name"], "bid": amount})
    log_msg = f"{player['name']} (Team {player['team']}) bid {amount}."

    if amount == MAX_BID or len(next_state["passed_seats"]) >= 3:
        next_state["phase"] = "select_trump"
        next_state["turn_seat"] = turn_seat
        msg = f"{player['name']} won the bid at {amount}! Select hidden Trump card."
        next_state["last_event"] = msg
        next_state["action_log"] = (next_state["action_log"] + [log_msg, msg])[-30:]
        return next_state

    nxt = _next_active_bidder(next_state["passed_seats"], turn_seat)
    next_state["turn_seat"] = nxt if nxt is not None else turn_seat
    next_state["last_event"] = log_msg
    next_state["action_log"] = (next_state["action_log"] + [log_msg])[-30:]
    return next_state


def select_hidden_trump(state: dict[str, Any], player_id: str, card: str) -> dict[str, Any]:
    """Highest bidder chooses 1 card from their 4-card hand as Hidden Trump, then deals remaining 4 cards."""
    if state.get("phase") != "select_trump":
        raise ValueError("Not currently selecting the hidden Trump card.")

    next_state = deepcopy(state)
    players = next_state["players"]
    bidder_seat = next_state["highest_bidder_seat"]
    bidder = next((p for p in players if p["id"] == player_id), None)
    if not bidder or bidder["seat"] != bidder_seat:
        raise ValueError("Only the highest bidder selects the hidden Trump card.")
    if card not in bidder["hand"]:
        raise ValueError("Choose one of your 4 dealt cards as the hidden Trump card.")

    # Place chosen card face-down as hidden trump
    bidder["hand"].remove(card)
    next_state["hidden_trump_card"] = card
    next_state["trump_suit"] = card_suit(card)
    next_state["trump_revealed"] = False
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    # Phase 2 Deal: deal remaining 4 cards to each player (16 cards total)
    deck = next_state["deck"]
    for p in players:
        p["hand"] = sorted(p["hand"] + deck[:4], key=_hand_sort_key)
        deck = deck[4:]
    next_state["deck"] = deck

    next_state["phase"] = "playing"
    next_state["trick_number"] = 1
    first_lead = (next_state["dealer_seat"] + 1) % 4
    next_state["turn_seat"] = first_lead

    lead_player = players[first_lead]
    msg = (
        f"{bidder['name']} placed a face-down Trump card. "
        f"Remaining 4 cards dealt — {lead_player['name']} leads Trick 1."
    )
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-30:]
    return next_state


def can_reveal_trump(state: dict[str, Any], player_id: str) -> bool:
    """Return True if player_id can legally open the hidden Trump card right now."""
    if state.get("phase") != "playing" or state.get("resolving_trick"):
        return False
    if state.get("trump_revealed"):
        return False
    trick = state.get("current_trick", [])
    if not trick:
        # Cannot reveal trump when leading a fresh trick while trump is closed
        return False
    player = next((p for p in state["players"] if p["id"] == player_id), None)
    if not player or player["seat"] != state.get("turn_seat"):
        return False

    led_suit = card_suit(trick[0]["card"])
    has_led_suit = any(card_suit(c) == led_suit for c in player.get("hand", []))
    return not has_led_suit


def _expose_hidden_trump(next_state: dict[str, Any], revealer_name: str, auto: bool = False) -> str:
    """Reveal trump suit and return the hidden trump card back into the bidder's hand."""
    hidden_card = next_state["hidden_trump_card"]
    bidder_seat = next_state["highest_bidder_seat"]
    if hidden_card and bidder_seat is not None:
        bidder = next_state["players"][bidder_seat]
        if hidden_card not in bidder["hand"]:
            bidder["hand"] = sorted(bidder["hand"] + [hidden_card], key=_hand_sort_key)
    next_state["trump_revealed"] = True
    next_state["trump_revealed_by"] = revealer_name
    suit_label = (next_state.get("trump_suit") or "trump").capitalize()
    if auto:
        return f"Trump auto-revealed ({suit_label}) for final play."
    return f"{revealer_name} revealed Trump: {suit_label}!"


def reveal_trump(state: dict[str, Any], player_id: str) -> dict[str, Any]:
    """Reveal the hidden Trump card when void in the led suit."""
    if not can_reveal_trump(state, player_id):
        raise ValueError("You can only reveal Trump on your turn when void in the led suit.")

    next_state = deepcopy(state)
    player = next(p for p in next_state["players"] if p["id"] == player_id)
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1
    msg = _expose_hidden_trump(next_state, player["name"], auto=False)
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-30:]
    return next_state


def get_legal_cards(state: dict[str, Any], player_id: str) -> list[str]:
    """Return legal cards for player_id respecting follow-suit rules."""
    if state.get("phase") != "playing" or state.get("resolving_trick"):
        return []
    player = next((p for p in state["players"] if p["id"] == player_id), None)
    if not player or player["seat"] != state.get("turn_seat"):
        return []

    hand = list(player.get("hand", []))
    if not hand and state.get("hidden_trump_card") and not state.get("trump_revealed") and player["seat"] == state.get("highest_bidder_seat"):
        return [state["hidden_trump_card"]]

    trick = state.get("current_trick", [])
    if not trick:
        return hand

    led_suit = card_suit(trick[0]["card"])
    matching = [c for c in hand if card_suit(c) == led_suit]
    return matching if matching else hand


def _evaluate_trick_winner(
    trick: list[dict[str, Any]],
    trump_suit: str | None,
    trump_revealed: bool,
) -> int:
    led_suit = card_suit(trick[0]["card"])

    def strength(play: dict[str, Any]) -> tuple[int, int]:
        c = play["card"]
        s = card_suit(c)
        r = card_rank(c)
        if trump_revealed and trump_suit and s == trump_suit:
            return (2, TRICK_STRENGTH[r])
        if s == led_suit:
            return (1, TRICK_STRENGTH[r])
        return (0, 0)

    winner = max(trick, key=strength)
    return int(winner["seat"])


def play_card(state: dict[str, Any], player_id: str, card: str) -> dict[str, Any]:
    """Play a legal card onto the center trick; pauses with resolving_trick=True on card 4."""
    if state.get("phase") != "playing":
        raise ValueError("Trick play is not currently active.")
    if state.get("resolving_trick"):
        raise ValueError("Current trick is finishing — wait a moment.")

    next_state = deepcopy(state)
    players = next_state["players"]
    turn_seat = next_state["turn_seat"]
    player = next((p for p in players if p["id"] == player_id), None)
    if not player or player["seat"] != turn_seat:
        raise ValueError("It is not your turn.")

    # Auto-reveal hidden trump card if bidder only has their buried card left on trick 8
    auto_msg = None
    if (
        not player["hand"]
        and not next_state["trump_revealed"]
        and next_state.get("hidden_trump_card")
        and player["seat"] == next_state.get("highest_bidder_seat")
    ):
        auto_msg = _expose_hidden_trump(next_state, player["name"], auto=True)

    legal = get_legal_cards(next_state, player_id)
    if card not in legal:
        raise ValueError("You must follow the led suit if you hold one.")

    player["hand"].remove(card)
    next_state["current_trick"].append(
        {"seat": turn_seat, "name": player["name"], "card": card}
    )
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    if auto_msg:
        next_state["action_log"] = (next_state["action_log"] + [auto_msg])[-30:]

    if len(next_state["current_trick"]) < 4:
        next_state["turn_seat"] = (turn_seat + 1) % 4
        msg = f"{player['name']} played {card}."
        next_state["last_event"] = msg
        next_state["action_log"] = (next_state["action_log"] + [msg])[-30:]
        return next_state

    # 4th card placed: evaluate winner, keep all 4 cards visible for 1.4s sweep!
    winner_seat = _evaluate_trick_winner(
        next_state["current_trick"],
        next_state.get("trump_suit"),
        bool(next_state.get("trump_revealed")),
    )
    winner_player = players[winner_seat]
    next_state["resolving_trick"] = True
    next_state["trick_winner_seat"] = winner_seat
    msg = f"{player['name']} played {card}. {winner_player['name']} takes the trick."
    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-30:]
    return next_state


def finalize_trick(state: dict[str, Any]) -> dict[str, Any]:
    """Sweep the 4-card trick after the 1.4s pause, award points, and check round/token completion."""
    if not state.get("resolving_trick"):
        return deepcopy(state)

    next_state = deepcopy(state)
    players = next_state["players"]
    trick = list(next_state.get("current_trick", []))
    winner_seat = next_state.get("trick_winner_seat")
    if winner_seat is None and trick:
        winner_seat = _evaluate_trick_winner(
            trick,
            next_state.get("trump_suit"),
            bool(next_state.get("trump_revealed")),
        )

    winner_player = players[int(winner_seat)]
    winner_team = winner_player["team"]
    trick_pts = sum(card_points(t["card"]) for t in trick)

    next_state["points"][winner_team] = int(next_state["points"][winner_team]) + trick_pts
    next_state["tricks_won"][winner_team] = int(next_state["tricks_won"][winner_team]) + 1
    next_state["last_trick"] = {
        "trick_number": next_state["trick_number"],
        "cards": trick,
        "winner_seat": int(winner_seat),
        "winner_name": winner_player["name"],
        "winner_team": winner_team,
        "points": trick_pts,
    }
    next_state["current_trick"] = []
    next_state["resolving_trick"] = False
    next_state["trick_winner_seat"] = None
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1

    # Check if all 8 tricks finished
    if next_state["trick_number"] >= 8:
        return _resolve_round_tokens(next_state)

    # Otherwise advance to next trick; if trick 8 starts and bidder hasn't revealed trump yet, auto-reveal so they have 8th card
    next_state["trick_number"] = int(next_state["trick_number"]) + 1
    next_state["turn_seat"] = int(winner_seat)

    bidder_seat = next_state.get("highest_bidder_seat")
    if (
        not next_state.get("trump_revealed")
        and next_state.get("hidden_trump_card")
        and bidder_seat is not None
        and not players[bidder_seat]["hand"]
    ):
        auto_msg = _expose_hidden_trump(next_state, players[bidder_seat]["name"], auto=True)
        next_state["action_log"] = (next_state["action_log"] + [auto_msg])[-30:]

    return next_state


def _resolve_round_tokens(next_state: dict[str, Any]) -> dict[str, Any]:
    """Score the 304 round against the contract bid and transfer tokens."""
    # Ensure hidden trump card is visible in round summary if never revealed
    if not next_state.get("trump_revealed") and next_state.get("hidden_trump_card"):
        _expose_hidden_trump(next_state, "End of Round", auto=True)

    bid = int(next_state.get("highest_bid") or MIN_BID)
    bidder_team = next_state.get("highest_bidder_team") or "A"
    defender_team = "B" if bidder_team == "A" else "A"
    bidder_pts = int(next_state["points"][bidder_team])

    if bid < 200:
        base_stake = 1
    elif bid < 250:
        base_stake = 2
    else:
        base_stake = 3

    succeeded = bidder_pts >= bid
    if succeeded:
        transfer = min(base_stake, int(next_state["tokens"][defender_team]))
        next_state["tokens"][bidder_team] += transfer
        next_state["tokens"][defender_team] -= transfer
        reason = (
            f"Team {bidder_team} made {bidder_pts}/{bid} pts and collected "
            f"{transfer} token{'s' if transfer != 1 else ''}!"
        )
    else:
        transfer = min(base_stake + 1, int(next_state["tokens"][bidder_team]))
        next_state["tokens"][defender_team] += transfer
        next_state["tokens"][bidder_team] -= transfer
        reason = (
            f"Team {bidder_team} fell short ({bidder_pts}/{bid} pts) and paid "
            f"{transfer} token{'s' if transfer != 1 else ''} to Team {defender_team}."
        )

    next_state["round_summary"] = {
        "round_number": next_state["round_number"],
        "bid": bid,
        "bidder_team": bidder_team,
        "bidder_points": bidder_pts,
        "defender_points": int(next_state["points"][defender_team]),
        "succeeded": succeeded,
        "tokens_transferred": transfer,
        "reason": reason,
    }

    if next_state["tokens"]["A"] >= TARGET_TOKENS:
        next_state["phase"] = "match_over"
        next_state["winner"] = "A"
        msg = f"{reason} Team A reached {TARGET_TOKENS} tokens and won the 304 match!"
    elif next_state["tokens"]["B"] >= TARGET_TOKENS:
        next_state["phase"] = "match_over"
        next_state["winner"] = "B"
        msg = f"{reason} Team B reached {TARGET_TOKENS} tokens and won the 304 match!"
    else:
        next_state["phase"] = "round_over"
        msg = reason

    next_state["last_event"] = msg
    next_state["action_log"] = (next_state["action_log"] + [msg])[-30:]
    return next_state


def mask_state_for_viewer(state: dict[str, Any], viewer_player_id: str | None) -> dict[str, Any]:
    """Mask deck, opponent hands, and closed hidden Trump card per viewer."""
    viewer = next(
        (p for p in state.get("players", []) if viewer_player_id and p["id"] == viewer_player_id),
        None,
    )
    is_bidder = viewer is not None and viewer["seat"] == state.get("highest_bidder_seat")
    trump_revealed = bool(state.get("trump_revealed", False))

    masked = {
        "phase": state.get("phase"),
        "difficulty": state.get("difficulty"),
        "dealer_seat": state.get("dealer_seat", 0),
        "turn_seat": state.get("turn_seat", 0),
        "round_number": state.get("round_number", 0),
        "trick_number": state.get("trick_number", 0),
        "highest_bid": state.get("highest_bid"),
        "highest_bidder_seat": state.get("highest_bidder_seat"),
        "highest_bidder_team": state.get("highest_bidder_team"),
        "passed_seats": list(state.get("passed_seats", [])),
        "bid_history": list(state.get("bid_history", []))[-8:],
        "trump_revealed": trump_revealed,
        "trump_revealed_by": state.get("trump_revealed_by"),
        "trump_suit": state.get("trump_suit") if (trump_revealed or is_bidder) else None,
        "hidden_trump_card": state.get("hidden_trump_card") if (trump_revealed or is_bidder) else ("??" if state.get("hidden_trump_card") else None),
        "current_trick": list(state.get("current_trick", [])),
        "resolving_trick": bool(state.get("resolving_trick", False)),
        "trick_winner_seat": state.get("trick_winner_seat"),
        "last_trick": state.get("last_trick"),
        "points": dict(state.get("points", {"A": 0, "B": 0})),
        "tricks_won": dict(state.get("tricks_won", {"A": 0, "B": 0})),
        "tokens": dict(state.get("tokens", {"A": STARTING_TOKENS, "B": STARTING_TOKENS})),
        "round_summary": state.get("round_summary"),
        "winner": state.get("winner"),
        "last_event": state.get("last_event"),
        "action_log": list(state.get("action_log", [])),
        "move_count": state.get("move_count", 0),
        "legal_cards": (
            get_legal_cards(state, viewer_player_id)
            if viewer_player_id and state.get("phase") == "playing"
            else []
        ),
        "can_reveal_trump": (
            can_reveal_trump(state, viewer_player_id)
            if viewer_player_id and state.get("phase") == "playing"
            else False
        ),
        "players": [],
    }

    for p in state.get("players", []):
        is_self = viewer_player_id is not None and p["id"] == viewer_player_id
        hand_len = len(p.get("hand", []))
        masked["players"].append(
            {
                "seat": p["seat"],
                "team": p["team"],
                "id": p["id"],
                "name": p["name"],
                "is_bot": p.get("is_bot", False),
                "connected": p.get("connected", False),
                "card_count": hand_len,
                "hand": list(p.get("hand", [])) if is_self else ["??"] * hand_len,
            }
        )
    return masked
