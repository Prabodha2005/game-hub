"""Tic-Tac-Toe AI bot supporting Casual and Unbeatable (Alpha-Beta Minimax) modes."""

from __future__ import annotations

import math
import random
from typing import Literal

from app.games.tictactoe.engine import check_winner

TicTacToeDifficulty = Literal["casual", "unbeatable", "easy", "medium", "hard"]


def _minimax(
    board: list[str | None],
    depth: int,
    is_maximizing: bool,
    alpha: float,
    beta: float,
    bot_symbol: str,
    opp_symbol: str,
) -> float:
    winner, _ = check_winner(board)
    if winner == bot_symbol:
        return 10.0 - depth
    if winner == opp_symbol:
        return depth - 10.0
    if all(cell is not None for cell in board):
        return 0.0

    if is_maximizing:
        best = -math.inf
        for idx in range(9):
            if board[idx] is None:
                board[idx] = bot_symbol
                score = _minimax(board, depth + 1, False, alpha, beta, bot_symbol, opp_symbol)
                board[idx] = None
                if score > best:
                    best = score
                alpha = max(alpha, best)
                if beta <= alpha:
                    break
        return best

    best = math.inf
    for idx in range(9):
        if board[idx] is None:
            board[idx] = opp_symbol
            score = _minimax(board, depth + 1, True, alpha, beta, bot_symbol, opp_symbol)
            board[idx] = None
            if score < best:
                best = score
            beta = min(beta, best)
            if beta <= alpha:
                break
    return best


def _find_immediate_win(board: list[str | None], symbol: str) -> int | None:
    for idx in range(9):
        if board[idx] is None:
            board[idx] = symbol
            winner, _ = check_winner(board)
            board[idx] = None
            if winner == symbol:
                return idx
    return None


def choose_best_move(
    board: list[str | None],
    bot_symbol: str = "o",
    difficulty: str = "unbeatable",
) -> int:
    """Select a move index (0..8) according to Casual or Unbeatable difficulty."""
    legal = [idx for idx, val in enumerate(board) if val is None]
    if not legal:
        raise ValueError("No legal squares remain.")

    opp_symbol = "x" if bot_symbol == "o" else "o"
    normalized = (difficulty or "unbeatable").lower()

    if normalized in ("casual", "easy", "medium"):
        # Take obvious win most of the time, occasionally block, otherwise play naturally
        win_cell = _find_immediate_win(board, bot_symbol)
        if win_cell is not None and random.random() < 0.75:
            return win_cell
        block_cell = _find_immediate_win(board, opp_symbol)
        if block_cell is not None and random.random() < 0.55:
            return block_cell
        return random.choice(legal)

    # Unbeatable Alpha-Beta Minimax
    work = list(board)
    if len(legal) == 9:
        return random.choice([0, 2, 4, 6, 8])

    best_score = -math.inf
    best_moves: list[int] = []
    for idx in legal:
        work[idx] = bot_symbol
        score = _minimax(work, 0, False, -math.inf, math.inf, bot_symbol, opp_symbol)
        work[idx] = None
        if score > best_score:
            best_score = score
            best_moves = [idx]
        elif score == best_score:
            best_moves.append(idx)

    return random.choice(best_moves)
