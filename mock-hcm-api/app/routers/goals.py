"""Goals REST endpoint (/goals)."""

from typing import Any
from fastapi import APIRouter, Depends, Query, Request
from app.auth import require_hcm_auth
from app.config import settings
from app.db import get_conn
from app.fault_injection import fault_injector
from app.routers.workers import _parse_q_filter
from app.schemas import CollectionResponse

router = APIRouter(prefix=settings.api_prefix, tags=["Goals"])


def _row_to_goal(row: Any) -> dict[str, Any]:
    return {
        "GoalId": row["goal_id"],
        "PersonId": row["person_id"],
        "PersonNumber": row["person_number"],
        "GoalName": row["goal_name"],
        "Description": row["description"],
        "GoalStatus": row["goal_status"],
        "PercentComplete": row["percent_complete"],
        "TargetCompletionDate": row["target_completion_date"],
        "ReviewPeriod": row["review_period"],
        "LastUpdateDate": row["last_update_date"],
    }


@router.get("/goals", response_model=CollectionResponse)
async def list_goals(
    request: Request,
    q: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    filters = _parse_q_filter(q)
    where, params = [], []
    mapping = {"PersonId": "person_id", "PersonNumber": "person_number", "ReviewPeriod": "review_period"}
    for k, v in filters.items():
        if k in mapping:
            where.append(f"{mapping[k]} = ?")
            params.append(v)
    sql = "SELECT * FROM goals"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY target_completion_date ASC LIMIT ? OFFSET ?"
    params.extend([limit + 1, offset])
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    items = [_row_to_goal(r) for r in rows[:limit]]
    return CollectionResponse(
        items=items, count=len(items), hasMore=has_more, limit=limit, offset=offset
    )
