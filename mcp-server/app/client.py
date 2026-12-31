"""Thin async HTTP client forwarding MCP tool invocations to either:
- local integration-service (ORCHESTRATION_MODE=local), OR
- live Oracle Integration Cloud REST Triggers (ORCHESTRATION_MODE=oic).

Keeps the MCP server thin: all orchestration, retry, RBAC, and HCM logic stays
in the integration / OIC layer.
"""

import base64
import time
import uuid
from typing import Any
import httpx
from app.config import settings


class IntegrationClientError(Exception):
    def __init__(self, payload: dict[str, Any], status_code: int) -> None:
        super().__init__(payload.get("message", f"HTTP {status_code}"))
        self.payload = payload
        self.status_code = status_code


class OrchestrationClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._oic_token: str | None = None
        self._oic_token_expires_at: float = 0.0

    async def _resolve_auth_header(
        self, client: httpx.AsyncClient, caller_token: str | None
    ) -> dict[str, str]:
        if settings.orchestration_mode == "oic":
            if settings.oic_auth_mode == "basic":
                creds = f"{settings.oic_basic_username}:{settings.oic_basic_password}"
                encoded = base64.b64encode(creds.encode("utf-8")).decode("ascii")
                return {"Authorization": f"Basic {encoded}"}
            token = await self._get_oic_token(client)
            return {"Authorization": f"Bearer {token}"}

        token = caller_token or settings.mcp_default_caller_token
        if not token:
            return {}
        return {"Authorization": f"Bearer {token}"}

    async def _get_oic_token(self, client: httpx.AsyncClient) -> str:
        if self._oic_token and time.time() < (self._oic_token_expires_at - 60):
            return self._oic_token
        form = {
            "grant_type": "client_credentials",
            "client_id": settings.oic_oauth_client_id,
            "client_secret": settings.oic_oauth_client_secret,
        }
        if settings.oic_oauth_scope:
            form["scope"] = settings.oic_oauth_scope
        resp = await client.post(
            settings.oic_oauth_token_url,
            data=form,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        data = resp.json()
        self._oic_token = data["access_token"]
        self._oic_token_expires_at = time.time() + int(data.get("expires_in", 3600))
        return self._oic_token

    async def invoke(
        self,
        operation: str,
        payload: dict[str, Any],
        *,
        caller_token: str | None = None,
        correlation_id: str | None = None,
        idempotency_key: str | None = None,
        method: str = "POST",
        path_params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = settings.resolve_endpoint(operation, path_params=path_params)
        corr_id = correlation_id or str(uuid.uuid4())
        async with httpx.AsyncClient(
            timeout=settings.http_timeout_seconds, transport=self._transport
        ) as client:
            auth_header = await self._resolve_auth_header(client, caller_token)
            headers = {
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-Correlation-Id": corr_id,
                **auth_header,
            }
            if idempotency_key:
                headers["Idempotency-Key"] = idempotency_key

            try:
                resp = await client.request(method, url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                raise IntegrationClientError(
                    {
                        "errorCode": "MCP-DOWNSTREAM-TIMEOUT",
                        "message": f"Orchestration endpoint timed out after {settings.http_timeout_seconds}s",
                        "httpStatus": 504,
                        "correlationId": corr_id,
                        "retryable": False,
                        "source": "mcp-server",
                    },
                    504,
                ) from exc
            except httpx.RequestError as exc:
                raise IntegrationClientError(
                    {
                        "errorCode": "MCP-DOWNSTREAM-UNREACHABLE",
                        "message": f"Unable to reach orchestration layer: {exc}",
                        "httpStatus": 503,
                        "correlationId": corr_id,
                        "retryable": True,
                        "source": "mcp-server",
                    },
                    503,
                ) from exc
            if 200 <= resp.status_code < 300:
                return resp.json()

            try:
                err_payload = resp.json()
            except ValueError:
                err_payload = {
                    "errorCode": f"INT-HTTP-{resp.status_code}",
                    "message": resp.text[:400] or f"Downstream HTTP {resp.status_code}",
                    "httpStatus": resp.status_code,
                    "correlationId": corr_id,
                    "retryable": resp.status_code in (429, 503),
                }
            raise IntegrationClientError(err_payload, resp.status_code)


orchestration_client = OrchestrationClient()
