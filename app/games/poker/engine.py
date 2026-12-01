"""No-Limit Texas Hold'em Poker engine with 2-6 seats, 7-card evaluator, side pots, and full betting rules."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from itertools import combinations
import random
from typing import Any, Literal

RANKS = "23456789TJQKA"
SUITS = "shdc"
RANK_VALUES: dict[str, int] = {r: idx + 2 for idx, r in enumerate(RANKS)}

SMALL_BLIND = 10
BIG_BLIND = 20
STARTING_CHIPS = 1000
MAX_SEATS = 6

_RNG = random.SystemRandom()

PokerAction = Literal["fold", "check", "call", "raise", "all_in"]


def create_deck() -> list[str]:
    """Return a freshly shuffled 52-card deck."""
    deck = [f"{r}{s}" for r in RANKS for s in SUITS]
    _RNG.shuffle(deck)
    return deck


def evaluate_5card(cards: list[str] | tuple[str, ...]) -> tuple[tuple[int, ...], str]:
    """Evaluate a 5-card hand and return (comparable_score_tuple, human_label)."""
    ranks = sorted((RANK_VALUES[c[0]] for c in cards), reverse=True)
    suits = [c[1] for c in cards]
    is_flush = len(set(suits)) == 1

    unique_ranks = sorted(set(ranks), reverse=True)
    is_straight = False
    straight_high = 0
    if len(unique_ranks) == 5:
        if unique_ranks[0] - unique_ranks[4] == 4:
            is_straight = True
            straight_high = unique_ranks[0]
        elif unique_ranks == [14, 5, 4, 3, 2]:
            is_straight = True
            straight_high = 5  # Wheel (A-2-3-4-5)

    counts = Counter(ranks)
    groups = sorted(counts.items(), key=lambda kv: (-kv[1], -kv[0]))
    freq_pattern = [count for _, count in groups]
    grouped_ranks = [rank for rank, _ in groups]

    if is_flush and is_straight:
        label = "Royal Flush" if straight_high == 14 else "Straight Flush"
        return (8, straight_high), label
    if freq_pattern == [4, 1]:
        return (7, grouped_ranks[0], grouped_ranks[1]), "Four of a Kind"
    if freq_pattern == [3, 2]:
        return (6, grouped_ranks[0], grouped_ranks[1]), "Full House"
    if is_flush:
        return (5, *ranks), "Flush"
    if is_straight:
        return (4, straight_high), "Straight"
    if freq_pattern == [3, 1, 1]:
        return (3, grouped_ranks[0], grouped_ranks[1], grouped_ranks[2]), "Three of a Kind"
    if freq_pattern == [2, 2, 1]:
        return (2, grouped_ranks[0], grouped_ranks[1], grouped_ranks[2]), "Two Pair"
    if freq_pattern == [2, 1, 1, 1]:
        return (
            1,
            grouped_ranks[0],
            grouped_ranks[1],
            grouped_ranks[2],
            grouped_ranks[3],
        ), "One Pair"
    return (0, *ranks), "High Card"


def evaluate_best_hand(
    cards: list[str],
) -> tuple[tuple[int, ...], str, list[str]]:
    """Find the strongest 5-card hand from 5-7 cards."""
    if len(cards) < 5:
        raise ValueError("At least 5 cards are required to evaluate a Poker hand.")

    best_score: tuple[int, ...] = (-1,)
    best_label = "High Card"
    best_five: list[str] = list(cards[:5])

    for combo in combinations(cards, 5):
        score, label = evaluate_5card(combo)
        if score > best_score:
            best_score = score
            best_label = label
            best_five = list(combo)

    return best_score, best_label, best_five


def make_player_entry(
    seat: int,
    player_id: str,
    name: str,
    is_bot: bool = False,
    connected: bool = False,
    chips: int = STARTING_CHIPS,
) -> dict[str, Any]:
    """Create a fresh seat entry for a Poker table."""
    return {
        "seat": seat,
        "id": player_id,
        "name": name,
        "is_bot": is_bot,
        "connected": connected,
        "chips": chips,
        "hole_cards": [],
        "bet_in_round": 0,
        "total_bet_in_hand": 0,
        "folded": False,
        "all_in": False,
        "acted_this_round": False,
        "in_hand": False,
        "last_action": None,
    }


def create_initial_state(
    creator_id: str,
    creator_name: str,
    mode: str = "multiplayer",
    bot_count: int = 3,
    difficulty: str = "medium",
) -> dict[str, Any]:
    """Create the initial Texas Hold'em table state."""
    players: list[dict[str, Any]] = [
        make_player_entry(
            seat=0,
            player_id=creator_id,
            name=creator_name,
            is_bot=False,
            connected=False,
            chips=STARTING_CHIPS,
        )
    ]

    if mode == "bot":
        clamped_bots = max(1, min(5, bot_count))
        bot_names = ["Viktor", "Elena", "Marcus", "Sora", "Julian"]
        for i in range(clamped_bots):
            players.append(
                make_player_entry(
                    seat=i + 1,
                    player_id=f"bot_{i + 1}",
                    name=f"{bot_names[i]} ({difficulty.capitalize()})",
                    is_bot=True,
                    connected=True,
                    chips=STARTING_CHIPS,
                )
            )

    state: dict[str, Any] = {
        "players": players,
        "small_blind": SMALL_BLIND,
        "big_blind": BIG_BLIND,
        "dealer_seat": 0,
        "sb_seat": None,
        "bb_seat": None,
        "phase": "waiting",
        "pot": 0,
        "current_bet": 0,
        "min_raise": BIG_BLIND,
        "community_cards": [],
        "deck": [],
        "turn_seat": None,
        "hand_number": 0,
        "winners": [],
        "action_log": ["Table opened. Waiting to deal."],
    }

    if mode == "bot" and len(players) >= 2:
        return start_hand(state)

    return state


def add_player_to_table(
    state: dict[str, Any],
    player_id: str,
    player_name: str,
) -> dict[str, Any]:
    """Seat a new human player at the table (up to 6 seats)."""
    next_state = deepcopy(state)
    players = next_state["players"]

    for p in players:
        if p["id"] == player_id:
            p["name"] = player_name
            return next_state

    if len(players) >= MAX_SEATS:
        raise PermissionError("Table is full (maximum 6 players).")

    used_seats = {p["seat"] for p in players}
    free_seat = next(s for s in range(MAX_SEATS) if s not in used_seats)
    new_player = make_player_entry(
        seat=free_seat,
        player_id=player_id,
        name=player_name,
        is_bot=False,
        connected=False,
        chips=STARTING_CHIPS,
    )
    # Newcomer waits until the next hand if one is currently in progress
    if next_state["phase"] in ("preflop", "flop", "turn", "river"):
        new_player["folded"] = True
        new_player["in_hand"] = False
    players.append(new_player)
    players.sort(key=lambda item: item["seat"])
    _append_log(next_state, f"{player_name} joined seat {free_seat + 1}.")
    return next_state


def _append_log(state: dict[str, Any], message: str) -> None:
    log = state.setdefault("action_log", [])
    log.append(message)
    if len(log) > 40:
        del log[:-40]


def _ordered_seats(players: list[dict[str, Any]]) -> list[int]:
    return sorted(p["seat"] for p in players)


def _player_by_seat(state: dict[str, Any], seat: int | None) -> dict[str, Any] | None:
    if seat is None:
        return None
    return next((p for p in state["players"] if p["seat"] == seat), None)


def _next_matching_seat(
    state: dict[str, Any],
    after_seat: int,
    predicate: Any,
) -> int | None:
    seats = _ordered_seats(state["players"])
    if not seats:
        return None
    start_pos = 0
    for idx, s in enumerate(seats):
        if s > after_seat:
            start_pos = idx
            break
    else:
        start_pos = 0

    ordered = seats[start_pos:] + seats[:start_pos]
    for s in ordered:
        p = _player_by_seat(state, s)
        if p and predicate(p):
            return s
    return None


def _can_act(player: dict[str, Any]) -> bool:
    return player["in_hand"] and not player["folded"] and not player["all_in"]


def _in_pot(player: dict[str, Any]) -> bool:
    return player["in_hand"] and not player["folded"]


def _commit_chips(state: dict[str, Any], player: dict[str, Any], amount: int) -> int:
    actual = min(amount, player["chips"])
    player["chips"] -= actual
    player["bet_in_round"] += actual
    player["total_bet_in_hand"] += actual
    state["pot"] += actual
    if player["chips"] == 0:
        player["all_in"] = True
    return actual


def start_hand(state: dict[str, Any]) -> dict[str, Any]:
    """Deal a fresh No-Limit Hold'em hand among players with chips > 0."""
    next_state = deepcopy(state)
    eligible = [p for p in next_state["players"] if p["chips"] > 0]
    if len(eligible) < 2:
        next_state["phase"] = "match_over"
        next_state["turn_seat"] = None
        return next_state

    hand_num = next_state.get("hand_number", 0) + 1
    next_state["hand_number"] = hand_num

    if hand_num == 1:
        dealer_seat = eligible[0]["seat"]
    else:
        dealer_seat = _next_matching_seat(
            next_state,
            next_state["dealer_seat"],
            lambda p: p["chips"] > 0,
        )
        if dealer_seat is None:
            dealer_seat = eligible[0]["seat"]

    next_state["dealer_seat"] = dealer_seat
    next_state["deck"] = create_deck()
    next_state["community_cards"] = []
    next_state["pot"] = 0
    next_state["winners"] = []
    next_state["phase"] = "preflop"
    next_state["min_raise"] = next_state["big_blind"]

    for p in next_state["players"]:
        p["bet_in_round"] = 0
        p["total_bet_in_hand"] = 0
        p["acted_this_round"] = False
        p["last_action"] = None
        if p["chips"] > 0:
            p["in_hand"] = True
            p["folded"] = False
            p["all_in"] = False
            p["hole_cards"] = [next_state["deck"].pop(), next_state["deck"].pop()]
        else:
            p["in_hand"] = False
            p["folded"] = True
            p["all_in"] = False
            p["hole_cards"] = []

    if len(eligible) == 2:
        sb_seat = dealer_seat
        bb_seat = _next_matching_seat(next_state, sb_seat, lambda p: p["in_hand"])
    else:
        sb_seat = _next_matching_seat(next_state, dealer_seat, lambda p: p["in_hand"])
        bb_seat = _next_matching_seat(next_state, sb_seat, lambda p: p["in_hand"])

    next_state["sb_seat"] = sb_seat
    next_state["bb_seat"] = bb_seat

    sb_player = _player_by_seat(next_state, sb_seat)
    bb_player = _player_by_seat(next_state, bb_seat)
    assert sb_player is not None and bb_player is not None

    sb_posted = _commit_chips(next_state, sb_player, next_state["small_blind"])
    sb_player["last_action"] = f"SB {sb_posted}"
    bb_posted = _commit_chips(next_state, bb_player, next_state["big_blind"])
    bb_player["last_action"] = f"BB {bb_posted}"

    next_state["current_bet"] = max(sb_posted, bb_posted)
    _append_log(
        next_state,
        f"Hand #{hand_num} dealt. Blinds: {sb_player['name']} ({sb_posted}), {bb_player['name']} ({bb_posted}).",
    )

    first_actor = _next_matching_seat(next_state, bb_seat, _can_act)
    can_act_count = sum(1 for p in next_state["players"] if _can_act(p))
    if can_act_count < 2 and all(
        p["bet_in_round"] >= next_state["current_bet"] or p["all_in"]
        for p in next_state["players"]
        if _in_pot(p)
    ):
        return _runout_to_showdown(next_state)

    next_state["turn_seat"] = first_actor
    return next_state


def reset_table_match(state: dict[str, Any]) -> dict[str, Any]:
    """Reset all players' chip stacks to STARTING_CHIPS and deal a new match."""
    next_state = deepcopy(state)
    for p in next_state["players"]:
        p["chips"] = STARTING_CHIPS
    next_state["hand_number"] = 0
    next_state["action_log"] = ["Table stacks reset to 1,000."]
    return start_hand(next_state)


def _award_uncontested_pot(state: dict[str, Any]) -> dict[str, Any]:
    contenders = [p for p in state["players"] if _in_pot(p)]
    winner = contenders[0]
    won = state["pot"]
    winner["chips"] += won
    state["winners"] = [
        {
            "seat": winner["seat"],
            "name": winner["name"],
            "amount": won,
            "hand_name": "Opponents Folded",
            "best_cards": [],
        }
    ]
    _append_log(state, f"{winner['name']} wins {won} uncontested.")
    state["turn_seat"] = None
    active_with_chips = sum(1 for p in state["players"] if p["chips"] > 0)
    state["phase"] = "match_over" if active_with_chips < 2 else "hand_over"
    return state


def _resolve_showdown(state: dict[str, Any]) -> dict[str, Any]:
    """Evaluate 7-card hands across main & side pots and distribute chips."""
    state["phase"] = "showdown"
    state["turn_seat"] = None

    contenders = [p for p in state["players"] if _in_pot(p)]
    evaluations: dict[int, tuple[tuple[int, ...], str, list[str]]] = {}
    for p in contenders:
        cards = p["hole_cards"] + state["community_cards"]
        evaluations[p["seat"]] = evaluate_best_hand(cards)

    bet_levels = sorted(
        {p["total_bet_in_hand"] for p in state["players"] if p["total_bet_in_hand"] > 0}
    )

    payouts: dict[int, int] = {}
    prev_level = 0
    for level in bet_levels:
        slice_amount = sum(
            max(0, min(p["total_bet_in_hand"], level) - prev_level)
            for p in state["players"]
        )
        prev_level = level
        if slice_amount <= 0:
            continue

        eligible = [p for p in contenders if p["total_bet_in_hand"] >= level]
        if not eligible:
            continue

        best_rank = max(evaluations[p["seat"]][0] for p in eligible)
        slice_winners = [
            p for p in eligible if evaluations[p["seat"]][0] == best_rank
        ]

        share, remainder = divmod(slice_amount, len(slice_winners))
        # Official poker odd-chip rule: earliest seat clockwise from dealer
        seats_clockwise = []
        cursor = state["dealer_seat"]
        for _ in range(len(state["players"])):
            nxt = _next_matching_seat(
                state,
                cursor,
                lambda cand: any(w["seat"] == cand["seat"] for w in slice_winners),
            )
            if nxt is None or nxt in seats_clockwise:
                break
            seats_clockwise.append(nxt)
            cursor = nxt

        for w in slice_winners:
            payouts[w["seat"]] = payouts.get(w["seat"], 0) + share
        for idx in range(remainder):
            odd_seat = seats_clockwise[idx % len(seats_clockwise)]
            payouts[odd_seat] = payouts.get(odd_seat, 0) + 1

    winners_summary: list[dict[str, Any]] = []
    for seat, amount in payouts.items():
        p = _player_by_seat(state, seat)
        if not p or amount <= 0:
            continue
        p["chips"] += amount
        _, hand_label, best_five = evaluations[seat]
        winners_summary.append(
            {
                "seat": seat,
                "name": p["name"],
                "amount": amount,
                "hand_name": hand_label,
                "best_cards": best_five,
            }
        )
        _append_log(state, f"{p['name']} wins {amount} with {hand_label}.")

    state["winners"] = winners_summary
    active_with_chips = sum(1 for p in state["players"] if p["chips"] > 0)
    if active_with_chips < 2:
        state["phase"] = "match_over"
    return state


def _deal_street_cards(state: dict[str, Any], count: int) -> None:
    if state["deck"]:
        state["deck"].pop()  # Burn card
    for _ in range(count):
        if state["deck"]:
            state["community_cards"].append(state["deck"].pop())


def _runout_to_showdown(state: dict[str, Any]) -> dict[str, Any]:
    while len(state["community_cards"]) < 5:
        needed = 3 if len(state["community_cards"]) == 0 else 1
        _deal_street_cards(state, needed)
    return _resolve_showdown(state)


def _advance_street(state: dict[str, Any]) -> dict[str, Any]:
    for p in state["players"]:
        p["bet_in_round"] = 0
        p["acted_this_round"] = False
        if _can_act(p):
            p["last_action"] = None

    state["current_bet"] = 0
    state["min_raise"] = state["big_blind"]

    phase = state["phase"]
    if phase == "preflop":
        state["phase"] = "flop"
        _deal_street_cards(state, 3)
        _append_log(state, f"Flop: {' '.join(state['community_cards'])}")
    elif phase == "flop":
        state["phase"] = "turn"
        _deal_street_cards(state, 1)
        _append_log(state, f"Turn: {state['community_cards'][-1]}")
    elif phase == "turn":
        state["phase"] = "river"
        _deal_street_cards(state, 1)
        _append_log(state, f"River: {state['community_cards'][-1]}")
    elif phase == "river":
        return _resolve_showdown(state)

    can_act_players = [p for p in state["players"] if _can_act(p)]
    if len(can_act_players) < 2:
        return _runout_to_showdown(state)

    state["turn_seat"] = _next_matching_seat(state, state["dealer_seat"], _can_act)
    return state


def get_legal_actions_for_player(
    state: dict[str, Any], player_id: str | None
) -> dict[str, Any] | None:
    """Compute legal betting options for player_id if it is currently their turn."""
    if state.get("phase") not in ("preflop", "flop", "turn", "river"):
        return None
    turn_player = _player_by_seat(state, state.get("turn_seat"))
    if not turn_player or turn_player["id"] != player_id:
        return None

    to_call = max(0, state["current_bet"] - turn_player["bet_in_round"])
    max_total_bet = turn_player["bet_in_round"] + turn_player["chips"]
    min_raise_to = min(max_total_bet, state["current_bet"] + state["min_raise"])
    can_raise = turn_player["chips"] > to_call

    return {
        "can_check": to_call == 0,
        "call_amount": min(to_call, turn_player["chips"]),
        "can_raise": can_raise,
        "min_raise_to": min_raise_to,
        "max_raise_to": max_total_bet,
        "current_bet": state["current_bet"],
    }


def apply_action(
    state: dict[str, Any],
    player_id: str,
    action: PokerAction,
    amount: int | None = None,
) -> dict[str, Any]:
    """Validate and apply a Poker betting action (fold, check, call, raise, all_in)."""
    if state.get("phase") not in ("preflop", "flop", "turn", "river"):
        raise ValueError("No active betting round in progress.")

    next_state = deepcopy(state)
    actor = _player_by_seat(next_state, next_state.get("turn_seat"))
    if not actor or actor["id"] != player_id:
        raise ValueError("It is not your turn.")

    current_bet = next_state["current_bet"]
    to_call = max(0, current_bet - actor["bet_in_round"])

    if action == "fold":
        actor["folded"] = True
        actor["acted_this_round"] = True
        actor["last_action"] = "Fold"
        _append_log(next_state, f"{actor['name']} folds.")

    elif action == "check":
        if to_call > 0:
            raise ValueError(f"Cannot check; {to_call} required to call.")
        actor["acted_this_round"] = True
        actor["last_action"] = "Check"
        _append_log(next_state, f"{actor['name']} checks.")

    elif action == "call":
        if to_call == 0:
            actor["acted_this_round"] = True
            actor["last_action"] = "Check"
            _append_log(next_state, f"{actor['name']} checks.")
        else:
            paid = _commit_chips(next_state, actor, to_call)
            actor["acted_this_round"] = True
            actor["last_action"] = "All-In" if actor["all_in"] else f"Call {paid}"
            _append_log(
                next_state,
                f"{actor['name']} {'goes all-in' if actor['all_in'] else 'calls'} ({paid}).",
            )

    elif action in ("raise", "all_in"):
        max_total = actor["bet_in_round"] + actor["chips"]
        if action == "all_in":
            target_bet = max_total
        else:
            if amount is None:
                raise ValueError("Raise requires a target bet amount.")
            target_bet = int(amount)

        if target_bet <= current_bet:
            raise ValueError(f"Raise must exceed current bet ({current_bet}).")
        if target_bet > max_total:
            raise ValueError("Insufficient chips for that raise.")

        min_legal_raise = current_bet + next_state["min_raise"]
        if target_bet < min_legal_raise and target_bet < max_total:
            raise ValueError(f"Minimum raise is to {min_legal_raise}.")

        needed = target_bet - actor["bet_in_round"]
        _commit_chips(next_state, actor, needed)
        raise_delta = target_bet - current_bet
        if raise_delta >= next_state["min_raise"]:
            next_state["min_raise"] = raise_delta
        next_state["current_bet"] = target_bet
        actor["acted_this_round"] = True
        actor["last_action"] = "All-In" if actor["all_in"] else f"Raise {target_bet}"

        # Re-open action for other players still able to act
        for other in next_state["players"]:
            if other["seat"] != actor["seat"] and _can_act(other):
                other["acted_this_round"] = False

        _append_log(
            next_state,
            f"{actor['name']} {'goes all-in to' if actor['all_in'] else 'raises to'} {target_bet}.",
        )
    else:
        raise ValueError(f"Unknown Poker action: {action}")

    # Check if everyone else folded
    in_pot_players = [p for p in next_state["players"] if _in_pot(p)]
    if len(in_pot_players) == 1:
        return _award_uncontested_pot(next_state)

    # Check if betting round is complete
    active_actors = [p for p in next_state["players"] if _can_act(p)]
    round_complete = all(
        p["acted_this_round"] and p["bet_in_round"] == next_state["current_bet"]
        for p in active_actors
    )

    if round_complete:
        if len(active_actors) < 2:
            return _runout_to_showdown(next_state)
        return _advance_street(next_state)

    next_turn = _next_matching_seat(next_state, actor["seat"], _can_act)
    if next_turn is None:
        return _runout_to_showdown(next_state)
    next_state["turn_seat"] = next_turn
    return next_state


def mask_state_for_viewer(
    game_state: dict[str, Any], viewer_player_id: str | None
) -> dict[str, Any]:
    """Return a privacy-safe Poker state: mask opponents' hole cards until Showdown."""
    masked = {
        key: deepcopy(value)
        for key, value in game_state.items()
        if key != "deck"
    }
    phase = masked.get("phase")
    is_showdown = phase == "showdown"

    for p in masked.get("players", []):
        cards = p.get("hole_cards", [])
        if not cards:
            continue
        if is_showdown and not p.get("folded"):
            continue
        if p.get("id") != viewer_player_id:
            p["hole_cards"] = ["??", "??"]

    masked["legal_actions"] = get_legal_actions_for_player(
        game_state, viewer_player_id
    )
    return masked
