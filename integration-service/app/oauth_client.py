"""OAuth 2.0 & Authentication Manager for Oracle Fusion Cloud HCM & Mock Mode.

Supports:
1. oauth_client_credentials : RFC 6749 client_credentials (works with Oracle IAM/IDCS & mock)
2. oauth_jwt_assertion      : RS256 JWT User Assertion (recommended Oracle Fusion HCM pattern!)
3. basic                    : HTTP Basic Auth (non-prod connectivity checks only)

Caches bearer tokens in memory and refreshes 60 seconds before expiration.
"""

import logging
import time
from pathlib import Path
import httpx
import jwt
from app.config import settings
from app.errors import IntegrationError
from app.logging_config import log_event

logger = logging.getLogger("integration_service.oauth")


class OracleAuthProvider:
    def __init__(self) -> None:
        self._cached_token: str | None = None
        self._expires_at: float = 0.0

    def clear_cache(self) -> None:
        self._cached_token = None
        self._expires_at = 0.0

    async def get_auth_headers(
        self, client: httpx.AsyncClient, correlation_id: str
    ) -> dict[str, str]:
        if settings.hcm_mode == "oracle" and settings.oracle_auth_mode == "basic":
            import base64

            creds = f"{settings.oracle_basic_username}:{settings.oracle_basic_password}"
            encoded = base64.b64encode(creds.encode("utf-8")).decode("ascii")
            log_event(
                logger,
                "oracle_basic_auth_used",
                correlation_id=correlation_id,
                level=logging.WARNING,
                extra={"note": "Use OAuth 2.0 (JWT Assertion or Client Credentials) in production"},
            )
            return {"Authorization": f"Basic {encoded}"}

        token = await self._get_or_refresh_token(client, correlation_id)
        return {"Authorization": f"Bearer {token}"}

    async def _get_or_refresh_token(
        self, client: httpx.AsyncClient, correlation_id: str
    ) -> str:
        now = time.time()
        if self._cached_token and now < (self._expires_at - 60):
            return self._cached_token

        token_url = settings.active_token_url
        if not token_url:
            raise IntegrationError(
                error_code="ORACLE-OAUTH-CONFIG",
                message="ORACLE_OAUTH_TOKEN_URL is required when HCM_MODE=oracle with OAuth",
                http_status=500,
                retryable=False,
            )

        if settings.hcm_mode == "oracle" and settings.oracle_auth_mode == "oauth_jwt_assertion":
            form_data = self._build_jwt_assertion_form()
        else:
            client_id = (
                settings.oracle_oauth_client_id
                if settings.hcm_mode == "oracle"
                else settings.mock_oauth_client_id
            )
            client_secret = (
                settings.oracle_oauth_client_secret
                if settings.hcm_mode == "oracle"
                else settings.mock_oauth_client_secret
            )
            form_data = {
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            }
            if settings.hcm_mode == "oracle" and settings.oracle_oauth_scope:
                form_data["scope"] = settings.oracle_oauth_scope

        try:
            resp = await client.post(
                token_url,
                data=form_data,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-Correlation-Id": correlation_id,
                },
            )
        except httpx.RequestError as exc:
            raise IntegrationError(
                error_code="ORACLE-OAUTH-UNREACHABLE",
                message=f"Unable to reach OAuth token endpoint: {exc}",
                http_status=503,
                retryable=True,
                source="oauth-provider",
            ) from exc

        if resp.status_code != 200:
            raise IntegrationError(
                error_code="ORACLE-OAUTH-FAILED",
                message=f"OAuth token exchange failed with HTTP {resp.status_code}",
                http_status=401 if resp.status_code in (400, 401) else resp.status_code,
                retryable=resp.status_code in (429, 503),
                source="oauth-provider",
            )

        data = resp.json()
        access_token = data.get("access_token")
        expires_in = int(data.get("expires_in", 3600))
        if not access_token:
            raise IntegrationError(
                error_code="ORACLE-OAUTH-INVALID",
                message="OAuth token response did not include access_token",
                http_status=502,
                retryable=False,
                source="oauth-provider",
            )

        self._cached_token = access_token
        self._expires_at = time.time() + expires_in
        log_event(
            logger,
            "oauth_token_acquired",
            correlation_id=correlation_id,
            extra={"mode": settings.hcm_mode, "authMode": settings.oracle_auth_mode, "expiresIn": expires_in},
        )
        return access_token

    def _build_jwt_assertion_form(self) -> dict[str, str]:
        """Builds an Oracle IAM/IDCS RS256 JWT User Assertion grant payload."""
        key_path = Path(settings.oracle_oauth_private_key_path)
        if not settings.oracle_oauth_private_key_path or not key_path.exists():
            raise IntegrationError(
                error_code="ORACLE-OAUTH-KEY-MISSING",
                message="ORACLE_OAUTH_PRIVATE_KEY_PATH must point to a valid RSA private key PEM file",
                http_status=500,
                retryable=False,
            )
        private_key = key_path.read_text(encoding="utf-8")
        now = int(time.time())
        claims = {
            "iss": settings.oracle_oauth_client_id,
            "sub": settings.oracle_oauth_jwt_subject,
            "aud": ["https://identity.oraclecloud.com/"],
            "iat": now,
            "exp": now + 300,
            "jti": f"{now}-{settings.oracle_oauth_client_id}",
        }
        headers = {"kid": settings.oracle_oauth_jwt_key_id} if settings.oracle_oauth_jwt_key_id else {}
        assertion = jwt.encode(claims, private_key, algorithm="RS256", headers=headers)
        form = {
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
            "client_id": settings.oracle_oauth_client_id,
            "client_secret": settings.oracle_oauth_client_secret,
        }
        if settings.oracle_oauth_scope:
            form["scope"] = settings.oracle_oauth_scope
        return form


auth_provider = OracleAuthProvider()
