"""AI bot for 304 bidding, hidden Trump selection, Trump reveal, and partnership trick play."""

from __future__ import annotations

from collections import defaultdict
import random
from typing import Any

from app.games.three_oh_four.engine import (
    MAX_BID,
    MIN_BID,
    TRICK_STRENGTH,
    can_reveal_trump,
    card_points,
    card_rank,
    card_suit,
    get_legal_cards,
)


def choose_bid(
    state: dict[str, Any],
    bot_player: dict[str, Any],
    difficulty: str = "medium",
) -> tuple[str, int | None]:
    """Return ('bid', amount) or ('pass', None) based on initial 4-card hand strength."""
    hand = list(bot_player.get("hand", []))
    by_suit: dict[str, list[str]] = defaultdict(list)
    for c in hand:
        by_suit[card_suit(c)].append(c)

    best_suit_score = 0
    for cards in by_suit.values():
        suit_pts = sum(card_points(c) for c in cards)
        has_j = any(card_rank(c) == "J" for c in cards)
        has_9 = any(card_rank(c) == "9" for c in cards)
        bonus = (18 if has_j else 0) + (12 if has_9 else 0) + len(cards) * 20
        best_suit_score = max(best_suit_score, suit_pts + bonus)

    max_willing = 150 + int(best_suit_score * 0.65)
    if difficulty == "easy":
        max_willing += random.randint(-15, 15)
    max_willing = min(240, max_willing)

    cur_high = state.get("highest_bid")
    next_bid = MIN_BID if cur_high is None else cur_high + 10
    if cur_high is not None and next_bid > MAX_BID:
        next_bid = cur_high + 1

    # Always let somebody open at 160 if nobody has bid and hand has at least a J/9 or 20+ pts
    if cur_high is None and (best_suit_score >= 45 or random.random() < 0.35):
        return ("bid", MIN_BID)

    if cur_high is not None and next_bid <= max_willing and next_bid <= MAX_BID:
        # Don't overbid partner unnecessarily unless hand is huge
        partner_seat = (bot_player["seat"] + 2) % 4
        if state.get("highest_bidder_seat") == partner_seat and max_willing < cur_high + 25:
            return ("pass", None)
        return ("bid", next_bid)

    return ("pass", None)


def choose_hidden_trump(bot_player: dict[str, Any]) -> str:
    """Select one card from the initial 4-card hand to bury as Hidden Trump."""
    hand = list(bot_player.get("hand", []))
    by_suit: dict[str, list[str]] = defaultdict(list)
    for c in hand:
        by_suit[card_suit(c)].append(c)

    def suit_value(cards: list[str]) -> tuple[int, int]:
        return (len(cards), sum(TRICK_STRENGTH[card_rank(c)] for c in cards))

    best_suit = max(by_suit.keys(), key=lambda s: suit_value(by_suit[s]))
    # Bury the weakest card of the best suit (or lowest-point card in it) to keep J/9 available
    candidates = sorted(by_suit[best_suit], key=lambda c: TRICK_STRENGTH[card_rank(c)])
    return candidates[0]


def _card_power(card: str, led_suit: str, trump_suit: str | None, trump_revealed: bool) -> tuple[int, int]:
    s = card_suit(card)
    r = card_rank(card)
    if trump_revealed and trump_suit and s == trump_suit:
        return (2, TRICK_STRENGTH[r])
    if s == led_suit:
        return (1, TRICK_STRENGTH[r])
    return (0, 0)


def should_bot_reveal_trump(state: dict[str, Any], bot_player: dict[str, Any], difficulty: str) -> bool:
    """Decide whether bot reveals hidden Trump when void in the led suit."""
    if not can_reveal_trump(state, bot_player["id"]):
        return False
    if difficulty == "easy":
        return random.random() < 0.6

    trick = state.get("current_trick", [])
    led_suit = card_suit(trick[0]["card"])
    cur_winner = max(trick, key=lambda t: _card_power(t["card"], led_suit, None, False))
    partner_seat = (bot_player["seat"] + 2) % 4
    trick_pts = sum(card_points(t["card"]) for t in trick)

    # Don't reveal if partner is safely winning unless the trick is huge or we hold no other choice
    if cur_winner["seat"] == partner_seat and len(trick) == 3:
        return False
    if cur_winner["seat"] == partner_seat and trick_pts < 20:
        return False
    return True


def choose_card(
    state: dict[str, Any],
    bot_player: dict[str, Any],
    difficulty: str = "medium",
) -> str:
    """Choose a legal 304 card considering Trump status, partner winning, and point protection."""
    legal = get_legal_cards(state, bot_player["id"])
    if not legal:
        raise ValueError("No legal 304 cards available.")
    if len(legal) == 1 or difficulty == "easy":
        return random.choice(legal)

    trick = state.get("current_trick", [])
    trump_suit = state.get("trump_suit")
    trump_revealed = bool(state.get("trump_revealed"))
    partner_seat = (bot_player["seat"] + 2) % 4

    if not trick:
        # Lead highest trump or non-trump ace/J, or cheap card if defending
        non_trumps = [c for c in legal if not (trump_revealed and card_suit(c) == trump_suit)]
        pool = non_trumps or legal
        masters = [c for c in pool if card_rank(c) == "J"]
        if masters:
            return masters[0]
        return min(pool, key=lambda c: (card_points(c), TRICK_STRENGTH[card_rank(c)]))

    led_suit = card_suit(trick[0]["card"])
    cur_winner = max(
        trick,
        key=lambda t: _card_power(t["card"], led_suit, trump_suit, trump_revealed),
    )
    cur_power = _card_power(cur_winner["card"], led_suit, trump_suit, trump_revealed)
    partner_winning = cur_winner["seat"] == partner_seat

    winners = [
        c for c in legal
        if _card_power(c, led_suit, trump_suit, trump_revealed) > cur_power
    ]

    if partner_winning and len(trick) >= 2:
        # Feed points safely (10 / A) to winning partner, or play lowest non-trump
        non_trumps = [c for c in legal if not (trump_revealed and card_suit(c) == trump_suit)] or legal
        if len(trick) == 3:
            return max(non_trumps, key=lambda c: card_points(c))
        return min(non_trumps, key=lambda c: (card_points(c), TRICK_STRENGTH[card_rank(c)]))

    if winners:
        return min(winners, key=lambda c: TRICK_STRENGTH[card_rank(c)])

    # Cannot win -> dump fewest points
    return min(legal, key=lambda c: (card_points(c), TRICK_STRENGTH[card_rank(c)]))
