"""Absences and Leave Balances REST endpoints (with Idempotency-Key support)."""

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from app.auth import require_hcm_auth
from app.config import settings
from app.db import get_conn
from app.errors import HCMMockError, get_correlation_id
from app.fault_injection import fault_injector
from app.routers.workers import _parse_q_filter
from app.schemas import AbsenceCreateRequest, AbsencePatchRequest, CollectionResponse

router = APIRouter(prefix=settings.api_prefix, tags=["Absences"])

ALLOWED_ABSENCE_TYPES = {"Annual Leave", "Sick Leave", "Casual Leave", "Unpaid Leave"}


def _row_to_absence(row: Any) -> dict[str, Any]:
    return {
        "PersonAbsenceEntryId": row["person_absence_entry_id"],
        "PersonId": row["person_id"],
        "PersonNumber": row["person_number"],
        "AbsenceType": row["absence_type"],
        "StartDate": row["start_date"],
        "EndDate": row["end_date"],
        "DurationDays": row["duration_days"],
        "AbsenceStatusCd": row["absence_status_cd"],
        "ApprovalStatusCd": row["approval_status_cd"],
        "Comments": row["comments"],
        "CorrelationId": row["correlation_id"],
        "IdempotencyKey": row["idempotency_key"],
        "CreationDate": row["creation_date"],
        "LastUpdateDate": row["last_update_date"],
    }


def _row_to_balance(row: Any) -> dict[str, Any]:
    return {
        "BalanceId": row["balance_id"],
        "PersonId": row["person_id"],
        "PersonNumber": row["person_number"],
        "PlanName": row["plan_name"],
        "AbsenceType": row["absence_type"],
        "AccruedDays": row["accrued_days"],
        "UsedDays": row["used_days"],
        "RemainingDays": row["remaining_days"],
        "AsOfDate": row["as_of_date"],
    }


@router.get("/absences", response_model=CollectionResponse)
async def list_absences(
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
        "AbsenceType": "absence_type",
        "IdempotencyKey": "idempotency_key",
        "StartDate": "start_date",
        "EndDate": "end_date",
    }
    for k, v in filters.items():
        if k in mapping:
            where.append(f"{mapping[k]} = ?")
            params.append(v)
    sql = "SELECT * FROM absences"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY start_date DESC LIMIT ? OFFSET ?"
    params.extend([limit + 1, offset])
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    items = [_row_to_absence(r) for r in rows[:limit]]
    return CollectionResponse(
        items=items, count=len(items), hasMore=has_more, limit=limit, offset=offset
    )


@router.get("/absenceBalances", response_model=CollectionResponse)
async def list_absence_balances(
    request: Request,
    q: str | None = Query(default=None),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    filters = _parse_q_filter(q)
    where, params = [], []
    if "PersonId" in filters:
        where.append("person_id = ?")
        params.append(filters["PersonId"])
    if "PersonNumber" in filters:
        where.append("person_number = ?")
        params.append(filters["PersonNumber"])
    sql = "SELECT * FROM leave_balances"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY absence_type ASC"
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    items = [_row_to_balance(r) for r in rows]
    return CollectionResponse(
        items=items, count=len(items), hasMore=False, limit=50, offset=0
    )


@router.post("/absences", status_code=201)
async def create_absence(
    request: Request,
    payload: AbsenceCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> JSONResponse:
    await fault_injector.maybe_inject(request)
    corr_id = get_correlation_id(request)

    if payload.AbsenceType not in ALLOWED_ABSENCE_TYPES:
        raise HCMMockError(
            error_code="HCM-VALIDATION-010",
            message=f"Invalid absence type '{payload.AbsenceType}'. Allowed: {sorted(ALLOWED_ABSENCE_TYPES)}",
            http_status=400,
            retryable=False,
        )

    try:
        start_dt = date.fromisoformat(payload.StartDate)
        end_dt = date.fromisoformat(payload.EndDate)
    except ValueError as exc:
        raise HCMMockError(
            error_code="HCM-VALIDATION-001",
            message="Invalid absence date format. Expected YYYY-MM-DD.",
            http_status=400,
            retryable=False,
        ) from exc

    if start_dt > end_dt:
        raise HCMMockError(
            error_code="HCM-VALIDATION-011",
            message="Absence StartDate cannot be after EndDate",
            http_status=400,
            retryable=False,
        )

    fingerprint = hashlib.sha256(
        json.dumps(payload.model_dump(), sort_keys=True).encode("utf-8")
    ).hexdigest()

    with get_conn() as conn:
        # 1. Check idempotency key FIRST to guarantee safe retries
        if idempotency_key:
            existing_idem = conn.execute(
                "SELECT * FROM idempotency_store WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing_idem:
                body = json.loads(existing_idem["response_body"])
                return JSONResponse(
                    status_code=200,
                    content=body,
                    headers={
                        "X-Correlation-Id": corr_id,
                        "X-Idempotent-Replay": "true",
                    },
                )

        # 2. Resolve worker
        if payload.PersonId is not None:
            worker = conn.execute(
                "SELECT * FROM workers WHERE person_id = ?", (payload.PersonId,)
            ).fetchone()
        elif payload.PersonNumber:
            worker = conn.execute(
                "SELECT * FROM workers WHERE person_number = ?", (payload.PersonNumber,)
            ).fetchone()
        else:
            raise HCMMockError(
                error_code="HCM-VALIDATION-012",
                message="Either PersonId or PersonNumber is required",
                http_status=400,
                retryable=False,
            )

        if not worker:
            raise HCMMockError(
                error_code="HCM-NOTFOUND-001",
                message="Worker not found for absence creation",
                http_status=404,
                retryable=False,
            )

        pid = worker["person_id"]
        pnum = worker["person_number"]

        # 3. Duplicate overlapping leave check
        overlap = conn.execute(
            """
            SELECT person_absence_entry_id FROM absences
            WHERE person_id = ?
              AND absence_status_cd != 'WITHDRAWN'
              AND NOT (end_date < ? OR start_date > ?)
            LIMIT 1
            """,
            (pid, payload.StartDate, payload.EndDate),
        ).fetchone()
        if overlap:
            raise HCMMockError(
                error_code="HCM-CONFLICT-001",
                message=f"Overlapping absence already exists (EntryId={overlap['person_absence_entry_id']})",
                http_status=409,
                retryable=False,
                details={"existingAbsenceId": overlap["person_absence_entry_id"]},
            )

        duration = float((end_dt - start_dt).days + 1)

        # 4. Balance check for tracked paid leave types
        balance = conn.execute(
            "SELECT * FROM leave_balances WHERE person_id = ? AND absence_type = ?",
            (pid, payload.AbsenceType),
        ).fetchone()
        if balance and balance["remaining_days"] < duration:
            raise HCMMockError(
                error_code="HCM-VALIDATION-013",
                message=f"Insufficient {payload.AbsenceType} balance: remaining={balance['remaining_days']}, requested={duration}",
                http_status=400,
                retryable=False,
            )

        now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        cur = conn.execute(
            """
            INSERT INTO absences (
                person_id, person_number, absence_type, start_date, end_date,
                duration_days, absence_status_cd, approval_status_cd, comments,
                correlation_id, idempotency_key, creation_date, last_update_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid, pnum, payload.AbsenceType, payload.StartDate, payload.EndDate,
                duration, "SUBMITTED", "AWAITING_APPROVAL", payload.Comments,
                corr_id, idempotency_key, now_iso, now_iso,
            ),
        )
        new_id = cur.lastrowid

        if balance:
            conn.execute(
                """
                UPDATE leave_balances
                SET used_days = used_days + ?, remaining_days = remaining_days - ?, as_of_date = ?
                WHERE balance_id = ?
                """,
                (duration, duration, date.today().isoformat(), balance["balance_id"]),
            )

        created_row = conn.execute(
            "SELECT * FROM absences WHERE person_absence_entry_id = ?", (new_id,)
        ).fetchone()
        result = _row_to_absence(created_row)

        if idempotency_key:
            conn.execute(
                """
                INSERT INTO idempotency_store (
                    idempotency_key, request_fingerprint, response_status, response_body, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (idempotency_key, fingerprint, 201, json.dumps(result), now_iso),
            )

    return JSONResponse(
        status_code=201,
        content=result,
        headers={"X-Correlation-Id": corr_id, "X-Idempotent-Replay": "false"},
    )


@router.patch("/absences/{absence_id}")
async def patch_absence(
    request: Request,
    absence_id: int,
    payload: AbsencePatchRequest,
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> dict[str, Any]:
    await fault_injector.maybe_inject(request)
    updates: list[str] = []
    params: list[Any] = []
    if payload.AbsenceStatusCd is not None:
        if payload.AbsenceStatusCd not in {"SUBMITTED", "WITHDRAWN"}:
            raise HCMMockError(
                error_code="HCM-VALIDATION-014",
                message="Invalid AbsenceStatusCd. Allowed: SUBMITTED, WITHDRAWN",
                http_status=400,
                retryable=False,
            )
        updates.append("absence_status_cd = ?")
        params.append(payload.AbsenceStatusCd)
    if payload.Comments is not None:
        updates.append("comments = ?")
        params.append(payload.Comments)
    if not updates:
        raise HCMMockError(
            error_code="HCM-VALIDATION-001",
            message="No updatable absence fields supplied",
            http_status=400,
            retryable=False,
        )
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    updates.append("last_update_date = ?")
    params.extend([now_iso, absence_id])

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT * FROM absences WHERE person_absence_entry_id = ?", (absence_id,)
        ).fetchone()
        if not existing:
            raise HCMMockError(
                error_code="HCM-NOTFOUND-003",
                message=f"Absence '{absence_id}' not found",
                http_status=404,
                retryable=False,
            )
        conn.execute(
            f"UPDATE absences SET {', '.join(updates)} WHERE person_absence_entry_id = ?",
            params,
        )
        updated = conn.execute(
            "SELECT * FROM absences WHERE person_absence_entry_id = ?", (absence_id,)
        ).fetchone()
    return _row_to_absence(updated)
