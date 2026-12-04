"""Strategic AI bot for 2-4 player UNO tables."""

from __future__ import annotations

from collections import Counter
import random
from typing import Any

from app.games.uno.engine import COLORS, is_card_playable, parse_card


def choose_best_color(hand: list[str]) -> str:
    """Pick the most common non-wild color in hand, defaulting evenly."""
    counts = Counter(parse_card(c)[0] for c in hand if parse_card(c)[0] in COLORS)
    if not counts:
        return random.choice(COLORS)
    top_count = counts.most_common(1)[0][1]
    best = [c for c, cnt in counts.items() if cnt == top_count]
    return random.choice(best)


def should_bot_call_uno(difficulty: str) -> bool:
    """Return True if bot remembers to call UNO when dropping to 1 card."""
    probs = {"easy": 0.45, "medium": 0.72, "hard": 0.92}
    return random.random() < probs.get(difficulty, 0.72)


def should_bot_catch_uno(difficulty: str) -> bool:
    """Return True if bot spots an unguarded 1-card opponent and penalizes +2."""
    probs = {"easy": 0.35, "medium": 0.65, "hard": 0.90}
    return random.random() < probs.get(difficulty, 0.65)


def choose_uno_move(
    state: dict[str, Any],
    bot_player: dict[str, Any],
    difficulty: str = "medium",
) -> tuple[str, dict[str, Any]]:
    """Return ('play'|'draw', payload) for a bot player's turn."""
    hand = list(bot_player.get("hand", []))
    legal = [c for c in hand if is_card_playable(state, c)]

    if not legal:
        return ("draw", {})

    if difficulty == "easy":
        card = random.choice(legal)
        color = choose_best_color([c for c in hand if c != card]) if card.startswith("wild:") else None
        return ("play", {"card": card, "chosen_color": color})

    # Medium / Hard heuristic:
    # 1. Check if the next player is low on cards (<= 2) -> prioritize draw2 / skip / draw4 / reverse
    players = state["players"]
    next_seat = (bot_player["seat"] + state.get("direction", 1)) % len(players)
    next_player = players[next_seat]
    threat = len(next_player.get("hand", [])) <= 2

    def score_card(card: str) -> tuple[int, int]:
        c_col, c_val = parse_card(card)
        if c_col == "wild":
            # Save wilds unless threatening or no colored card works
            if c_val == "draw4":
                return (3 if threat else -1, 0)
            return (-2, 0)
        if c_val in ("draw2", "skip", "reverse"):
            return (4 if threat else 2, 1)
        # Prefer playing colors we have many of, and higher digits to shed points
        same_color_cnt = sum(1 for hc in hand if parse_card(hc)[0] == c_col)
        num_val = int(c_val) if c_val.isdigit() else 5
        return (1, same_color_cnt * 10 + num_val)

    best_card = max(legal, key=score_card)
    remaining = [c for c in hand if c != best_card]
    chosen_color = choose_best_color(remaining) if best_card.startswith("wild:") else None
    return ("play", {"card": best_card, "chosen_color": chosen_color})
