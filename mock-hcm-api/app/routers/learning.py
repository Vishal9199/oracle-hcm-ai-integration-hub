"""Learner Learning Records REST endpoint (/learnerLearningRecords)."""

from typing import Any
from fastapi import APIRouter, Depends, Query, Request
from app.auth import require_hcm_auth
from app.config import settings
from app.db import get_conn
from app.fault_injection import fault_injector
from app.routers.workers import _parse_q_filter
from app.schemas import CollectionResponse

router = APIRouter(prefix=settings.api_prefix, tags=["Learning"])


def _row_to_learning(row: Any) -> dict[str, Any]:
    return {
        "LearnerLearningRecordId": row["learner_learning_record_id"],
        "PersonId": row["person_id"],
        "PersonNumber": row["person_number"],
        "CourseNumber": row["course_number"],
        "CourseTitle": row["course_title"],
        "AssignmentType": row["assignment_type"],
        "CompletionStatus": row["completion_status"],
        "DueDate": row["due_date"],
        "CompletedDate": row["completed_date"],
        "LastUpdateDate": row["last_update_date"],
    }


@router.get("/learnerLearningRecords", response_model=CollectionResponse)
async def list_learning_records(
    request: Request,
    q: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    filters = _parse_q_filter(q)
    where, params = [], []
    mapping = {
        "PersonId": "person_id",
        "PersonNumber": "person_number",
        "CompletionStatus": "completion_status",
    }
    for k, v in filters.items():
        if k in mapping:
            where.append(f"{mapping[k]} = ?")
            params.append(v)
    sql = "SELECT * FROM learning_records"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY learner_learning_record_id ASC LIMIT ? OFFSET ?"
    params.extend([limit + 1, offset])
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    items = [_row_to_learning(r) for r in rows[:limit]]
    return CollectionResponse(
        items=items, count=len(items), hasMore=has_more, limit=limit, offset=offset
    )
