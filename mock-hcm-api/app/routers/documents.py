"""Document Records REST endpoint (/documentRecords)."""

from typing import Any
from fastapi import APIRouter, Depends, Query, Request
from app.auth import require_hcm_auth
from app.config import settings
from app.db import get_conn
from app.fault_injection import fault_injector
from app.routers.workers import _parse_q_filter
from app.schemas import CollectionResponse

router = APIRouter(prefix=settings.api_prefix, tags=["Documents"])


def _row_to_doc(row: Any) -> dict[str, Any]:
    return {
        "DocumentsOfRecordId": row["documents_of_record_id"],
        "PersonId": row["person_id"],
        "PersonNumber": row["person_number"],
        "DocumentCode": row["document_code"],
        "DocumentType": row["document_type"],
        "DocumentName": row["document_name"],
        "Country": row["country"],
        "IssuedDate": row["issued_date"],
        "ExpirationDate": row["expiration_date"],
        "Status": row["status"],
        "LastUpdateDate": row["last_update_date"],
    }


@router.get("/documentRecords", response_model=CollectionResponse)
async def list_document_records(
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
        "DocumentType": "document_type",
    }
    for k, v in filters.items():
        if k in mapping:
            where.append(f"{mapping[k]} = ?")
            params.append(v)
    sql = "SELECT * FROM document_records"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY documents_of_record_id ASC LIMIT ? OFFSET ?"
    params.extend([limit + 1, offset])
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    items = [_row_to_doc(r) for r in rows[:limit]]
    return CollectionResponse(
        items=items, count=len(items), hasMore=has_more, limit=limit, offset=offset
    )
