"""Full FIDE Chess engine backed by python-chess with FEN state, SAN history, and draw detection."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal

import chess

Color = Literal["white", "black"]

PROMOTION_MAP: dict[str, int] = {
    "q": chess.QUEEN,
    "r": chess.ROOK,
    "b": chess.BISHOP,
    "n": chess.KNIGHT,
}

TERMINATION_REASONS: dict[chess.Termination, str] = {
    chess.Termination.CHECKMATE: "Checkmate",
    chess.Termination.STALEMATE: "Draw by stalemate",
    chess.Termination.INSUFFICIENT_MATERIAL: "Draw by insufficient material",
    chess.Termination.SEVENTYFIVE_MOVES: "Draw by 75-move rule",
    chess.Termination.FIVEFOLD_REPETITION: "Draw by fivefold repetition",
    chess.Termination.FIFTY_MOVES: "Draw by 50-move rule",
    chess.Termination.THREEFOLD_REPETITION: "Draw by threefold repetition",
}


def _board_to_matrix(board: chess.Board) -> list[list[str]]:
    """Convert a chess.Board into an 8x8 matrix ordered rank 8->1 (top->bottom), file a->h."""
    matrix: list[list[str]] = []
    for r in range(8):
        row: list[str] = []
        rank_idx = 7 - r
        for file_idx in range(8):
            piece = board.piece_at(chess.square(file_idx, rank_idx))
            row.append(piece.symbol() if piece else "")
        matrix.append(row)
    return matrix


def _serialize_legal_moves(board: chess.Board) -> list[dict[str, Any]]:
    """Serialize all legal moves for client highlighting and promotion detection."""
    moves: list[dict[str, Any]] = []
    for move in board.legal_moves:
        moves.append(
            {
                "from": chess.square_name(move.from_square),
                "to": chess.square_name(move.to_square),
                "uci": move.uci(),
                "promotion": chess.piece_symbol(move.promotion)
                if move.promotion
                else None,
                "capture": board.is_capture(move),
                "castling": board.is_castling(move),
            }
        )
    return moves


def _build_state_from_board(
    board: chess.Board,
    move_history: list[dict[str, Any]],
    captured_pieces: dict[str, list[str]],
    last_move: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a complete JSON-serializable state snapshot from a chess.Board."""
    turn: Color = "white" if board.turn == chess.WHITE else "black"
    in_check = board.is_check()
    king_sq = board.king(board.turn)
    check_square = (
        chess.square_name(king_sq) if (in_check and king_sq is not None) else None
    )

    outcome = board.outcome(claim_draw=True)
    winner: str | None = None
    win_reason: str | None = None

    if outcome is not None:
        if outcome.winner is None:
            winner = "draw"
        elif outcome.winner == chess.WHITE:
            winner = "white"
        else:
            winner = "black"
        win_reason = TERMINATION_REASONS.get(
            outcome.termination, "Game over"
        )

    return {
        "fen": board.fen(),
        "board": _board_to_matrix(board),
        "turn": turn,
        "in_check": in_check,
        "check_square": check_square,
        "winner": winner,
        "win_reason": win_reason,
        "move_count": len(move_history),
        "captured_pieces": captured_pieces,
        "last_move": last_move,
        "move_history": move_history,
        "legal_moves": [] if winner is not None else _serialize_legal_moves(board),
    }


def create_initial_state() -> dict[str, Any]:
    """Create a fresh starting Chess game state."""
    board = chess.Board()
    return _build_state_from_board(
        board=board,
        move_history=[],
        captured_pieces={"white": [], "black": []},
        last_move=None,
    )


def _apply_chess_move_obj(
    state: dict[str, Any], move: chess.Move
) -> dict[str, Any]:
    """Validate and apply a python-chess Move object onto a copy of state."""
    if state.get("winner") is not None:
        raise ValueError("Game has already finished.")

    board = chess.Board(state["fen"])
    if move not in board.legal_moves:
        raise ValueError("Illegal chess move.")

    acting_color: Color = "white" if board.turn == chess.WHITE else "black"
    fullmove_num = board.fullmove_number

    san = board.san(move)
    is_capture = board.is_capture(move)
    is_castling = board.is_castling(move)

    captured_symbol: str | None = None
    if is_capture:
        if board.is_en_passant(move):
            captured_symbol = "p" if acting_color == "white" else "P"
        else:
            target_piece = board.piece_at(move.to_square)
            if target_piece is not None:
                captured_symbol = target_piece.symbol()

    board.push(move)

    move_history = deepcopy(state.get("move_history", []))
    move_history.append(
        {
            "player": acting_color,
            "san": san,
            "uci": move.uci(),
            "move_number": fullmove_num,
            "capture": is_capture,
            "castling": is_castling,
        }
    )

    captured_pieces = deepcopy(
        state.get("captured_pieces", {"white": [], "black": []})
    )
    if captured_symbol:
        captured_pieces[acting_color].append(captured_symbol)

    last_move = {
        "from": chess.square_name(move.from_square),
        "to": chess.square_name(move.to_square),
        "uci": move.uci(),
        "san": san,
        "capture": is_capture,
        "castling": is_castling,
    }

    return _build_state_from_board(
        board=board,
        move_history=move_history,
        captured_pieces=captured_pieces,
        last_move=last_move,
    )


def apply_move(
    state: dict[str, Any],
    from_sq: str | None = None,
    to_sq: str | None = None,
    promotion: str | None = None,
    uci: str | None = None,
) -> dict[str, Any]:
    """Parse and apply a chess move specified either by (from, to, promotion) or UCI string."""
    board = chess.Board(state["fen"])

    if uci:
        try:
            move = chess.Move.from_uci(uci.strip().lower())
        except ValueError as exc:
            raise ValueError("Invalid UCI move format.") from exc
        return _apply_chess_move_obj(state, move)

    if not from_sq or not to_sq:
        raise ValueError("Move must specify 'from' and 'to' squares.")

    try:
        from_idx = chess.parse_square(from_sq.strip().lower())
        to_idx = chess.parse_square(to_sq.strip().lower())
    except ValueError as exc:
        raise ValueError("Invalid square coordinates.") from exc

    promo_piece: int | None = None
    if promotion:
        promo_key = promotion.strip().lower()
        if promo_key not in PROMOTION_MAP:
            raise ValueError("Invalid promotion piece. Choose q, r, b, or n.")
        promo_piece = PROMOTION_MAP[promo_key]
    else:
        # Default pawn promotion to Queen if pawn reaches the back rank and no choice supplied
        moving_piece = board.piece_at(from_idx)
        to_rank = chess.square_rank(to_idx)
        if (
            moving_piece
            and moving_piece.piece_type == chess.PAWN
            and to_rank in (0, 7)
        ):
            promo_piece = chess.QUEEN

    move = chess.Move(from_idx, to_idx, promotion=promo_piece)
    return _apply_chess_move_obj(state, move)
