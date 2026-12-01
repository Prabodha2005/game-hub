"""Checkers (Dam) AI bot using Minimax with Alpha-Beta pruning."""

from __future__ import annotations

import math
import random
from typing import Literal

from app.games.checkers.engine import (
    Board,
    Color,
    Coord,
    _maybe_promote,
    get_legal_turn_sequences,
    opponent_color,
    piece_color,
)

Difficulty = Literal["easy", "medium", "hard"]

DIFFICULTY_DEPTH: dict[Difficulty, int] = {
    "easy": 2,
    "medium": 4,
    "hard": 6,
}

# Small positional bonus for center squares
CENTER_BONUS = (
    (0, 1, 0, 1, 0, 1, 0, 1),
    (1, 2, 3, 2, 3, 2, 3, 1),
    (0, 3, 4, 5, 4, 5, 3, 0),
    (1, 2, 5, 6, 5, 6, 2, 1),
    (1, 2, 6, 5, 6, 5, 2, 1),
    (0, 3, 5, 4, 5, 4, 3, 0),
    (1, 3, 2, 3, 2, 3, 2, 1),
    (1, 0, 1, 0, 1, 0, 1, 0),
)


def _simulate_sequence(board: Board, sequence: list[Coord]) -> Board:
    """Fast lightweight board clone & sequence execution for Minimax search."""
    cloned = [row[:] for row in board]
    for idx in range(len(sequence) - 1):
        fr, fc = sequence[idx]
        tr, tc = sequence[idx + 1]
        piece = cloned[fr][fc]
        cloned[fr][fc] = ""
        if abs(tr - fr) == 2:
            cloned[(fr + tr) // 2][(fc + tc) // 2] = ""
        new_piece, _ = _maybe_promote(piece, tr)
        cloned[tr][tc] = new_piece
    return cloned


def evaluate_board(board: Board, bot_color: Color) -> float:
    """Evaluate board position from bot_color's perspective."""
    score = 0.0
    bot_pieces = 0
    opp_pieces = 0

    for r in range(8):
        for c in range(8):
            piece = board[r][c]
            if not piece:
                continue

            color = piece_color(piece)
            sign = 1.0 if color == bot_color else -1.0
            if color == bot_color:
                bot_pieces += 1
            else:
                opp_pieces += 1

            if piece in ("R", "B"):
                # King value + strong center control
                val = 185.0 + CENTER_BONUS[r][c] * 2.0
            else:
                # Regular piece value + advancement + back-row defense
                advancement = (7 - r) if color == "red" else r
                back_row_bonus = 6.0 if (
                    (color == "red" and r == 7) or (color == "black" and r == 0)
                ) else 0.0
                val = 100.0 + advancement * 3.0 + CENTER_BONUS[r][c] + back_row_bonus

            score += sign * val

    if opp_pieces == 0:
        return 10000.0
    if bot_pieces == 0:
        return -10000.0

    return score


def _order_sequences(board: Board, sequences: list[list[Coord]]) -> list[list[Coord]]:
    """Order captures/promotions first to maximize alpha-beta pruning cutoffs."""

    def _priority(seq: list[Coord]) -> int:
        score = 0
        if abs(seq[1][0] - seq[0][0]) == 2:
            score += 100 + 20 * (len(seq) - 1)
        end_r = seq[-1][0]
        piece = board[seq[0][0]][seq[0][1]]
        if piece == "r" and end_r == 0 or piece == "b" and end_r == 7:
            score += 50
        return -score

    return sorted(sequences, key=_priority)


def _minimax(
    board: Board,
    depth: int,
    alpha: float,
    beta: float,
    maximizing: bool,
    current_turn: Color,
    bot_color: Color,
) -> float:
    """Minimax search with Alpha-Beta pruning."""
    sequences = get_legal_turn_sequences(board, current_turn)
    if not sequences:
        # Current player has no legal moves -> loses
        if current_turn == bot_color:
            return -10000.0 - depth
        return 10000.0 + depth

    if depth == 0:
        return evaluate_board(board, bot_color)

    ordered = _order_sequences(board, sequences)
    next_turn = opponent_color(current_turn)

    if maximizing:
        best = -math.inf
        for seq in ordered:
            next_board = _simulate_sequence(board, seq)
            val = _minimax(
                next_board, depth - 1, alpha, beta, False, next_turn, bot_color
            )
            if val > best:
                best = val
            if best > alpha:
                alpha = best
            if beta <= alpha:
                break
        return best

    best = math.inf
    for seq in ordered:
        next_board = _simulate_sequence(board, seq)
        val = _minimax(
            next_board, depth - 1, alpha, beta, True, next_turn, bot_color
        )
        if val < best:
            best = val
        if best < beta:
            beta = best
        if beta <= alpha:
            break
    return best


def choose_best_move(
    board: Board,
    bot_color: Color = "black",
    difficulty: Difficulty = "medium",
) -> list[Coord]:
    """Choose the best Checkers turn sequence for bot_color at the given difficulty."""
    sequences = get_legal_turn_sequences(board, bot_color)
    if not sequences:
        raise ValueError("No legal moves available for bot.")
    if len(sequences) == 1:
        return sequences[0]

    depth = DIFFICULTY_DEPTH.get(difficulty, 4)
    ordered = _order_sequences(board, sequences)
    next_turn = opponent_color(bot_color)

    scored_moves: list[tuple[float, list[Coord]]] = []
    alpha = -math.inf
    beta = math.inf

    for seq in ordered:
        next_board = _simulate_sequence(board, seq)
        val = _minimax(
            next_board,
            depth - 1,
            alpha,
            beta,
            False,
            next_turn,
            bot_color,
        )
        scored_moves.append((val, seq))
        if val > alpha:
            alpha = val

    max_score = max(score for score, _ in scored_moves)
    # On easy mode, allow slight imperfection among decent moves for variety
    tolerance = 15.0 if difficulty == "easy" else 0.001
    top_candidates = [
        seq for score, seq in scored_moves if score >= max_score - tolerance
    ]
    return random.choice(top_candidates)
