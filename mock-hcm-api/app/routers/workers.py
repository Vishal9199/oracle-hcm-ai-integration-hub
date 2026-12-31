"""Workers, Work Relationships, and Date-Effective Assignments REST endpoints.

Simulates Oracle Fusion HCM REST API conventions:
- GET  /hcmRestApi/resources/11.13.18.05/workers
- GET  /hcmRestApi/resources/11.13.18.05/workers/{person_id}
- PATCH /hcmRestApi/resources/11.13.18.05/workers/{person_id}
- GET  /hcmRestApi/resources/11.13.18.05/workers/{person_id}/child/workRelationships
- GET  /hcmRestApi/resources/11.13.18.05/workers/{person_id}/child/workRelationships/{pos_id}/child/assignments
- GET  /hcmRestApi/resources/11.13.18.05/workers/{person_id}/child/assignments
- PATCH /hcmRestApi/resources/11.13.18.05/workers/{person_id}/child/assignments/{assignment_id}
- GET  /hcmRestApi/resources/11.13.18.05/workRelationships
- GET  /hcmRestApi/resources/11.13.18.05/assignments

Supports:
- q= filtering (e.g., q=PersonNumber='100100', q=PersonId=30000000100100, q=DepartmentName='IT')
- effectiveDate query param OR Effective-Of header (RangeStartDate=YYYY-MM-DD)
- limit & offset pagination returning items, count, hasMore, limit, offset
- expand=workRelationships,assignments
"""

import re
from datetime import date, datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, Header, Query, Request
from app.auth import require_hcm_auth
from app.config import settings
from app.db import get_conn
from app.errors import HCMMockError
from app.fault_injection import fault_injector
from app.schemas import AssignmentPatchRequest, CollectionResponse, WorkerPatchRequest

router = APIRouter(prefix=settings.api_prefix, tags=["Workers & Assignments"])


def _parse_q_filter(q: str | None) -> dict[str, str]:
    """Parses Fusion-style q parameter such as PersonNumber='100100';Country='IN'."""
    filters: dict[str, str] = {}
    if not q:
        return filters
    for part in q.split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, val = part.split("=", 1)
        filters[key.strip()] = val.strip().strip("'").strip('"')
    return filters


def _resolve_effective_date(
    effective_date: str | None, effective_of_header: str | None
) -> str:
    """Resolves effective date from query param or Oracle Effective-Of header."""
    if effective_date:
        _validate_iso_date(effective_date, "effectiveDate")
        return effective_date
    if effective_of_header:
        match = re.search(r"RangeStartDate=(\d{4}-\d{2}-\d{2})", effective_of_header)
        if match:
            _validate_iso_date(match.group(1), "Effective-Of RangeStartDate")
            return match.group(1)
    return date.today().isoformat()


def _validate_iso_date(value: str, field_name: str) -> None:
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise HCMMockError(
            error_code="HCM-VALIDATION-001",
            message=f"Invalid date format for {field_name}: '{value}'. Expected YYYY-MM-DD.",
            http_status=400,
            retryable=False,
        ) from exc


def _row_to_worker(row: Any) -> dict[str, Any]:
    return {
        "PersonId": row["person_id"],
        "PersonNumber": row["person_number"],
        "FirstName": row["first_name"],
        "LastName": row["last_name"],
        "DisplayName": row["display_name"],
        "WorkEmail": row["work_email"],
        "DateOfBirth": row["date_of_birth"],
        "Country": row["country"],
        "HireDate": row["hire_date"],
        "LastUpdateDate": row["last_update_date"],
        "links": [
            {
                "rel": "self",
                "href": f"{settings.api_prefix}/workers/{row['person_id']}",
            },
            {
                "rel": "child",
                "name": "workRelationships",
                "href": f"{settings.api_prefix}/workers/{row['person_id']}/child/workRelationships",
            },
            {
                "rel": "child",
                "name": "assignments",
                "href": f"{settings.api_prefix}/workers/{row['person_id']}/child/assignments",
            },
        ],
    }


def _row_to_wr(row: Any) -> dict[str, Any]:
    return {
        "PeriodOfServiceId": row["period_of_service_id"],
        "PersonId": row["person_id"],
        "LegalEmployerName": row["legal_employer_name"],
        "WorkerType": row["worker_type"],
        "StartDate": row["start_date"],
        "TerminationDate": row["termination_date"],
        "PrimaryFlag": bool(row["primary_flag"]),
    }


def _row_to_assignment(row: Any) -> dict[str, Any]:
    return {
        "AssignmentId": row["assignment_id"],
        "AssignmentNumber": row["assignment_number"],
        "PersonId": row["person_id"],
        "PeriodOfServiceId": row["period_of_service_id"],
        "EffectiveStartDate": row["effective_start_date"],
        "EffectiveEndDate": row["effective_end_date"],
        "AssignmentStatusType": row["assignment_status_type"],
        "DepartmentName": row["department_name"],
        "JobName": row["job_name"],
        "LocationName": row["location_name"],
        "BusinessUnitName": row["business_unit_name"],
        "ManagerPersonId": row["manager_person_id"],
        "ManagerPersonNumber": row["manager_person_number"],
        "ManagerName": row["manager_name"],
        "PrimaryAssignmentFlag": bool(row["primary_assignment_flag"]),
        "ActionCode": row["action_code"],
        "LastUpdateDate": row["last_update_date"],
    }


@router.get("/workers", response_model=CollectionResponse)
async def list_workers(
    request: Request,
    q: str | None = Query(default=None),
    expand: str | None = Query(default=None),
    effectiveDate: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    effective_of: str | None = Header(default=None, alias="Effective-Of"),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    eff_date = _resolve_effective_date(effectiveDate, effective_of)
    filters = _parse_q_filter(q)

    where: list[str] = []
    params: list[Any] = []
    mapping = {
        "PersonNumber": "person_number",
        "PersonId": "person_id",
        "FirstName": "first_name",
        "LastName": "last_name",
        "Country": "country",
    }
    for key, val in filters.items():
        if key in mapping:
            where.append(f"{mapping[key]} = ?")
            params.append(val)

    sql = "SELECT * FROM workers"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY person_number ASC LIMIT ? OFFSET ?"
    params.extend([limit + 1, offset])

    expand_parts = {p.strip() for p in (expand or "").split(",") if p.strip()}
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        items = [_row_to_worker(r) for r in page_rows]

        if "workRelationships" in expand_parts or "assignments" in expand_parts:
            for item in items:
                pid = item["PersonId"]
                if "workRelationships" in expand_parts:
                    wr_rows = conn.execute(
                        "SELECT * FROM work_relationships WHERE person_id = ?", (pid,)
                    ).fetchall()
                    item["workRelationships"] = [_row_to_wr(wr) for wr in wr_rows]
                if "assignments" in expand_parts:
                    asg_rows = conn.execute(
                        """
                        SELECT * FROM assignments
                        WHERE person_id = ?
                          AND effective_start_date <= ?
                          AND effective_end_date >= ?
                        ORDER BY primary_assignment_flag DESC, effective_start_date DESC
                        """,
                        (pid, eff_date, eff_date),
                    ).fetchall()
                    item["assignments"] = [_row_to_assignment(a) for a in asg_rows]

    return CollectionResponse(
        items=items,
        count=len(items),
        hasMore=has_more,
        limit=limit,
        offset=offset,
        links=[{"rel": "self", "href": str(request.url.path)}],
    )


@router.get("/workers/{person_id}")
async def get_worker(
    request: Request,
    person_id: int,
    expand: str | None = Query(default=None),
    effectiveDate: str | None = Query(default=None),
    effective_of: str | None = Header(default=None, alias="Effective-Of"),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> dict[str, Any]:
    await fault_injector.maybe_inject(request)
    eff_date = _resolve_effective_date(effectiveDate, effective_of)
    expand_parts = {p.strip() for p in (expand or "").split(",") if p.strip()}

    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM workers WHERE person_id = ?", (person_id,)
        ).fetchone()
        if not row:
            raise HCMMockError(
                error_code="HCM-NOTFOUND-001",
                message=f"Worker with PersonId '{person_id}' not found",
                http_status=404,
                retryable=False,
            )
        worker = _row_to_worker(row)
        if "workRelationships" in expand_parts:
            wr_rows = conn.execute(
                "SELECT * FROM work_relationships WHERE person_id = ?", (person_id,)
            ).fetchall()
            worker["workRelationships"] = [_row_to_wr(wr) for wr in wr_rows]
        if "assignments" in expand_parts:
            asg_rows = conn.execute(
                """
                SELECT * FROM assignments
                WHERE person_id = ?
                  AND effective_start_date <= ?
                  AND effective_end_date >= ?
                ORDER BY primary_assignment_flag DESC, effective_start_date DESC
                """,
                (person_id, eff_date, eff_date),
            ).fetchall()
            worker["assignments"] = [_row_to_assignment(a) for a in asg_rows]
    return worker


@router.patch("/workers/{person_id}")
async def patch_worker(
    request: Request,
    person_id: int,
    payload: WorkerPatchRequest,
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> dict[str, Any]:
    await fault_injector.maybe_inject(request)
    updates: list[str] = []
    params: list[Any] = []
    if payload.DisplayName is not None:
        updates.append("display_name = ?")
        params.append(payload.DisplayName)
    if payload.WorkEmail is not None:
        updates.append("work_email = ?")
        params.append(payload.WorkEmail)
    if payload.Country is not None:
        updates.append("country = ?")
        params.append(payload.Country)
    if not updates:
        raise HCMMockError(
            error_code="HCM-VALIDATION-001",
            message="No updatable worker fields supplied",
            http_status=400,
            retryable=False,
        )
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    updates.append("last_update_date = ?")
    params.append(now_iso)
    params.append(person_id)

    with get_conn() as conn:
        exists = conn.execute(
            "SELECT 1 FROM workers WHERE person_id = ?", (person_id,)
        ).fetchone()
        if not exists:
            raise HCMMockError(
                error_code="HCM-NOTFOUND-001",
                message=f"Worker with PersonId '{person_id}' not found",
                http_status=404,
                retryable=False,
            )
        conn.execute(
            f"UPDATE workers SET {', '.join(updates)} WHERE person_id = ?", params
        )
        row = conn.execute(
            "SELECT * FROM workers WHERE person_id = ?", (person_id,)
        ).fetchone()
    return _row_to_worker(row)


@router.get(
    "/workers/{person_id}/child/workRelationships", response_model=CollectionResponse
)
async def list_worker_work_relationships(
    request: Request,
    person_id: int,
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM work_relationships WHERE person_id = ?", (person_id,)
        ).fetchall()
    items = [_row_to_wr(r) for r in rows]
    return CollectionResponse(
        items=items, count=len(items), hasMore=False, limit=25, offset=0
    )


@router.get("/workers/{person_id}/child/assignments", response_model=CollectionResponse)
async def list_worker_assignments(
    request: Request,
    person_id: int,
    effectiveDate: str | None = Query(default=None),
    includeHistory: bool = Query(default=False),
    effective_of: str | None = Header(default=None, alias="Effective-Of"),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    eff_date = _resolve_effective_date(effectiveDate, effective_of)
    with get_conn() as conn:
        worker = conn.execute(
            "SELECT 1 FROM workers WHERE person_id = ?", (person_id,)
        ).fetchone()
        if not worker:
            raise HCMMockError(
                error_code="HCM-NOTFOUND-001",
                message=f"Worker with PersonId '{person_id}' not found",
                http_status=404,
                retryable=False,
            )
        if includeHistory:
            rows = conn.execute(
                "SELECT * FROM assignments WHERE person_id = ? ORDER BY effective_start_date ASC",
                (person_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM assignments
                WHERE person_id = ?
                  AND effective_start_date <= ?
                  AND effective_end_date >= ?
                ORDER BY primary_assignment_flag DESC, effective_start_date DESC
                """,
                (person_id, eff_date, eff_date),
            ).fetchall()
    items = [_row_to_assignment(r) for r in rows]
    return CollectionResponse(
        items=items, count=len(items), hasMore=False, limit=25, offset=0
    )


@router.patch("/workers/{person_id}/child/assignments/{assignment_id}")
async def patch_worker_assignment(
    request: Request,
    person_id: int,
    assignment_id: int,
    payload: AssignmentPatchRequest,
    effectiveDate: str | None = Query(default=None),
    effective_of: str | None = Header(default=None, alias="Effective-Of"),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> dict[str, Any]:
    await fault_injector.maybe_inject(request)
    eff_date = _resolve_effective_date(
        payload.EffectiveStartDate or effectiveDate, effective_of
    )
    updates: list[str] = []
    params: list[Any] = []
    if payload.DepartmentName is not None:
        updates.append("department_name = ?")
        params.append(payload.DepartmentName)
    if payload.JobName is not None:
        updates.append("job_name = ?")
        params.append(payload.JobName)
    if payload.LocationName is not None:
        updates.append("location_name = ?")
        params.append(payload.LocationName)
    if payload.AssignmentStatusType is not None:
        updates.append("assignment_status_type = ?")
        params.append(payload.AssignmentStatusType)
    if not updates:
        raise HCMMockError(
            error_code="HCM-VALIDATION-001",
            message="No updatable assignment fields supplied",
            http_status=400,
            retryable=False,
        )
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    updates.append("last_update_date = ?")
    params.append(now_iso)

    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM assignments
            WHERE person_id = ?
              AND assignment_id = ?
              AND effective_start_date <= ?
              AND effective_end_date >= ?
            ORDER BY effective_start_date DESC LIMIT 1
            """,
            (person_id, assignment_id, eff_date, eff_date),
        ).fetchone()
        if not row:
            raise HCMMockError(
                error_code="HCM-NOTFOUND-002",
                message=f"Active assignment '{assignment_id}' for PersonId '{person_id}' not found on {eff_date}",
                http_status=404,
                retryable=False,
            )
        params.append(row["assignment_row_id"])
        conn.execute(
            f"UPDATE assignments SET {', '.join(updates)} WHERE assignment_row_id = ?",
            params,
        )
        updated = conn.execute(
            "SELECT * FROM assignments WHERE assignment_row_id = ?",
            (row["assignment_row_id"],),
        ).fetchone()
    return _row_to_assignment(updated)


@router.get("/workRelationships", response_model=CollectionResponse)
async def list_work_relationships(
    request: Request,
    q: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    filters = _parse_q_filter(q)
    where, params = [], []
    if "PersonId" in filters:
        where.append("person_id = ?")
        params.append(filters["PersonId"])
    sql = "SELECT * FROM work_relationships"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY period_of_service_id ASC LIMIT ? OFFSET ?"
    params.extend([limit + 1, offset])
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    items = [_row_to_wr(r) for r in rows[:limit]]
    return CollectionResponse(
        items=items, count=len(items), hasMore=has_more, limit=limit, offset=offset
    )


@router.get("/assignments", response_model=CollectionResponse)
async def list_assignments(
    request: Request,
    q: str | None = Query(default=None),
    effectiveDate: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    effective_of: str | None = Header(default=None, alias="Effective-Of"),
    _auth: dict[str, Any] = Depends(require_hcm_auth),
) -> CollectionResponse:
    await fault_injector.maybe_inject(request)
    eff_date = _resolve_effective_date(effectiveDate, effective_of)
    filters = _parse_q_filter(q)
    where = ["effective_start_date <= ?", "effective_end_date >= ?"]
    params: list[Any] = [eff_date, eff_date]
    mapping = {
        "PersonId": "person_id",
        "DepartmentName": "department_name",
        "LocationName": "location_name",
        "ManagerPersonNumber": "manager_person_number",
    }
    for k, v in filters.items():
        if k in mapping:
            where.append(f"{mapping[k]} = ?")
            params.append(v)
    sql = f"SELECT * FROM assignments WHERE {' AND '.join(where)} ORDER BY person_id ASC LIMIT ? OFFSET ?"
    params.extend([limit + 1, offset])
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    items = [_row_to_assignment(r) for r in rows[:limit]]
    return CollectionResponse(
        items=items, count=len(items), hasMore=has_more, limit=limit, offset=offset
    )
