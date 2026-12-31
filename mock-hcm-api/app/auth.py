"""Mock OAuth 2.0 token issuance and HMAC-SHA256 bearer verification.

Simulates Oracle IAM/IDCS OAuth 2.0 for offline development ONLY.
Separates Authentication (valid, unexpired bearer token) from Authorization
(scopes/roles evaluated by the integration layer).
"""

import base64
import hashlib
import hmac
import json
import time
from typing import Any
from fastapi import Header
from app.config import settings
from app.errors import HCMMockError

# Predefined demo personas (mirrors Fusion HCM user roles & data security)
DEMO_USERS: dict[str, dict[str, Any]] = {
    "100100": {
        "sub": "aarav.sharma@enterprise.example",
        "personNumber": "100100",
        "role": "employee",
        "scope": "hcm.read hcm.absence.write",
        "managedPersonNumbers": [],
    },
    "100010": {
        "sub": "priya.nair@enterprise.example",
        "personNumber": "100010",
        "role": "manager",
        "scope": "hcm.read hcm.absence.write hcm.team.read",
        "managedPersonNumbers": ["100100", "100101", "100102", "100103", "100104"],
    },
    "100001": {
        "sub": "hr.admin@enterprise.example",
        "personNumber": "100001",
        "role": "admin",
        "scope": "hcm.read hcm.write hcm.admin",
        "managedPersonNumbers": [],
    },
}


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(
    claims: dict[str, Any], ttl_seconds: int | None = None
) -> tuple[str, int]:
    now = int(time.time())
    expires_in = ttl_seconds if ttl_seconds is not None else settings.app_jwt_ttl_seconds
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "iss": settings.app_jwt_issuer,
        "aud": settings.app_jwt_audience,
        "iat": now,
        "exp": now + expires_in,
        **claims,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(
        settings.app_jwt_secret.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    token = f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"
    return token, expires_in


def verify_access_token(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise HCMMockError(
            error_code="HCM-AUTH-001",
            message="Malformed bearer token",
            http_status=401,
            retryable=False,
        )
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(
            settings.app_jwt_secret.encode("utf-8"), signing_input, hashlib.sha256
        ).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise HCMMockError(
            error_code="HCM-AUTH-002",
            message="Invalid bearer token signature",
            http_status=401,
            retryable=False,
        )
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HCMMockError(
            error_code="HCM-AUTH-001",
            message="Unable to decode bearer token payload",
            http_status=401,
            retryable=False,
        ) from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise HCMMockError(
            error_code="HCM-AUTH-003",
            message="Bearer token has expired",
            http_status=401,
            retryable=False,
        )
    if payload.get("aud") != settings.app_jwt_audience:
        raise HCMMockError(
            error_code="HCM-AUTH-004",
            message="Bearer token audience mismatch",
            http_status=401,
            retryable=False,
        )
    return payload


async def require_hcm_auth(
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HCMMockError(
            error_code="HCM-AUTH-000",
            message="Missing or invalid Authorization Bearer header",
            http_status=401,
            retryable=False,
        )
    token = authorization[len("Bearer ") :].strip()
    return verify_access_token(token)
