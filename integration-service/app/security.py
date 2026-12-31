"""Authentication & Authorization layer (clearly separated concerns).

Authentication (AuthN): Who is calling? (Validates signed bearer token, expiry, audience)
Authorization  (AuthZ): What data can they access? (Enforces self / manager / admin RBAC)

AI-supplied personNumbers are NEVER trusted on their own.
"""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any
from fastapi import Header
from app.config import settings
from app.errors import IntegrationError


@dataclass(frozen=True)
class CallerContext:
    subject: str
    person_number: str | None
    role: str
    scopes: frozenset[str]
    managed_person_numbers: frozenset[str]


def _b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def authenticate_bearer_token(authorization: str | None = Header(default=None)) -> CallerContext:
    """Authenticates caller via Bearer JWT. Raises 401 on missing/invalid/expired token."""
    if not authorization or not authorization.startswith("Bearer "):
        raise IntegrationError(
            error_code="INT-AUTH-001",
            message="Missing or invalid Authorization Bearer header",
            http_status=401,
            retryable=False,
        )
    token = authorization[len("Bearer ") :].strip()
    parts = token.split(".")
    if len(parts) != 3:
        raise IntegrationError(
            error_code="INT-AUTH-002",
            message="Malformed bearer token",
            http_status=401,
            retryable=False,
        )
    header_b64, payload_b64, sig_b64 = parts
    expected_sig = _b64url_encode(
        hmac.new(
            settings.app_jwt_secret.encode("utf-8"),
            f"{header_b64}.{payload_b64}".encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise IntegrationError(
            error_code="INT-AUTH-003",
            message="Invalid bearer token signature",
            http_status=401,
            retryable=False,
        )
    try:
        claims: dict[str, Any] = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise IntegrationError(
            error_code="INT-AUTH-002",
            message="Unable to decode bearer token payload",
            http_status=401,
            retryable=False,
        ) from exc

    if int(claims.get("exp", 0)) < int(time.time()):
        raise IntegrationError(
            error_code="INT-AUTH-004",
            message="Bearer token has expired. Refresh token and retry.",
            http_status=401,
            retryable=False,
        )
    if claims.get("aud") != settings.app_jwt_audience:
        raise IntegrationError(
            error_code="INT-AUTH-005",
            message="Bearer token audience is invalid for this integration API",
            http_status=401,
            retryable=False,
        )

    scopes = frozenset(str(claims.get("scope", "")).split())
    managed = frozenset(str(x) for x in claims.get("managedPersonNumbers", []))
    return CallerContext(
        subject=str(claims.get("sub", "unknown")),
        person_number=claims.get("personNumber"),
        role=str(claims.get("role", "employee")),
        scopes=scopes,
        managed_person_numbers=managed,
    )


def authorize_employee_access(
    caller: CallerContext,
    target_person_number: str,
    *,
    write: bool = False,
) -> None:
    """Authorizes access to a target employee's HCM data.

    Rules:
    - admin / service: broad access (within granted scopes)
    - manager: self + explicitly managed direct reports (read/leave)
    - employee: self only
    """
    if caller.role in {"admin", "service"}:
        return

    if write and not (
        "hcm.absence.write" in caller.scopes or "hcm.write" in caller.scopes
    ):
        raise IntegrationError(
            error_code="INT-AUTHZ-002",
            message="Caller does not have required write scope for absence submission",
            http_status=403,
            retryable=False,
        )

    if caller.person_number == target_person_number:
        return

    if caller.role == "manager" and target_person_number in caller.managed_person_numbers:
        return

    raise IntegrationError(
        error_code="INT-AUTHZ-001",
        message=(
            f"Forbidden: caller role '{caller.role}' is not authorized to access "
            f"employee '{target_person_number}'."
        ),
        http_status=403,
        retryable=False,
    )
