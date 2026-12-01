"""Full 8x8 Checkers (Dam) game engine with mandatory captures, multi-jumps, king promotion, and draw detection."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal

Color = Literal["red", "black"]
Board = list[list[str]]
Coord = tuple[int, int]


def create_initial_board() -> Board:
    """Create the standard 8x8 starting Checkers board."""
    board: Board = [["" for _ in range(8)] for _ in range(8)]
    for r in range(8):
        for c in range(8):
            if (r + c) % 2 == 1:
                if r < 3:
                    board[r][c] = "b"
                elif r > 4:
                    board[r][c] = "r"
    return board


def piece_color(piece: str) -> Color | None:
    """Return 'red' or 'black' for a piece code, or None for an empty square."""
    if piece in ("r", "R"):
        return "red"
    if piece in ("b", "B"):
        return "black"
    return None


def is_king(piece: str) -> bool:
    """Return True if the piece is a King."""
    return piece in ("R", "B")


def opponent_color(color: Color) -> Color:
    """Return the opposing player color."""
    return "black" if color == "red" else "red"


def move_directions(piece: str) -> list[tuple[int, int]]:
    """Return valid diagonal step deltas for a piece."""
    if piece == "r":
        return [(-1, -1), (-1, 1)]
    if piece == "b":
        return [(1, -1), (1, 1)]
    if piece in ("R", "B"):
        return [(-1, -1), (-1, 1), (1, -1), (1, 1)]
    return []


def board_hash(board: Board, turn: Color) -> str:
    """Create a compact hash key for threefold repetition detection."""
    rows = "/".join("".join(cell if cell else "." for cell in row) for row in board)
    return f"{turn}:{rows}"


def create_initial_state() -> dict[str, Any]:
    """Create a fresh Checkers game state dictionary."""
    board = create_initial_board()
    turn: Color = "red"
    state: dict[str, Any] = {
        "board": board,
        "turn": turn,
        "forced_piece": None,
        "winner": None,  # "red" | "black" | "draw" | None
        "win_reason": None,
        "move_count": 0,
        "no_progress_plies": 0,
        "captured_count": {"red": 0, "black": 0},
        "last_move": None,
        "move_history": [],
        "position_counts": {board_hash(board, turn): 1},
    }
    state["legal_moves"] = get_legal_step_moves(state)
    state["must_capture"] = any(m["captured"] is not None for m in state["legal_moves"])
    return state


def _piece_captures(board: Board, r: int, c: int) -> list[dict[str, Any]]:
    """Return all single-hop capture moves available for the piece at (r, c)."""
    piece = board[r][c]
    color = piece_color(piece)
    if color is None:
        return []

    captures: list[dict[str, Any]] = []
    for dr, dc in move_directions(piece):
        mid_r, mid_c = r + dr, c + dc
        to_r, to_c = r + 2 * dr, c + 2 * dc
        if 0 <= to_r < 8 and 0 <= to_c < 8:
            mid_piece = board[mid_r][mid_c]
            if (
                mid_piece
                and piece_color(mid_piece) != color
                and board[to_r][to_c] == ""
            ):
                captures.append(
                    {
                        "from": [r, c],
                        "to": [to_r, to_c],
                        "captured": [mid_r, mid_c],
                    }
                )
    return captures


def _piece_simple_moves(board: Board, r: int, c: int) -> list[dict[str, Any]]:
    """Return all non-capturing diagonal step moves for the piece at (r, c)."""
    piece = board[r][c]
    if not piece:
        return []

    moves: list[dict[str, Any]] = []
    for dr, dc in move_directions(piece):
        to_r, to_c = r + dr, c + dc
        if 0 <= to_r < 8 and 0 <= to_c < 8 and board[to_r][to_c] == "":
            moves.append(
                {
                    "from": [r, c],
                    "to": [to_r, to_c],
                    "captured": None,
                }
            )
    return moves


def get_legal_step_moves(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all legal single-step moves from the current state."""
    if state.get("winner") is not None:
        return []

    board: Board = state["board"]
    turn: Color = state["turn"]
    forced = state.get("forced_piece")

    if forced is not None:
        fr, fc = forced
        if piece_color(board[fr][fc]) != turn:
            return []
        return _piece_captures(board, fr, fc)

    captures: list[dict[str, Any]] = []
    simple_moves: list[dict[str, Any]] = []

    for r in range(8):
        for c in range(8):
            if piece_color(board[r][c]) == turn:
                piece_caps = _piece_captures(board, r, c)
                if piece_caps:
                    captures.extend(piece_caps)
                elif not captures:
                    simple_moves.extend(_piece_simple_moves(board, r, c))

    return captures if captures else simple_moves


def _maybe_promote(piece: str, row: int) -> tuple[str, bool]:
    """Promote a regular piece reaching the opposite back rank."""
    if piece == "r" and row == 0:
        return "R", True
    if piece == "b" and row == 7:
        return "B", True
    return piece, False


def _count_pieces(board: Board, color: Color) -> int:
    """Count total remaining pieces for the specified color."""
    return sum(
        1
        for r in range(8)
        for c in range(8)
        if piece_color(board[r][c]) == color
    )


def _format_coord(coord: list[int] | Coord) -> str:
    """Format [row, col] as algebraic square notation (e.g. a1..h8)."""
    r, c = coord
    col_letter = chr(ord("a") + c)
    row_number = 8 - r
    return f"{col_letter}{row_number}"


def _finalize_turn(
    state: dict[str, Any],
    acting_color: Color,
    was_capture: bool,
    was_regular_move: bool,
    path: list[list[int]],
) -> None:
    """Advance turn, update draw counters, and check win/draw conditions."""
    next_turn = opponent_color(acting_color)
    state["turn"] = next_turn
    state["forced_piece"] = None
    state["move_count"] += 1

    if was_capture or was_regular_move:
        state["no_progress_plies"] = 0
    else:
        state["no_progress_plies"] += 1

    notation_sep = "x" if was_capture else "-"
    notation = notation_sep.join(_format_coord(pt) for pt in path)
    history = state.setdefault("move_history", [])
    history.append({"player": acting_color, "notation": notation, "path": path})
    if len(history) > 100:
        del history[:-100]

    board = state["board"]
    counts: dict[str, int] = state.setdefault("position_counts", {})
    key = board_hash(board, next_turn)
    counts[key] = counts.get(key, 0) + 1

    next_moves = get_legal_step_moves(state)
    state["legal_moves"] = next_moves
    state["must_capture"] = any(m["captured"] is not None for m in next_moves)

    if _count_pieces(board, next_turn) == 0:
        state["winner"] = acting_color
        state["win_reason"] = "All opponent pieces captured"
        state["legal_moves"] = []
        state["must_capture"] = False
    elif not next_moves:
        state["winner"] = acting_color
        state["win_reason"] = "Opponent has no legal moves"
        state["legal_moves"] = []
        state["must_capture"] = False
    elif state["no_progress_plies"] >= 80:
        state["winner"] = "draw"
        state["win_reason"] = "Draw by 40-move rule without capture or pawn progress"
        state["legal_moves"] = []
        state["must_capture"] = False
    elif counts[key] >= 3:
        state["winner"] = "draw"
        state["win_reason"] = "Draw by threefold repetition"
        state["legal_moves"] = []
        state["must_capture"] = False


def apply_step_move(
    state: dict[str, Any],
    from_pos: list[int] | Coord,
    to_pos: list[int] | Coord,
) -> dict[str, Any]:
    """Validate and apply a single-step move or jump on a copy of the state."""
    if state.get("winner") is not None:
        raise ValueError("Game has already finished.")

    fr, fc = int(from_pos[0]), int(from_pos[1])
    tr, tc = int(to_pos[0]), int(to_pos[1])

    legal_moves = get_legal_step_moves(state)
    matched = next(
        (m for m in legal_moves if m["from"] == [fr, fc] and m["to"] == [tr, tc]),
        None,
    )
    if matched is None:
        if any(m["captured"] is not None for m in legal_moves):
            raise ValueError("Illegal move: a capture is mandatory.")
        raise ValueError("Illegal move.")

    next_state = deepcopy(state)
    board: Board = next_state["board"]
    acting_color: Color = next_state["turn"]
    piece = board[fr][fc]
    was_regular = not is_king(piece)
    captured = matched["captured"]

    board[fr][fc] = ""
    new_piece, promoted = _maybe_promote(piece, tr)
    board[tr][tc] = new_piece

    if captured is not None:
        cr, cc = captured
        board[cr][cc] = ""
        next_state["captured_count"][acting_color] += 1

        # Track multi-jump path in pending_path if mid-chain
        pending_path = next_state.get("pending_path")
        if pending_path:
            path = pending_path + [[tr, tc]]
        else:
            path = [[fr, fc], [tr, tc]]

        next_state["last_move"] = {"from": [fr, fc], "to": [tr, tc], "path": path}

        # Standard 8x8 rule: promotion ends the turn immediately
        follow_up_captures = [] if promoted else _piece_captures(board, tr, tc)
        if follow_up_captures:
            next_state["forced_piece"] = [tr, tc]
            next_state["pending_path"] = path
            next_state["legal_moves"] = follow_up_captures
            next_state["must_capture"] = True
            return next_state

        next_state.pop("pending_path", None)
        _finalize_turn(
            next_state,
            acting_color=acting_color,
            was_capture=True,
            was_regular_move=was_regular,
            path=path,
        )
        return next_state

    next_state.pop("pending_path", None)
    path = [[fr, fc], [tr, tc]]
    next_state["last_move"] = {"from": [fr, fc], "to": [tr, tc], "path": path}
    _finalize_turn(
        next_state,
        acting_color=acting_color,
        was_capture=False,
        was_regular_move=was_regular,
        path=path,
    )
    return next_state


def get_legal_turn_sequences(board: Board, turn: Color) -> list[list[Coord]]:
    """Return all complete legal turn sequences (including full multi-jumps) for AI search."""
    capture_sequences: list[list[Coord]] = []

    def _explore_captures(
        cur_board: Board, r: int, c: int, path: list[Coord]
    ) -> None:
        caps = _piece_captures(cur_board, r, c)
        if not caps:
            if len(path) > 1:
                capture_sequences.append(path)
            return

        for cap in caps:
            tr, tc = cap["to"]
            mr, mc = cap["captured"]
            cloned = [row[:] for row in cur_board]
            piece = cloned[r][c]
            cloned[r][c] = ""
            cloned[mr][mc] = ""
            promoted_piece, promoted = _maybe_promote(piece, tr)
            cloned[tr][tc] = promoted_piece
            new_path = path + [(tr, tc)]
            if promoted:
                capture_sequences.append(new_path)
            else:
                _explore_captures(cloned, tr, tc, new_path)

    for r in range(8):
        for c in range(8):
            if piece_color(board[r][c]) == turn:
                _explore_captures(board, r, c, [(r, c)])

    if capture_sequences:
        return capture_sequences

    simple_sequences: list[list[Coord]] = []
    for r in range(8):
        for c in range(8):
            if piece_color(board[r][c]) == turn:
                for move in _piece_simple_moves(board, r, c):
                    tr, tc = move["to"]
                    simple_sequences.append([(r, c), (tr, tc)])
    return simple_sequences


def apply_turn_sequence(
    state: dict[str, Any], sequence: list[Coord] | list[list[int]]
) -> dict[str, Any]:
    """Apply a complete turn sequence (one or more hops) to the game state."""
    if len(sequence) < 2:
        raise ValueError("Move sequence must contain at least start and end squares.")

    cur_state = state
    for idx in range(len(sequence) - 1):
        cur_state = apply_step_move(cur_state, sequence[idx], sequence[idx + 1])
    return cur_state
