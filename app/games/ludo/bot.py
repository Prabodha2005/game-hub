"""Smart AI bot for 2-4 player Ludo."""

from __future__ import annotations

import random
from typing import Any

from app.games.ludo.engine import (
    SAFE_TRACK_INDICES,
    compute_legal_tokens,
    get_global_track_index,
)


def choose_token_move(
    state: dict[str, Any],
    bot_player: dict[str, Any],
    dice_value: int,
    difficulty: str = "medium",
) -> int:
    """Choose which token index (0..3) to advance given the current dice roll."""
    tokens = bot_player["tokens"]
    legal = compute_legal_tokens(tokens, dice_value)
    if not legal:
        raise ValueError("No legal Ludo token moves available.")
    if len(legal) == 1 or difficulty == "easy":
        return random.choice(legal)

    players = state["players"]
    my_color = bot_player["color"]
    my_seat = bot_player["seat"]

    # Collect opponent global track indices to evaluate captures & danger
    opponent_positions: list[int] = []
    for opp in players:
        if opp["seat"] == my_seat:
            continue
        for opp_prog in opp["tokens"]:
            g = get_global_track_index(opp["color"], opp_prog)
            if g is not None:
                opponent_positions.append(g)

    def score_token(idx: int) -> float:
        cur_prog = tokens[idx]
        new_prog = 0 if cur_prog == -1 else cur_prog + dice_value
        score = float(new_prog) * 0.4

        # Exited yard on 6
        if cur_prog == -1:
            score += 85.0

        # Reached center finish triangle
        if new_prog == 56:
            score += 115.0

        # Entered private home stretch
        if cur_prog < 51 <= new_prog < 56:
            score += 65.0

        new_global = get_global_track_index(my_color, new_prog)
        cur_global = get_global_track_index(my_color, cur_prog)

        if new_global is not None:
            # Capture opponent!
            if new_global not in SAFE_TRACK_INDICES and new_global in opponent_positions:
                score += 135.0
            # Landed on a Star Safe Zone
            if new_global in SAFE_TRACK_INDICES:
                score += 48.0
            elif difficulty == "hard":
                # Risk penalty if opponents sit 1-6 squares behind new square
                behind_threats = sum(
                    1
                    for og in opponent_positions
                    if 1 <= ((new_global - og) % 52) <= 6
                )
                score -= behind_threats * 18.0

        if cur_global is not None and cur_global in SAFE_TRACK_INDICES and cur_global != new_global:
            # Slightly hesitant to leave a safe tile unless capturing or advancing safely
            score -= 10.0

        return score + random.uniform(-1.5, 1.5)

    return max(legal, key=score_token)
