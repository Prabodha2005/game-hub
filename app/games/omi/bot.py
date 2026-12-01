"""Omi AI Bot logic for smart Trump selection and partner-aware trick-taking play."""

from __future__ import annotations

from typing import Any

from app.games.omi.engine import (
    SUIT_CHAR_BY_NAME,
    SUIT_NAMES,
    SuitName,
    card_suit,
    card_value,
    get_legal_cards,
    team_of,
)


def choose_trump(hand_4_cards: list[str]) -> SuitName:
    """Select the strongest Trump suit from the initial 4 cards."""
    suit_scores: dict[str, float] = {s: 0.0 for s in ("s", "h", "c", "d")}
    high_bonuses = {14: 18.0, 13: 12.0, 12: 7.0, 11: 4.0}

    for card in hand_4_cards:
        suit = card_suit(card)
        val = card_value(card)
        suit_scores[suit] += 20.0 + float(val) + high_bonuses.get(val, 0.0)

    best_suit_char = max(suit_scores.items(), key=lambda kv: kv[1])[0]
    return SUIT_NAMES[best_suit_char]  # type: ignore[return-value]


def _current_winning_play(
    trick: list[dict[str, Any]], trump_char: str
) -> dict[str, Any]:
    """Identify the currently winning card play in an in-progress trick."""
    led_char = card_suit(trick[0]["card"])
    trump_plays = [p for p in trick if card_suit(p["card"]) == trump_char]
    if trump_plays:
        return max(trump_plays, key=lambda p: card_value(p["card"]))
    led_plays = [p for p in trick if card_suit(p["card"]) == led_char]
    return max(led_plays, key=lambda p: card_value(p["card"]))


def _beats_current(
    candidate: str, current_win_card: str, led_char: str, trump_char: str
) -> bool:
    """Return True if candidate beats current_win_card under Omi rules."""
    cand_suit = card_suit(candidate)
    win_suit = card_suit(current_win_card)

    if cand_suit == trump_char:
        if win_suit != trump_char:
            return True
        return card_value(candidate) > card_value(current_win_card)

    if win_suit == trump_char:
        return False

    if cand_suit == led_char and win_suit == led_char:
        return card_value(candidate) > card_value(current_win_card)

    return False


def choose_card(state: dict[str, Any], bot_player: dict[str, Any]) -> str:
    """Choose a tactical card play respecting follow-suit rules and partner state."""
    legal = get_legal_cards(state, bot_player["id"])
    if not legal:
        raise ValueError("Bot has no legal cards to play.")
    if len(legal) == 1:
        return legal[0]

    trump_char = SUIT_CHAR_BY_NAME[state["trump_suit"]]
    trick = state.get("current_trick", [])
    my_seat = bot_player["seat"]
    my_team = team_of(my_seat)

    # Leading a fresh trick
    if not trick:
        non_trumps = [c for c in legal if card_suit(c) != trump_char]
        # Lead high Aces / Kings in side suits first
        aces = [c for c in non_trumps if card_value(c) == 14]
        if aces:
            return aces[0]

        kings = [c for c in non_trumps if card_value(c) == 13]
        if kings:
            return kings[0]

        # If holding high trump Ace, lead it if we have >= 3 trumps
        trumps = [c for c in legal if card_suit(c) == trump_char]
        if len(trumps) >= 3:
            high_trump = max(trumps, key=card_value)
            if card_value(high_trump) >= 13:
                return high_trump

        # Otherwise lead lowest non-trump card (or lowest overall)
        pool = non_trumps if non_trumps else legal
        return min(pool, key=card_value)

    # Following in an ongoing trick
    led_char = card_suit(trick[0]["card"])
    current_winner = _current_winning_play(trick, trump_char)
    partner_winning = team_of(int(current_winner["seat"])) == my_team
    win_card = current_winner["card"]

    # If partner is already winning the trick, save high cards & trumps!
    if partner_winning:
        # Prefer discarding low non-trump cards when void, or lowest legal card
        non_trumps = [c for c in legal if card_suit(c) != trump_char]
        pool = non_trumps if non_trumps else legal
        return min(pool, key=card_value)

    # Opponent is currently winning -> check if we can win cleanly
    winning_candidates = [
        c for c in legal if _beats_current(c, win_card, led_char, trump_char)
    ]
    if winning_candidates:
        # Win as cheaply as possible (prefer led suit over spending trump if both exist)
        same_suit_wins = [c for c in winning_candidates if card_suit(c) == led_char]
        if same_suit_wins:
            return min(same_suit_wins, key=card_value)
        return min(winning_candidates, key=card_value)

    # Cannot beat opponent's card -> throw lowest non-trump card
    non_trumps = [c for c in legal if card_suit(c) != trump_char]
    pool = non_trumps if non_trumps else legal
    return min(pool, key=card_value)
