"""Classic 3x3 Tic-Tac-Toe rules engine."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

WIN_LINES: tuple[tuple[int, int, int], ...] = (
    (0, 1, 2),  # Top row
    (3, 4, 5),  # Middle row
    (6, 7, 8),  # Bottom row
    (0, 3, 6),  # Left col
    (1, 4, 7),  # Middle col
    (2, 5, 8),  # Right col
    (0, 4, 8),  # Main diagonal
    (2, 4, 6),  # Anti-diagonal
)

CELL_COORDS: tuple[str, ...] = (
    "A1", "B1", "C1",
    "A2", "B2", "C2",
    "A3", "B3", "C3",
)


def create_initial_state() -> dict[str, Any]:
    """Return a fresh 3x3 Tic-Tac-Toe board state with X starting."""
    return {
        "board": [None] * 9,
        "turn": "x",
        "winner": None,
        "winning_line": None,
        "move_count": 0,
        "last_move": None,
        "moves": [],
        "status_text": "X to move",
    }


def check_winner(board: list[str | None]) -> tuple[str | None, list[int] | None]:
    """Check whether X or O has completed any winning 3-in-a-row line."""
    for a, b, c in WIN_LINES:
        mark = board[a]
        if mark is not None and mark == board[b] == board[c]:
            return mark, [a, b, c]
    return None, None


def apply_move(state: dict[str, Any], cell: int) -> dict[str, Any]:
    """Validate and apply a move at board index 0..8, returning the next state."""
    if state.get("winner") is not None:
        raise ValueError("Game is already over.")

    if isinstance(cell, bool) or not isinstance(cell, int) or not (0 <= cell <= 8):
        raise ValueError("Cell index must be an integer between 0 and 8.")

    board = state["board"]
    if board[cell] is not None:
        raise ValueError("That square is already occupied.")

    next_state = deepcopy(state)
    symbol = next_state["turn"]
    next_state["board"][cell] = symbol
    next_state["move_count"] = int(next_state.get("move_count", 0)) + 1
    next_state["last_move"] = cell
    next_state.setdefault("moves", []).append(
        {
            "symbol": symbol,
            "cell": cell,
            "coord": CELL_COORDS[cell],
        }
    )

    winner, line = check_winner(next_state["board"])
    if winner is not None:
        next_state["winner"] = winner
        next_state["winning_line"] = line
        next_state["status_text"] = f"{winner.upper()} wins!"
    elif next_state["move_count"] >= 9 or all(v is not None for v in next_state["board"]):
        next_state["winner"] = "draw"
        next_state["winning_line"] = None
        next_state["status_text"] = "Match drawn"
    else:
        next_turn = "o" if symbol == "x" else "x"
        next_state["turn"] = next_turn
        next_state["status_text"] = f"{next_turn.upper()} to move"

    return next_state
