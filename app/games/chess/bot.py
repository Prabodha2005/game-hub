"""Chess AI bot powered by Stockfish via python-chess, with a pure-Python fallback."""

from __future__ import annotations

import logging
import math
import os
import random
import shutil
from typing import Literal

import chess
import chess.engine

logger = logging.getLogger(__name__)

Difficulty = Literal["easy", "medium", "hard"]

STOCKFISH_PRESETS: dict[Difficulty, dict[str, float | int]] = {
    "easy": {"skill": 2, "depth": 2, "time": 0.12},
    "medium": {"skill": 10, "depth": 8, "time": 0.35},
    "hard": {"skill": 20, "depth": 15, "time": 0.75},
}

STOCKFISH_CANDIDATES = [
    "/usr/games/stockfish",
    "/usr/bin/stockfish",
    "/usr/local/bin/stockfish",
    "/opt/homebrew/bin/stockfish",
]

PIECE_VALUES: dict[int, int] = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 20000,
}

CENTER_SQUARES = {chess.D4, chess.E4, chess.D5, chess.E5}


def find_stockfish_binary() -> str | None:
    """Locate the native Stockfish executable if available on the system."""
    env_path = os.getenv("STOCKFISH_PATH")
    if env_path and os.path.isfile(env_path):
        return env_path

    which_path = shutil.which("stockfish")
    if which_path:
        return which_path

    for candidate in STOCKFISH_CANDIDATES:
        if os.path.isfile(candidate):
            return candidate

    return None


def _fallback_evaluate(board: chess.Board, bot_color: chess.Color) -> float:
    """Simple static material + center control evaluation for non-Stockfish fallback."""
    if board.is_checkmate():
        return -100000.0 if board.turn == bot_color else 100000.0
    if board.is_stalemate() or board.is_insufficient_material():
        return 0.0

    score = 0.0
    for sq, piece in board.piece_map().items():
        val = float(PIECE_VALUES.get(piece.piece_type, 0))
        if sq in CENTER_SQUARES:
            val += 18.0
        if piece.color == bot_color:
            score += val
        else:
            score -= val
    return score


def _fallback_alphabeta(
    board: chess.Board,
    depth: int,
    alpha: float,
    beta: float,
    maximizing: bool,
    bot_color: chess.Color,
) -> float:
    """Lightweight 2-ply alpha-beta fallback when Stockfish binary is unavailable."""
    if depth == 0 or board.is_game_over():
        return _fallback_evaluate(board, bot_color)

    moves = sorted(
        board.legal_moves,
        key=lambda m: (board.is_capture(m), m.promotion is not None),
        reverse=True,
    )

    if maximizing:
        best = -math.inf
        for move in moves:
            board.push(move)
            val = _fallback_alphabeta(board, depth - 1, alpha, beta, False, bot_color)
            board.pop()
            if val > best:
                best = val
            if best > alpha:
                alpha = best
            if beta <= alpha:
                break
        return best

    best = math.inf
    for move in moves:
        board.push(move)
        val = _fallback_alphabeta(board, depth - 1, alpha, beta, True, bot_color)
        board.pop()
        if val < best:
            best = val
        if best < beta:
            beta = best
        if beta <= alpha:
            break
    return best


def _choose_fallback_move(board: chess.Board, difficulty: Difficulty) -> str:
    """Select a move in pure Python when Stockfish is not installed locally."""
    bot_color = board.turn
    depth = 1 if difficulty == "easy" else 2
    legal_moves = list(board.legal_moves)
    if not legal_moves:
        raise ValueError("No legal moves available.")

    if difficulty == "easy" and random.random() < 0.25:
        return random.choice(legal_moves).uci()

    best_score = -math.inf
    best_moves: list[chess.Move] = []
    for move in legal_moves:
        board.push(move)
        score = _fallback_alphabeta(board, depth - 1, -math.inf, math.inf, False, bot_color)
        board.pop()
        if score > best_score:
            best_score = score
            best_moves = [move]
        elif abs(score - best_score) < 1e-6:
            best_moves.append(move)

    return random.choice(best_moves).uci()


def choose_best_move(fen: str, difficulty: Difficulty = "medium") -> str:
    """Choose the best UCI move for the current FEN using Stockfish (or pure-Python fallback)."""
    board = chess.Board(fen)
    if board.is_game_over():
        raise ValueError("Cannot select bot move: game is already over.")

    preset = STOCKFISH_PRESETS.get(difficulty, STOCKFISH_PRESETS["medium"])
    stockfish_path = find_stockfish_binary()

    if stockfish_path:
        try:
            with chess.engine.SimpleEngine.popen_uci(stockfish_path) as engine:
                try:
                    engine.configure({"Skill Level": int(preset["skill"])})
                except chess.engine.EngineError:
                    pass

                result = engine.play(
                    board,
                    chess.engine.Limit(
                        depth=int(preset["depth"]),
                        time=float(preset["time"]),
                    ),
                )
                if result.move is not None:
                    return result.move.uci()
        except Exception as exc:
            logger.warning(
                "Stockfish execution failed (%s); falling back to Python search: %s",
                stockfish_path,
                exc,
            )
    else:
        logger.warning("Stockfish binary not found; using pure-Python fallback AI.")

    return _choose_fallback_move(board, difficulty)
