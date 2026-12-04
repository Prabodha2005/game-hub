"""Match history persistence and leaderboard aggregation endpoints."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import Float, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, get_db
from app.models.match import MatchHistory

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Leaderboard"])

GameFilter = Literal["all", "checkers", "chess", "poker", "omi", "tictactoe", "uno", "ludo", "304"]
GameType = Literal["checkers", "chess", "poker", "omi", "tictactoe", "uno", "ludo", "304"]
MatchMode = Literal["multiplayer", "bot"]
MatchResult = Literal["win", "loss", "draw"]


class MatchCreateRequest(BaseModel):
    """Payload for saving a completed match result."""

    game_type: GameType
    mode: MatchMode
    player_name: str = Field(..., min_length=1, max_length=64)
    opponent_name: str = Field(..., min_length=1, max_length=64)
    result: MatchResult


class MatchRecordResponse(BaseModel):
    """Serialized match history entry."""

    id: int
    game_type: str
    mode: str
    player_name: str
    opponent_name: str
    result: str
    created_at: datetime


class LeaderboardEntry(BaseModel):
    """Aggregated player standings entry."""

    rank: int
    player_name: str
    wins: int
    losses: int
    draws: int
    total_matches: int
    win_rate: float


class LeaderboardResponse(BaseModel):
    """Leaderboard standings plus recent match feed."""

    game_type: GameFilter
    leaderboard: list[LeaderboardEntry]
    recent_matches: list[MatchRecordResponse]


@router.post(
    "/matches",
    response_model=MatchRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_match_record(
    payload: MatchCreateRequest,
    db: AsyncSession = Depends(get_db),
) -> MatchRecordResponse:
    """Persist a completed match result to PostgreSQL."""
    record = MatchHistory(
        game_type=payload.game_type,
        mode=payload.mode,
        player_name=payload.player_name.strip()[:64] or "Guest",
        opponent_name=payload.opponent_name.strip()[:64] or "Opponent",
        result=payload.result,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return MatchRecordResponse(
        id=record.id,
        game_type=record.game_type,
        mode=record.mode,
        player_name=record.player_name,
        opponent_name=record.opponent_name,
        result=record.result,
        created_at=record.created_at,
    )


@router.get("/leaderboard", response_model=LeaderboardResponse)
async def get_leaderboard(
    game_type: GameFilter = Query(default="all"),
    limit: int = Query(default=15, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> LeaderboardResponse:
    """Return top players ranked by wins/win-rate and the 10 most recent matches."""
    wins_expr = func.sum(case((MatchHistory.result == "win", 1), else_=0)).label("wins")
    losses_expr = func.sum(case((MatchHistory.result == "loss", 1), else_=0)).label("losses")
    draws_expr = func.sum(case((MatchHistory.result == "draw", 1), else_=0)).label("draws")
    total_expr = func.count(MatchHistory.id).label("total_matches")
    win_rate_expr = (
        cast(wins_expr, Float) / func.nullif(cast(total_expr, Float), 0.0)
    )

    leaderboard_stmt = select(
        MatchHistory.player_name,
        wins_expr,
        losses_expr,
        draws_expr,
        total_expr,
    )
    recent_stmt = select(MatchHistory)

    if game_type != "all":
        leaderboard_stmt = leaderboard_stmt.where(MatchHistory.game_type == game_type)
        recent_stmt = recent_stmt.where(MatchHistory.game_type == game_type)

    leaderboard_stmt = (
        leaderboard_stmt.group_by(MatchHistory.player_name)
        .order_by(
            wins_expr.desc(),
            win_rate_expr.desc(),
            total_expr.desc(),
            MatchHistory.player_name.asc(),
        )
        .limit(limit)
    )
    recent_stmt = recent_stmt.order_by(
        MatchHistory.created_at.desc(), MatchHistory.id.desc()
    ).limit(10)

    lb_rows = (await db.execute(leaderboard_stmt)).all()
    recent_rows = (await db.execute(recent_stmt)).scalars().all()

    leaderboard: list[LeaderboardEntry] = []
    for idx, row in enumerate(lb_rows, start=1):
        wins = int(row.wins or 0)
        losses = int(row.losses or 0)
        draws = int(row.draws or 0)
        total = int(row.total_matches or 0)
        win_rate = round((wins / total) * 100.0, 1) if total > 0 else 0.0
        leaderboard.append(
            LeaderboardEntry(
                rank=idx,
                player_name=row.player_name,
                wins=wins,
                losses=losses,
                draws=draws,
                total_matches=total,
                win_rate=win_rate,
            )
        )

    recent_matches = [
        MatchRecordResponse(
            id=m.id,
            game_type=m.game_type,
            mode=m.mode,
            player_name=m.player_name,
            opponent_name=m.opponent_name,
            result=m.result,
            created_at=m.created_at,
        )
        for m in recent_rows
    ]

    return LeaderboardResponse(
        game_type=game_type,
        leaderboard=leaderboard,
        recent_matches=recent_matches,
    )


async def record_completed_room_match(room: dict[str, Any]) -> bool:
    """Persist completed match outcomes for human players in a finished room."""
    if room.get("match_recorded") or room.get("status") != "finished":
        return False

    game_type = room.get("game_type")
    mode = room.get("mode", "multiplayer")
    gs = room.get("game_state", {})
    records: list[MatchHistory] = []

    if game_type in ("checkers", "chess", "tictactoe"):
        winner = gs.get("winner")
        if winner is None:
            return False

        players_map = room.get("players", {})
        seats = list(players_map.items())
        for color, seat_info in seats:
            if not seat_info or seat_info.get("is_bot"):
                continue
            opp_names = [
                other.get("name", "Opponent")
                for other_color, other in seats
                if other_color != color and other
            ]
            opponent_name = (opp_names[0] if opp_names else "Opponent")[:64]

            if winner == "draw":
                result = "draw"
            elif winner == color:
                result = "win"
            else:
                result = "loss"

            records.append(
                MatchHistory(
                    game_type=game_type,
                    mode=mode,
                    player_name=(seat_info.get("name") or "Guest")[:64],
                    opponent_name=opponent_name,
                    result=result,
                )
            )

    elif game_type == "poker":
        if gs.get("phase") != "match_over":
            return False
        table_players = gs.get("players", [])
        winner_seats = {p["seat"] for p in table_players if p.get("chips", 0) > 0}
        if not winner_seats:
            winner_seats = {w["seat"] for w in gs.get("winners", [])}

        for p in table_players:
            if p.get("is_bot"):
                continue
            others = [
                other.get("name", "Player")
                for other in table_players
                if other.get("seat") != p.get("seat")
            ]
            if mode == "bot" and len(others) > 1:
                diff = (room.get("difficulty") or "medium").capitalize()
                opponent_name = f"AI Table ({diff}, {len(others)} Bots)"[:64]
            else:
                opponent_name = (", ".join(others) if others else "Table")[:64]

            result = "win" if p.get("seat") in winner_seats else "loss"
            records.append(
                MatchHistory(
                    game_type="poker",
                    mode=mode,
                    player_name=(p.get("name") or "Guest")[:64],
                    opponent_name=opponent_name,
                    result=result,
                )
            )

    elif game_type in ("omi", "304"):
        winner_team = gs.get("winner")
        if winner_team not in ("A", "B"):
            return False
        table_players = gs.get("players", [])
        for p in table_players:
            if p.get("is_bot"):
                continue
            my_team = p.get("team")
            opp_names = [
                other.get("name", "Opponent")
                for other in table_players
                if other.get("team") != my_team
            ]
            opponent_name = (", ".join(opp_names) if opp_names else "Opponents")[:64]
            result = "win" if my_team == winner_team else "loss"
            records.append(
                MatchHistory(
                    game_type=game_type,
                    mode=mode,
                    player_name=(p.get("name") or "Guest")[:64],
                    opponent_name=opponent_name,
                    result=result,
                )
            )

    elif game_type in ("uno", "ludo"):
        winner_seat = gs.get("winner_seat")
        if winner_seat is None:
            return False
        table_players = gs.get("players", [])
        for p in table_players:
            if p.get("is_bot"):
                continue
            others = [
                other.get("name", "Player")
                for other in table_players
                if other.get("seat") != p.get("seat")
            ]
            if mode == "bot" and len(others) > 1:
                diff = (room.get("difficulty") or "medium").capitalize()
                opponent_name = f"AI Table ({diff}, {len(others)} Bots)"[:64]
            else:
                opponent_name = (", ".join(others) if others else "Opponents")[:64]
            result = "win" if p.get("seat") == winner_seat else "loss"
            records.append(
                MatchHistory(
                    game_type=game_type,
                    mode=mode,
                    player_name=(p.get("name") or "Guest")[:64],
                    opponent_name=opponent_name,
                    result=result,
                )
            )

    if not records:
        return False

    try:
        async with AsyncSessionLocal() as session:
            session.add_all(records)
            await session.commit()
        return True
    except Exception as exc:
        logger.warning("Failed to record completed match in PostgreSQL: %s", exc)
        return False
