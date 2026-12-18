from __future__ import annotations

from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.api.deps import get_db
from backend.db.models import Match, Stadium, Team, TicketCategory, TicketInventory
from backend.schemas.catalog import (
    CategoryInventoryItem,
    MatchInventoryResponse,
    MatchListResponse,
    MatchSummary,
    StadiumListResponse,
    StadiumSummary,
    TeamSummary,
)

router = APIRouter(tags=["Demo Football Catalog"])


def _assemble_match_summaries(db: Session, matches: list[Match]) -> list[MatchSummary]:
    if not matches:
        return []
    stadium_ids = {m.stadium_id for m in matches}
    team_ids = {m.home_team_id for m in matches} | {m.away_team_id for m in matches}

    stadiums = {
        s.id: s for s in db.scalars(select(Stadium).where(Stadium.id.in_(stadium_ids))).all()
    }
    teams = {
        t.id: t for t in db.scalars(select(Team).where(Team.id.in_(team_ids))).all()
    }

    summaries: list[MatchSummary] = []
    for m in matches:
        st = stadiums[m.stadium_id]
        ht = teams[m.home_team_id]
        at = teams[m.away_team_id]
        summaries.append(
            MatchSummary(
                id=m.id,
                match_code=m.match_code,
                stage=m.stage,
                kickoff_at=m.kickoff_at,
                is_high_demand_demo=m.is_high_demand_demo,
                data_origin=m.data_origin,
                stadium=StadiumSummary.model_validate(st),
                home_team=TeamSummary.model_validate(ht),
                away_team=TeamSummary.model_validate(at),
            )
        )
    return summaries


@router.get("/api/v1/matches", response_model=MatchListResponse)
def list_matches(
    city: str | None = Query(default=None, max_length=80),
    stage: str | None = Query(default=None, max_length=48),
    team: str | None = Query(default=None, max_length=120),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    sort_by: str = Query(default="kickoff_at", pattern="^(kickoff_at|match_code|stage|id)$"),
    sort_dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> MatchListResponse:
    stmt = select(Match)

    if city:
        stmt = stmt.join(Stadium, Match.stadium_id == Stadium.id).where(
            func.lower(Stadium.city) == city.strip().lower()
        )
    if stage:
        stmt = stmt.where(func.lower(Match.stage) == stage.strip().lower())
    if team:
        t_pattern = f"%{team.strip()}%"
        HomeTeam = Team.__table__.alias("home_team_filter")
        AwayTeam = Team.__table__.alias("away_team_filter")
        stmt = (
            stmt.join(HomeTeam, Match.home_team_id == HomeTeam.c.id)
            .join(AwayTeam, Match.away_team_id == AwayTeam.c.id)
            .where(
                or_(
                    HomeTeam.c.code.ilike(t_pattern),
                    HomeTeam.c.name.ilike(t_pattern),
                    AwayTeam.c.code.ilike(t_pattern),
                    AwayTeam.c.name.ilike(t_pattern),
                )
            )
        )
    if date_from:
        stmt = stmt.where(Match.kickoff_at >= date_from)
    if date_to:
        stmt = stmt.where(Match.kickoff_at <= date_to)
    if q:
        q_pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Match.match_code.ilike(q_pattern),
                Match.stage.ilike(q_pattern),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    sort_col = getattr(Match, sort_by)
    order_expr = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    rows = db.scalars(stmt.order_by(order_expr, Match.id.asc()).limit(limit).offset(offset)).all()

    return MatchListResponse(
        items=_assemble_match_summaries(db, list(rows)),
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.get("/api/v1/matches/{match_id}", response_model=MatchSummary)
def get_match_detail(match_id: int, db: Session = Depends(get_db)) -> MatchSummary:
    match = db.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")
    return _assemble_match_summaries(db, [match])[0]


@router.get("/api/v1/stadiums", response_model=StadiumListResponse)
def list_stadiums(
    city: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> StadiumListResponse:
    stmt = select(Stadium)
    if city:
        stmt = stmt.where(func.lower(Stadium.city) == city.strip().lower())
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Stadium.id.asc()).limit(limit).offset(offset)).all()
    return StadiumListResponse(
        items=[StadiumSummary.model_validate(s) for s in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.get("/api/v1/matches/{match_id}/inventory", response_model=MatchInventoryResponse)
def get_match_inventory(match_id: int, db: Session = Depends(get_db)) -> MatchInventoryResponse:
    match = db.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    rows = db.execute(
        select(TicketCategory, TicketInventory)
        .join(TicketInventory, TicketInventory.category_id == TicketCategory.id)
        .where(TicketCategory.match_id == match.id)
        .order_by(TicketCategory.id.asc())
    ).all()

    items = [
        CategoryInventoryItem(
            category_id=cat.id,
            category_code=cat.code,
            demo_price_usd=cat.demo_price_usd,
            available_count=inv.available_count,
            total_allocatable=inv.total_allocatable,
            data_origin=match.data_origin,
        )
        for cat, inv in rows
    ]
    return MatchInventoryResponse(
        match_id=match.id,
        match_code=match.match_code,
        data_origin=match.data_origin,
        categories=items,
    )