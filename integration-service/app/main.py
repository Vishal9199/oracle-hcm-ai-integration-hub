"""Entrypoint for the Enterprise Integration Service (OIC-style Orchestration).

Local reference implementation of Oracle Integration Cloud (OIC) orchestration
patterns: REST Adapter Trigger, REST Adapter Invoke, Mapper, Scope/Fault Handling,
Retry Strategy, Idempotency, and Business Identifier (Correlation ID) tracking.

Switch HCM_MODE=oracle to target a real Oracle Fusion Cloud HCM pod.
"""

import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from app.config import settings
from app.errors import register_exception_handlers
from app.hcm_client import hcm_client
from app.logging_config import log_event
from app.schemas import EmployeeLookupRequest, LeaveRequestInput, WithdrawAbsenceRequest
from app.security import CallerContext, authenticate_bearer_token
from app.services.employee_service import (
    orchestrate_employee_assignment,
    orchestrate_employee_documents,
    orchestrate_employee_goals,
    orchestrate_employee_learning,
    orchestrate_employee_leave_info,
    orchestrate_employee_profile,
)
from app.services.leave_service import (
    orchestrate_leave_request,
    orchestrate_withdraw_absence,
)

logging.basicConfig(level=settings.log_level, format="%(message)s")
logger = logging.getLogger("integration_service")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_production_safety()
    yield
    await hcm_client.close()


app = FastAPI(
    title="Oracle HCM AI Integration Hub — Enterprise Integration Service",
    description=(
        "Local reference implementation of OIC-style orchestration APIs. "
        "Supports live Oracle Fusion HCM (HCM_MODE=oracle) and offline mock (HCM_MODE=mock). "
        "Its OpenAPI 3.0 spec can be imported directly into Oracle Integration Cloud."
    ),
    version="1.1.0",
    lifespan=lifespan,
)

register_exception_handlers(app)


@app.middleware("http")
async def correlation_and_logging_middleware(request: Request, call_next):
    corr_id = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
    request.state.correlation_id = corr_id
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Correlation-Id"] = corr_id
    log_event(
        logger,
        "http_request",
        correlation_id=corr_id,
        operation=f"{request.method} {request.url.path}",
        status=response.status_code,
        duration_ms=duration_ms,
    )
    return response


@app.get("/health", tags=["Operations"])
async def health() -> dict[str, Any]:
    return {
        "status": "healthy",
        "service": "integration-service",
        "hcmMode": settings.hcm_mode,
        "activeHcmRoot": settings.active_hcm_root,
        "authMode": settings.oracle_auth_mode if settings.hcm_mode == "oracle" else "mock_oauth2",
        "retryMaxAttempts": settings.retry_max_attempts,
        "circuitBreakerState": hcm_client.circuit_breaker.state,
    }


@app.post("/integrations/employee-profile", tags=["Integrations"])
async def employee_profile(
    request: Request,
    payload: EmployeeLookupRequest,
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    return await orchestrate_employee_profile(
        hcm_client,
        caller,
        payload.personNumber,
        effective_date=payload.effectiveDate,
        correlation_id=request.state.correlation_id,
    )


@app.post("/integrations/employee-assignment", tags=["Integrations"])
async def employee_assignment(
    request: Request,
    payload: EmployeeLookupRequest,
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    return await orchestrate_employee_assignment(
        hcm_client,
        caller,
        payload.personNumber,
        effective_date=payload.effectiveDate,
        correlation_id=request.state.correlation_id,
    )


@app.post("/integrations/employee-leave", tags=["Integrations"])
async def employee_leave(
    request: Request,
    payload: EmployeeLookupRequest,
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    return await orchestrate_employee_leave_info(
        hcm_client,
        caller,
        payload.personNumber,
        correlation_id=request.state.correlation_id,
    )


@app.post("/integrations/leave-request", tags=["Integrations"])
async def leave_request(
    request: Request,
    payload: LeaveRequestInput,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> JSONResponse:
    body, status_code = await orchestrate_leave_request(
        hcm_client,
        caller,
        payload,
        header_idempotency_key=idempotency_key,
        correlation_id=request.state.correlation_id,
    )
    return JSONResponse(
        status_code=status_code,
        content=body,
        headers={"X-Correlation-Id": request.state.correlation_id},
    )


@app.post("/integrations/employee-goals", tags=["Integrations"])
async def employee_goals(
    request: Request,
    payload: EmployeeLookupRequest,
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    return await orchestrate_employee_goals(
        hcm_client,
        caller,
        payload.personNumber,
        correlation_id=request.state.correlation_id,
    )


@app.post("/integrations/employee-learning", tags=["Integrations"])
async def employee_learning(
    request: Request,
    payload: EmployeeLookupRequest,
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    return await orchestrate_employee_learning(
        hcm_client,
        caller,
        payload.personNumber,
        correlation_id=request.state.correlation_id,
    )


@app.post("/integrations/employee-documents", tags=["Integrations"])
async def employee_documents(
    request: Request,
    payload: EmployeeLookupRequest,
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    return await orchestrate_employee_documents(
        hcm_client,
        caller,
        payload.personNumber,
        correlation_id=request.state.correlation_id,
    )


@app.patch("/integrations/absences/{absence_id}/withdraw", tags=["Integrations"])
async def withdraw_absence(
    request: Request,
    absence_id: str,
    payload: WithdrawAbsenceRequest,
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    return await orchestrate_withdraw_absence(
        hcm_client,
        caller,
        absence_id,
        payload.personNumber,
        comments=payload.comments,
        correlation_id=request.state.correlation_id,
    )


@app.get("/integrations/workers/summary", tags=["Integrations"])
async def workers_paginated_summary(
    request: Request,
    pageSize: int = Query(default=50, ge=1, le=200),
    caller: CallerContext = Depends(authenticate_bearer_token),
) -> dict[str, Any]:
    """Admin/service endpoint demonstrating multi-page HCM pagination traversal."""
    if caller.role not in {"admin", "service"}:
        from app.errors import IntegrationError

        raise IntegrationError(
            error_code="INT-AUTHZ-003",
            message="Only admin or service callers can retrieve full worker summaries",
            http_status=403,
            retryable=False,
        )
    workers, pages, truncated = await hcm_client.get_all_workers_paginated(
        correlation_id=request.state.correlation_id, page_size=pageSize
    )
    return {
        "totalWorkersRetrieved": len(workers),
        "pagesFetched": pages,
        "pageSize": pageSize,
        "truncated": truncated,
        "hasMore": truncated,
        "sampleEmployees": [
            {
                "employeeNumber": w.get("PersonNumber"),
                "displayName": w.get("DisplayName"),
                "country": w.get("Country"),
            }
            for w in workers[:5]
        ],
        "correlationId": request.state.correlation_id,
    }
