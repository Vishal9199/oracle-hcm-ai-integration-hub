"""Async Oracle Fusion Cloud HCM REST API Client (works in both 'oracle' and 'mock' modes).

Enterprise resilience & FDE-grade features:
- Pooled async httpx.AsyncClient (reused TCP/TLS connections, closed cleanly on shutdown)
- Real Oracle Fusion headers: REST-Framework-Version: 4, Effective-Of, X-Correlation-Id
- Real Oracle Fusion payload optimization: onlyData=true in oracle mode
- Controlled exponential backoff WITH JITTER for 429 & 503 + HTTP-date/seconds Retry-After parsing
- Lightweight circuit breaker to prevent retry storms during sustained downstream outages
- POST timeout reconciliation (real Fusion: personId+startDate+endDate; mock: IdempotencyKey)
- Primary / latest / effective-date filtering for nested names & assignments
- Explicit pagination truncation reporting (never silently drops records past max_pages)
"""

import asyncio
import email.utils
import logging
import random
import time
from datetime import datetime, timezone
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


def _extract_items(value: Any) -> list[dict[str, Any]]:
    """Normalizes Oracle Fusion expanded child collections (dict with 'items') or raw lists."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("items"), list):
        return value["items"]
    return []


def _parse_retry_after(header_value: str | None, max_delay: float) -> float | None:
    """Parses Retry-After header as numeric seconds OR RFC 7231 HTTP-date."""
    if not header_value:
        return None
    val = header_value.strip()
    if val.replace(".", "", 1).isdigit():
        return min(max(0.0, float(val)), max_delay)
    try:
        dt = email.utils.parsedate_to_datetime(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return min(max(0.0, delta), max_delay)
    except (TypeError, ValueError):
        return None


def _select_best_name(names: list[dict[str, Any]], effective_date: str | None) -> dict[str, Any] | None:
    if not names:
        return None
    target = effective_date
    def score(row: dict[str, Any]) -> tuple[int, int, str]:
        is_global = 1 if row.get("NameType") in (None, "GLOBAL") else 0
        eff_ok = 1
        if target:
            start = row.get("EffectiveStartDate") or "0001-01-01"
            end = row.get("EffectiveEndDate") or "4712-12-31"
            eff_ok = 1 if (start <= target <= end) else 0
        return (eff_ok, is_global, str(row.get("EffectiveStartDate") or ""))
    return max(names, key=score)


def _select_effective_assignments(
    assignments: list[dict[str, Any]], effective_date: str | None
) -> list[dict[str, Any]]:
    if not assignments:
        return []
    filtered = assignments
    if effective_date:
        matching = [
            a
            for a in assignments
            if (a.get("EffectiveStartDate") or "0001-01-01")
            <= effective_date
            <= (a.get("EffectiveEndDate") or "4712-12-31")
        ]
        if matching:
            filtered = matching

    def sort_key(a: dict[str, Any]) -> tuple[int, int, str, int]:
        primary = 1 if a.get("PrimaryAssignmentFlag") in (True, "Y", 1, None) else 0
        latest = 1 if a.get("EffectiveLatestChange") in ("Y", True, None) else 0
        start = str(a.get("EffectiveStartDate") or "")
        seq = int(a.get("EffectiveSequence") or 0)
        return (primary, latest, start, seq)

    return sorted(filtered, key=sort_key, reverse=True)


class CircuitBreaker:
    """Simple state-machine circuit breaker (closed -> open -> half-open)."""

    def __init__(self) -> None:
        self.consecutive_failures: int = 0
        self.opened_at: float | None = None

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        if time.monotonic() - self.opened_at >= settings.circuit_breaker_cooldown_seconds:
            return "half-open"
        return "open"

    def check_allowed(self) -> None:
        if self.state == "open":
            raise IntegrationError(
                error_code="HCM-CIRCUIT-OPEN",
                message="Downstream HCM circuit breaker is open after repeated transient failures. Retry after cooldown.",
                http_status=503,
                retryable=True,
                source="circuit-breaker",
            )

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.opened_at = None

    def record_transient_failure(self) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= settings.circuit_breaker_threshold:
            self.opened_at = time.monotonic()

    def reset(self) -> None:
        self.consecutive_failures = 0
        self.opened_at = None


class OracleHCMClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self.circuit_breaker = CircuitBreaker()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=settings.http_timeout_seconds,
                transport=self._transport,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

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

    def _backoff_delay(self, attempt: int) -> float:
        base = min(
            settings.retry_base_delay_seconds * (2 ** (attempt - 1)),
            settings.retry_max_delay_seconds,
        )
        # Full-jitter smoothing reduces thundering-herd retries
        jitter = random.uniform(0, base * 0.25)
        return min(base + jitter, settings.retry_max_delay_seconds)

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
        reconcile_context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], int, int]:
        self.circuit_breaker.check_allowed()
        url = f"{settings.active_hcm_root}{path}"
        query = dict(params or {})
        if settings.hcm_mode == "oracle" and method == "GET" and "onlyData" not in query:
            query["onlyData"] = "true"

        max_attempts = max(1, settings.retry_max_attempts)
        retry_count = 0
        client = await self._get_client()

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
                self.circuit_breaker.record_transient_failure()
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
                if method == "POST" and reconcile_on_post_timeout:
                    reconciled = await self.reconcile_absence(
                        idempotency_key=idempotency_key,
                        person_id=(reconcile_context or {}).get("person_id"),
                        start_date=(reconcile_context or {}).get("start_date"),
                        end_date=(reconcile_context or {}).get("end_date"),
                        correlation_id=correlation_id,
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
                self.circuit_breaker.record_transient_failure()
                raise IntegrationError(
                    error_code="HCM-NETWORK-503",
                    message=f"Unable to connect to Oracle HCM API: {exc}",
                    http_status=503,
                    retryable=True,
                    source="oracle-hcm-client",
                ) from exc

            duration_ms = (time.perf_counter() - start) * 1000
            if 200 <= resp.status_code < 300:
                self.circuit_breaker.record_success()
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
            if retryable:
                self.circuit_breaker.record_transient_failure()
            err_msg = parse_downstream_error_message(
                resp.text, resp.headers.get("content-type")
            )

            # Retry ONLY on transient 429 or 503 (never 400, 401, 403, 404, 409)
            if retryable and attempt < max_attempts:
                retry_count += 1
                parsed_ra = _parse_retry_after(
                    resp.headers.get("Retry-After"), settings.retry_max_delay_seconds
                )
                delay = parsed_ra if parsed_ra is not None else self._backoff_delay(attempt)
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
                    extra={"delaySeconds": round(delay, 3), "errorCode": error_code},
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
            names = _extract_items(worker.get("names"))
            best_name = _select_best_name(names, effective_date)
            if best_name:
                worker.setdefault("DisplayName", best_name.get("DisplayName"))
                worker.setdefault("FirstName", best_name.get("FirstName"))
                worker.setdefault("LastName", best_name.get("LastName"))
            emails = _extract_items(worker.get("emails"))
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
            wrs = _extract_items(worker.get("workRelationships"))
            return sorted(
                wrs,
                key=lambda w: (1 if w.get("PrimaryFlag") in (True, "Y", 1) else 0, str(w.get("StartDate") or "")),
                reverse=True,
            )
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
                primary_wr = next((w for w in wrs if w.get("PrimaryFlag") in (True, "Y", 1)), wrs[0])
                raw = _extract_items(primary_wr.get("assignments"))
                return _select_effective_assignments(raw, effective_date)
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
            q_filter = (
                f"personId={person_id}"
                if person_id is not None
                else f"personNumber='{person_number}'"
            )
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

    async def reconcile_absence(
        self,
        *,
        idempotency_key: str | None = None,
        person_id: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        correlation_id: str,
    ) -> dict[str, Any] | None:
        """Reconciles POST timeout state using Fusion-compatible keys in oracle mode or IdempotencyKey in mock mode."""
        try:
            if settings.hcm_mode == "oracle" and person_id and start_date and end_date:
                q = f"personId={person_id};startDate='{start_date}';endDate='{end_date}'"
            elif idempotency_key:
                q = f"IdempotencyKey='{idempotency_key}'"
            else:
                return None
            data, _, _ = await self._request(
                "GET",
                "/absences",
                correlation_id=correlation_id,
                operation="reconcile_absence",
                params={"q": q, "limit": 1},
            )
            items = data.get("items", [])
            return items[0] if items else None
        except IntegrationError:
            return None

    async def find_absence_by_idempotency_key(
        self, idempotency_key: str, *, correlation_id: str
    ) -> dict[str, Any] | None:
        return await self.reconcile_absence(
            idempotency_key=idempotency_key, correlation_id=correlation_id
        )

    async def create_absence(
        self,
        payload: dict[str, Any],
        *,
        correlation_id: str,
        idempotency_key: str,
        person_number: str,
        person_id: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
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
            reconcile_context={
                "person_id": person_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

    async def withdraw_absence(
        self,
        absence_id: str | int,
        *,
        comments: str | None,
        correlation_id: str,
        person_number: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = (
            {"absenceStatusCd": "WITHDRAWN", "comments": comments or "Withdrawn via integration hub"}
            if settings.hcm_mode == "oracle"
            else {"AbsenceStatusCd": "WITHDRAWN", "Comments": comments or "Withdrawn via integration hub"}
        )
        data, _, _ = await self._request(
            "PATCH",
            f"/absences/{absence_id}",
            correlation_id=correlation_id,
            operation="withdraw_absence",
            json_body=body,
            person_number=person_number,
        )
        return data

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
    ) -> tuple[list[dict[str, Any]], int, bool]:
        """Multi-page pagination returning (workers, pages_fetched, truncated)."""
        collected: list[dict[str, Any]] = []
        offset = 0
        pages_fetched = 0
        has_more = True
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
            has_more = bool(data.get("hasMore", False))
            if not has_more or not items:
                has_more = False
                break
            offset += page_size
        return collected, pages_fetched, has_more


hcm_client = OracleHCMClient()
