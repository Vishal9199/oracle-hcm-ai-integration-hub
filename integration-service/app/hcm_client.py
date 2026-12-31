"""Async Oracle Fusion Cloud HCM REST API Client (works in both 'oracle' and 'mock' modes).

Implements enterprise resilience patterns equivalent to OIC Scope / Fault Handling:
- Real Oracle Fusion headers: REST-Framework-Version: 4, Effective-Of, X-Correlation-Id
- Real Oracle Fusion payload optimization: onlyData=true in oracle mode
- Controlled exponential backoff retry ONLY for transient 429 & 503 (never 400/401/403/404/409)
- POST timeout reconciliation: checks existing transaction by Idempotency-Key before failing/resubmitting
- Multi-page pagination traversal (hasMore + limit + offset)
- Normalized error translation supporting Oracle Fusion RFC-7807 o:errorDetails
"""

import asyncio
import logging
import time
from typing import Any
import httpx
from app.config import settings
from app.errors import (
    IntegrationError,
    classify_http_status,
    parse_downstream_error_message,
)
from app.logging_config import log_event
from app.oauth_client import auth_provider

logger = logging.getLogger("integration_service.hcm_client")


class OracleHCMClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=settings.http_timeout_seconds,
            transport=self._transport,
        )

    def _base_headers(
        self,
        correlation_id: str,
        auth_headers: dict[str, str],
        *,
        effective_date: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Correlation-Id": correlation_id,
            "REST-Framework-Version": settings.oracle_hcm_rest_framework_version,
            **auth_headers,
        }
        if effective_date:
            headers["Effective-Of"] = f"RangeMode=UPDATE;RangeStartDate={effective_date}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        correlation_id: str,
        operation: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        effective_date: str | None = None,
        idempotency_key: str | None = None,
        person_number: str | None = None,
        reconcile_on_post_timeout: bool = False,
    ) -> tuple[dict[str, Any], int, int]:
        """Executes an HTTP call with controlled retry & returns (json, status_code, retry_count)."""
        url = f"{settings.active_hcm_root}{path}"
        query = dict(params or {})
        if settings.hcm_mode == "oracle" and method == "GET" and "onlyData" not in query:
            query["onlyData"] = "true"

        max_attempts = max(1, settings.retry_max_attempts)
        retry_count = 0

        async with self._build_client() as client:
            for attempt in range(1, max_attempts + 1):
                auth_headers = await auth_provider.get_auth_headers(client, correlation_id)
                headers = self._base_headers(
                    correlation_id,
                    auth_headers,
                    effective_date=effective_date,
                    idempotency_key=idempotency_key,
                )
                start = time.perf_counter()
                try:
                    resp = await client.request(
                        method, url, params=query, json=json_body, headers=headers
                    )
                except httpx.TimeoutException as exc:
                    duration_ms = (time.perf_counter() - start) * 1000
                    log_event(
                        logger,
                        "hcm_timeout",
                        correlation_id=correlation_id,
                        operation=operation,
                        person_number=person_number,
                        duration_ms=duration_ms,
                        retry_count=retry_count,
                        level=logging.WARNING,
                        extra={"method": method, "path": path, "attempt": attempt},
                    )
                    # CRITICAL: Never blindly retry POST on timeout without reconciling state first!
                    if method == "POST" and reconcile_on_post_timeout and idempotency_key:
                        reconciled = await self.find_absence_by_idempotency_key(
                            idempotency_key, correlation_id=correlation_id
                        )
                        if reconciled:
                            log_event(
                                logger,
                                "hcm_post_timeout_reconciled",
                                correlation_id=correlation_id,
                                operation=operation,
                                person_number=person_number,
                                extra={"idempotencyKey": idempotency_key, "outcome": "found_existing"},
                            )
                            return reconciled, 200, retry_count
                        raise IntegrationError(
                            error_code="HCM-TIMEOUT-RECONCILE",
                            message=(
                                "POST timed out and reconciliation found no persisted transaction yet. "
                                "Verify status in HCM before retrying with the same Idempotency-Key."
                            ),
                            http_status=504,
                            retryable=False,
                            source="oracle-hcm-client",
                            details={"idempotencyKey": idempotency_key, "reconciled": False},
                        ) from exc

                    if attempt < max_attempts:
                        retry_count += 1
                        await asyncio.sleep(self._backoff_delay(attempt))
                        continue
                    raise IntegrationError(
                        error_code="HCM-TIMEOUT-504",
                        message=f"Oracle HCM API timed out after {attempt} attempt(s)",
                        http_status=504,
                        retryable=True,
                        source="oracle-hcm-client",
                    ) from exc
                except httpx.RequestError as exc:
                    raise IntegrationError(
                        error_code="HCM-NETWORK-503",
                        message=f"Unable to connect to Oracle HCM API: {exc}",
                        http_status=503,
                        retryable=True,
                        source="oracle-hcm-client",
                    ) from exc

                duration_ms = (time.perf_counter() - start) * 1000
                if 200 <= resp.status_code < 300:
                    log_event(
                        logger,
                        "hcm_call_success",
                        correlation_id=correlation_id,
                        operation=operation,
                        person_number=person_number,
                        status=resp.status_code,
                        duration_ms=duration_ms,
                        retry_count=retry_count,
                        extra={"method": method, "path": path, "mode": settings.hcm_mode},
                    )
                    return resp.json(), resp.status_code, retry_count

                error_code, retryable = classify_http_status(resp.status_code)
                err_msg = parse_downstream_error_message(
                    resp.text, resp.headers.get("content-type")
                )

                # Retry ONLY on transient 429 or 503 (never 400, 401, 403, 404, 409)
                if retryable and attempt < max_attempts:
                    retry_count += 1
                    retry_after = resp.headers.get("Retry-After")
                    delay = (
                        min(float(retry_after), settings.retry_max_delay_seconds)
                        if retry_after and retry_after.replace(".", "", 1).isdigit()
                        else self._backoff_delay(attempt)
                    )
                    log_event(
                        logger,
                        "hcm_call_retry",
                        correlation_id=correlation_id,
                        operation=operation,
                        person_number=person_number,
                        status=resp.status_code,
                        duration_ms=duration_ms,
                        retry_count=retry_count,
                        level=logging.WARNING,
                        extra={"delaySeconds": delay, "errorCode": error_code},
                    )
                    await asyncio.sleep(delay)
                    continue

                log_event(
                    logger,
                    "hcm_call_failed",
                    correlation_id=correlation_id,
                    operation=operation,
                    person_number=person_number,
                    status=resp.status_code,
                    duration_ms=duration_ms,
                    retry_count=retry_count,
                    level=logging.ERROR,
                    extra={"errorCode": error_code, "retryable": retryable},
                )
                raise IntegrationError(
                    error_code=error_code,
                    message=err_msg,
                    http_status=resp.status_code,
                    retryable=retryable,
                    source="oracle-hcm-api" if settings.hcm_mode == "oracle" else "mock-hcm-api",
                )

        raise IntegrationError(
            error_code="HCM-EXHAUSTED-503",
            message="Retry budget exhausted",
            http_status=503,
            retryable=True,
        )

    def _backoff_delay(self, attempt: int) -> float:
        return min(
            settings.retry_base_delay_seconds * (2 ** (attempt - 1)),
            settings.retry_max_delay_seconds,
        )

    async def get_worker_by_person_number(
        self, person_number: str, *, correlation_id: str, effective_date: str | None = None
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"q": f"PersonNumber='{person_number}'", "limit": 1}
        if settings.hcm_mode == "oracle":
            params["expand"] = "names,emails,workRelationships.assignments"
        data, _, _ = await self._request(
            "GET",
            "/workers",
            correlation_id=correlation_id,
            operation="get_worker_by_person_number",
            params=params,
            effective_date=effective_date,
            person_number=person_number,
        )
        items = data.get("items", [])
        if not items:
            raise IntegrationError(
                error_code="HCM-NOTFOUND-404",
                message=f"Worker with PersonNumber '{person_number}' not found",
                http_status=404,
                retryable=False,
            )
        worker = items[0]
        if settings.hcm_mode == "oracle":
            # Flatten Oracle Fusion nested child collections (names, emails) cleanly
            names = _extract_items(worker.get("names"))
            emails = _extract_items(worker.get("emails"))
            if names:
                n = names[0]
                worker.setdefault("DisplayName", n.get("DisplayName"))
                worker.setdefault("FirstName", n.get("FirstName"))
                worker.setdefault("LastName", n.get("LastName"))
            if emails:
                primary_email = next((e for e in emails if e.get("PrimaryFlag")), emails[0])
                worker.setdefault("WorkEmail", primary_email.get("EmailAddress"))
        return worker

    async def get_work_relationships(
        self,
        person_id: int,
        *,
        correlation_id: str,
        person_number: str | None = None,
        worker: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if settings.hcm_mode == "oracle" and worker and "workRelationships" in worker:
            return _extract_items(worker.get("workRelationships"))
        data, _, _ = await self._request(
            "GET",
            f"/workers/{person_id}/child/workRelationships",
            correlation_id=correlation_id,
            operation="get_work_relationships",
            person_number=person_number,
        )
        return data.get("items", [])

    async def get_assignments(
        self,
        person_id: int,
        *,
        correlation_id: str,
        effective_date: str | None = None,
        person_number: str | None = None,
        worker: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if settings.hcm_mode == "oracle" and worker and "workRelationships" in worker:
            wrs = _extract_items(worker.get("workRelationships"))
            if wrs:
                primary_wr = next((w for w in wrs if w.get("PrimaryFlag")), wrs[0])
                return _extract_items(primary_wr.get("assignments"))
            return []
        params: dict[str, Any] = {}
        if effective_date and settings.hcm_mode == "mock":
            params["effectiveDate"] = effective_date
        data, _, _ = await self._request(
            "GET",
            f"/workers/{person_id}/child/assignments",
            correlation_id=correlation_id,
            operation="get_assignments",
            params=params,
            effective_date=effective_date,
            person_number=person_number,
        )
        return data.get("items", [])

    async def get_absences(
        self,
        person_number: str,
        *,
        correlation_id: str,
        person_id: int | None = None,
    ) -> list[dict[str, Any]]:
        q_filter = (
            f"personId={person_id}"
            if (settings.hcm_mode == "oracle" and person_id is not None)
            else f"PersonNumber='{person_number}'"
        )
        data, _, _ = await self._request(
            "GET",
            "/absences",
            correlation_id=correlation_id,
            operation="get_absences",
            params={"q": q_filter, "limit": 50},
            person_number=person_number,
        )
        return data.get("items", [])

    async def get_absence_balances(
        self,
        person_number: str,
        *,
        correlation_id: str,
        person_id: int | None = None,
    ) -> list[dict[str, Any]]:
        if settings.hcm_mode == "oracle":
            q_filter = f"personId={person_id}" if person_id is not None else f"personNumber='{person_number}'"
            data, _, _ = await self._request(
                "GET",
                "/planBalances",
                correlation_id=correlation_id,
                operation="get_plan_balances",
                params={"q": q_filter, "limit": 50},
                person_number=person_number,
            )
            return data.get("items", [])
        data, _, _ = await self._request(
            "GET",
            "/absenceBalances",
            correlation_id=correlation_id,
            operation="get_absence_balances",
            params={"q": f"PersonNumber='{person_number}'"},
            person_number=person_number,
        )
        return data.get("items", [])

    async def find_absence_by_idempotency_key(
        self, idempotency_key: str, *, correlation_id: str
    ) -> dict[str, Any] | None:
        try:
            data, _, _ = await self._request(
                "GET",
                "/absences",
                correlation_id=correlation_id,
                operation="reconcile_absence_by_idempotency_key",
                params={"q": f"IdempotencyKey='{idempotency_key}'", "limit": 1},
            )
            items = data.get("items", [])
            return items[0] if items else None
        except IntegrationError:
            return None

    async def create_absence(
        self,
        payload: dict[str, Any],
        *,
        correlation_id: str,
        idempotency_key: str,
        person_number: str,
    ) -> tuple[dict[str, Any], int, int]:
        return await self._request(
            "POST",
            "/absences",
            correlation_id=correlation_id,
            operation="create_absence",
            json_body=payload,
            idempotency_key=idempotency_key,
            person_number=person_number,
            reconcile_on_post_timeout=True,
        )

    async def get_goals(
        self, person_number: str, *, correlation_id: str
    ) -> list[dict[str, Any]]:
        endpoint = "/performanceGoals" if settings.hcm_mode == "oracle" else "/goals"
        data, _, _ = await self._request(
            "GET",
            endpoint,
            correlation_id=correlation_id,
            operation="get_goals",
            params={"q": f"PersonNumber='{person_number}'", "limit": 50},
            person_number=person_number,
        )
        return data.get("items", [])

    async def get_learning_records(
        self, person_number: str, *, correlation_id: str
    ) -> list[dict[str, Any]]:
        q_filter = (
            f"assignedToNumber='{person_number}'"
            if settings.hcm_mode == "oracle"
            else f"PersonNumber='{person_number}'"
        )
        data, _, _ = await self._request(
            "GET",
            "/learnerLearningRecords",
            correlation_id=correlation_id,
            operation="get_learning_records",
            params={"q": q_filter, "limit": 50},
            person_number=person_number,
        )
        return data.get("items", [])

    async def get_documents(
        self, person_number: str, *, correlation_id: str
    ) -> list[dict[str, Any]]:
        data, _, _ = await self._request(
            "GET",
            "/documentRecords",
            correlation_id=correlation_id,
            operation="get_documents",
            params={"q": f"PersonNumber='{person_number}'", "limit": 50},
            person_number=person_number,
        )
        return data.get("items", [])

    async def get_all_workers_paginated(
        self, *, correlation_id: str, page_size: int = 50, max_pages: int = 10
    ) -> tuple[list[dict[str, Any]], int]:
        """Demonstrates multi-page pagination over 100+ worker records (OIC While loop equivalent)."""
        collected: list[dict[str, Any]] = []
        offset = 0
        pages_fetched = 0
        while pages_fetched < max_pages:
            data, _, _ = await self._request(
                "GET",
                "/workers",
                correlation_id=correlation_id,
                operation="get_all_workers_paginated",
                params={"limit": page_size, "offset": offset},
            )
            items = data.get("items", [])
            collected.extend(items)
            pages_fetched += 1
            if not data.get("hasMore", False) or not items:
                break
            offset += page_size
        return collected, pages_fetched


def _extract_items(value: Any) -> list[dict[str, Any]]:
    """Normalizes Oracle Fusion expanded child collections (dict with 'items') or raw lists."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("items"), list):
        return value["items"]
    return []


hcm_client = OracleHCMClient()
