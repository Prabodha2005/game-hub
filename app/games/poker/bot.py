"""Texas Hold'em Poker AI Bot using hand strength, draw potential, and pot-odds heuristics."""

from __future__ import annotations

from collections import Counter
import random
from typing import Any, Literal

from app.games.poker.engine import (
    RANK_VALUES,
    evaluate_best_hand,
    get_legal_actions_for_player,
)

Difficulty = Literal["easy", "medium", "hard"]


def _preflop_strength(hole_cards: list[str]) -> float:
    """Estimate pre-flop hand strength in [0.0, 1.0] from two hole cards."""
    if len(hole_cards) < 2:
        return 0.2

    r1 = RANK_VALUES[hole_cards[0][0]]
    r2 = RANK_VALUES[hole_cards[1][0]]
    high, low = max(r1, r2), min(r1, r2)
    suited = hole_cards[0][1] == hole_cards[1][1]
    gap = high - low

    # Base value from high card & pair bonus
    if high == low:
        score = 0.52 + (high - 2) * (0.46 / 12.0)
        return min(0.99, score)

    score = ((high + low) / 28.0) * 0.62
    if suited:
        score += 0.08
    if gap == 1:
        score += 0.06
    elif gap == 2:
        score += 0.03
    elif gap >= 5:
        score -= 0.07

    if high >= 12 and low >= 10:
        score += 0.14

    return max(0.05, min(0.92, score))


def _postflop_strength(hole_cards: list[str], community_cards: list[str]) -> float:
    """Estimate post-flop hand strength + draw potential in [0.0, 1.0]."""
    all_cards = hole_cards + community_cards
    rank_tuple, _label, _best = evaluate_best_hand(all_cards)
    category = rank_tuple[0]

    base_by_category = {
        0: 0.16,  # High Card
        1: 0.42,  # One Pair
        2: 0.64,  # Two Pair
        3: 0.76,  # Trips
        4: 0.84,  # Straight
        5: 0.88,  # Flush
        6: 0.94,  # Full House
        7: 0.98,  # Quads
        8: 1.00,  # Straight Flush
    }
    score = base_by_category.get(category, 0.2)

    # Kicker/top-pair refinement for One Pair / High Card
    if category == 1:
        pair_rank = rank_tuple[1]
        board_max = max((RANK_VALUES[c[0]] for c in community_cards), default=10)
        if pair_rank >= board_max:
            score += 0.12
        elif pair_rank <= 6:
            score -= 0.07

    # Draw bonuses on Flop / Turn
    if len(community_cards) in (3, 4):
        suit_counts = Counter(c[1] for c in all_cards)
        if max(suit_counts.values()) == 4:
            score += 0.15  # Flush draw

        uniq = sorted({RANK_VALUES[c[0]] for c in all_cards})
        for idx in range(len(uniq) - 3):
            if uniq[idx + 3] - uniq[idx] == 3:
                score += 0.11  # Open-ended straight draw
                break

    return max(0.05, min(0.99, score))


def choose_bot_action(
    state: dict[str, Any],
    bot_player: dict[str, Any],
    difficulty: Difficulty = "medium",
) -> tuple[str, int | None]:
    """Return (action, amount) for the given bot player based on board & pot odds."""
    legal = get_legal_actions_for_player(state, bot_player["id"])
    if not legal:
        raise ValueError("Bot has no legal actions on current state.")

    hole = bot_player.get("hole_cards", [])
    community = state.get("community_cards", [])
    pot = max(1, state.get("pot", 1))
    call_amount = legal["call_amount"]
    can_check = legal["can_check"]
    can_raise = legal["can_raise"]
    min_raise_to = legal["min_raise_to"]
    max_raise_to = legal["max_raise_to"]

    strength = (
        _preflop_strength(hole)
        if not community
        else _postflop_strength(hole, community)
    )

    # Small personality variance
    jitter = {"easy": 0.14, "medium": 0.07, "hard": 0.03}.get(difficulty, 0.07)
    perceived = max(0.0, min(1.0, strength + random.uniform(-jitter, jitter)))

    pot_odds = call_amount / float(pot + call_amount) if call_amount > 0 else 0.0

    # Facing no bet -> Check or value bet / semi-bluff
    if can_check:
        raise_threshold = {"easy": 0.72, "medium": 0.62, "hard": 0.56}.get(difficulty, 0.62)
        bluff_chance = {"easy": 0.14, "medium": 0.09, "hard": 0.12}.get(difficulty, 0.10)

        if can_raise and (perceived >= raise_threshold or random.random() < bluff_chance):
            sizing_mult = 0.5 if perceived < 0.78 else 0.75
            desired = legal["current_bet"] + max(state["big_blind"], int(pot * sizing_mult))
            target = max(min_raise_to, min(max_raise_to, desired))
            if target >= max_raise_to:
                return "all_in", None
            return "raise", target
        return "check", None

    # Facing a bet -> Fold, Call, or Raise
    fold_margin = {"easy": -0.05, "medium": 0.05, "hard": 0.08}.get(difficulty, 0.05)
    raise_bar = {"easy": 0.84, "medium": 0.76, "hard": 0.72}.get(difficulty, 0.76)

    if can_raise and perceived >= raise_bar and random.random() < 0.7:
        desired = legal["current_bet"] + max(state["big_blind"], int(pot * 0.75))
        target = max(min_raise_to, min(max_raise_to, desired))
        if target >= max_raise_to:
            return "all_in", None
        return "raise", target

    # Call if hand strength clears pot odds threshold (or small blind-level call)
    if perceived >= pot_odds + fold_margin or (
        call_amount <= state["big_blind"] and perceived >= 0.25
    ):
        return "call", None

    return "fold", None
