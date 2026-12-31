"""Admin, Mock OAuth 2.0 Token, Fault Injection, and Health endpoints."""

from typing import Any
from fastapi import APIRouter, Form
from app.auth import DEMO_USERS, create_access_token
from app.config import settings
from app.db import get_conn
from app.errors import HCMMockError
from app.fault_injection import fault_injector
from app.schemas import DemoTokenRequest, FailureModeRequest

router = APIRouter(tags=["Admin & Mock OAuth 2.0"])


@router.get("/health")
async def health() -> dict[str, Any]:
    with get_conn() as conn:
        worker_count = conn.execute("SELECT COUNT(*) FROM workers").fetchone()[0]
    return {
        "status": "healthy",
        "service": "mock-hcm-api",
        "mode": "offline-mock",
        "restVersion": settings.oracle_hcm_rest_version,
        "workerCount": worker_count,
        "faultMode": fault_injector.get_state()["mode"],
    }


@router.post("/oauth/token")
async def issue_oauth_token(
    grant_type: str = Form(...),
    client_id: str | None = Form(default=None),
    client_secret: str | None = Form(default=None),
    scope: str = Form(default="hcm.read hcm.write"),
) -> dict[str, Any]:
    """Simulates OAuth 2.0 client_credentials token endpoint (like Oracle IAM/IDCS)."""
    if grant_type != "client_credentials":
        raise HCMMockError(
            error_code="HCM-OAUTH-001",
            message=f"Unsupported grant_type '{grant_type}'. Use 'client_credentials' for mock service token.",
            http_status=400,
            retryable=False,
        )
    if (
        client_id != settings.mock_oauth_client_id
        or client_secret != settings.mock_oauth_client_secret
    ):
        raise HCMMockError(
            error_code="HCM-OAUTH-002",
            message="Invalid OAuth client credentials",
            http_status=401,
            retryable=False,
        )
    token, expires_in = create_access_token(
        {
            "sub": f"service:{client_id}",
            "role": "service",
            "scope": scope,
        }
    )
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "scope": scope,
    }


@router.post("/mock/demo-token")
async def issue_demo_user_token(payload: DemoTokenRequest) -> dict[str, Any]:
    """Issues a short-lived local demo user token for RBAC testing (NOT for production)."""
    user = DEMO_USERS.get(payload.personNumber)
    if not user:
        raise HCMMockError(
            error_code="HCM-MOCK-002",
            message=f"Unknown demo persona '{payload.personNumber}'. Available: {sorted(DEMO_USERS.keys())}",
            http_status=404,
            retryable=False,
        )
    token, expires_in = create_access_token(user, ttl_seconds=payload.ttlSeconds)
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "persona": {
            "personNumber": user["personNumber"],
            "role": user["role"],
            "scope": user["scope"],
            "managedPersonNumbers": user["managedPersonNumbers"],
        },
    }


@router.get("/mock/failure-mode")
async def get_failure_mode() -> dict[str, Any]:
    return fault_injector.get_state()


@router.post("/mock/failure-mode")
async def set_failure_mode(payload: FailureModeRequest) -> dict[str, Any]:
    return fault_injector.set_mode(
        mode=payload.mode,
        count=payload.count,
        delay_seconds=payload.delaySeconds,
    )
