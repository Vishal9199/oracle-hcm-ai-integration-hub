"""Oracle Fusion Cloud HCM Connector wrapping existing integration-service OracleHCMClient.

Conforms to EnterpriseConnector without rewriting existing tested Fusion/OAuth/retry logic.
Maps Oracle-specific terminology strictly inside this adapter into canonical entities:
Employee, Assignment, Leave, Goal, LearningRecord, Document.
"""

import time
from typing import Any
import httpx
from agentfabric.connectors.base import (
    ConnectorResult,
    EnterpriseConnector,
    HealthResult,
)
from agentfabric.domain import (
    AccessMode,
    Capability,
    Connection,
    ConnectionStatus,
    Connector,
    LifecycleStatus,
)

ORACLE_CAPABILITY_SPECS: list[tuple[str, str, str, AccessMode]] = [
    ("get_employee", "Employee", "Retrieve canonical employee profile (supports effective_date)", AccessMode.READ),
    ("get_assignment", "Assignment", "Retrieve effective-dated employee assignment", AccessMode.READ),
    ("get_leave_balance", "Leave", "Retrieve employee leave balances and absence history", AccessMode.READ),
    ("create_leave", "Leave", "Submit a leave/absence request with idempotency & reconciliation", AccessMode.WRITE),
    ("withdraw_leave", "Leave", "Withdraw an existing absence record", AccessMode.WRITE),
    ("get_goals", "Goal", "Retrieve employee performance/development goals", AccessMode.READ),
    ("get_learning_records", "LearningRecord", "Retrieve assigned and completed learning records", AccessMode.READ),
    ("get_documents", "Document", "Retrieve HR document record metadata", AccessMode.READ),
]

ORACLE_RESOURCES = [
    "workers",
    "emps",
    "absences",
    "planBalances",
    "performanceGoals",
    "goalPlans",
    "learnerLearningRecords",
    "documentRecords",
]


class OracleHCMConnector(EnterpriseConnector):
    """Wraps a real/mock OracleHCMClient behind the vendor-agnostic EnterpriseConnector interface."""

    def __init__(self, client: Any = None, *, is_mock: bool = False) -> None:
        self._client = client
        self._is_mock = is_mock

    def _ensure_client(self) -> Any:
        if self._client is None:
            import sys
            from pathlib import Path

            int_root = str(Path(__file__).resolve().parents[3] / "integration-service")
            if int_root not in sys.path:
                sys.path.insert(0, int_root)
            from app.hcm_client import OracleHCMClient  # type: ignore[import-not-found]

            self._client = OracleHCMClient()
        return self._client

    @property
    def metadata(self) -> Connector:
        return Connector(
            connector_id="oracle_hcm",
            vendor="Oracle Fusion Cloud HCM",
            display_name="Oracle Fusion HCM Connector",
            version="1.0.0",
            supported_entities=["Employee", "Assignment", "Leave", "Goal", "LearningRecord", "Document"],
            supported_operations=[c[0] for c in ORACLE_CAPABILITY_SPECS],
            is_mock=self._is_mock,
        )

    def capabilities(self) -> list[Capability]:
        return [
            Capability(
                capability_id=f"oracle_hcm.{name}",
                connector_id="oracle_hcm",
                name=name,
                description=desc,
                entity=entity,
                access_mode=mode,
                lifecycle_status=LifecycleStatus.PUBLISHED,
                source="connector_metadata",
            )
            for name, entity, desc, mode in ORACLE_CAPABILITY_SPECS
        ]

    async def discover(self, connection: Connection) -> list[dict[str, Any]]:
        return [{"resource": r, "base_url": connection.base_url} for r in ORACLE_RESOURCES]

    async def describe(self, connection: Connection, resource: str) -> dict[str, Any]:
        endpoint = f"{connection.base_url.rstrip('/')}/hcmRestApi/resources/11.13.18.05/{resource}/describe"
        if not self._is_mock:
            client = self._ensure_client()
            try:
                data, status_code, _ = await client._request(
                    "GET", f"/{resource}/describe", correlation_id="af-describe", operation=f"describe:{resource}"
                )
                return {"connector_id": "oracle_hcm", "resource": resource, "endpoint": endpoint, "supported": status_code == 200, "live": True, "schema_keys": list(data.keys())[:20]}
            except Exception as exc:
                return {"connector_id": "oracle_hcm", "resource": resource, "endpoint": endpoint, "supported": False, "live": True, "error": str(exc)}
        return {"connector_id": "oracle_hcm", "resource": resource, "endpoint": endpoint, "supported": resource in ORACLE_RESOURCES, "live": False}

    async def authenticate(self, connection: Connection) -> bool:
        client = self._ensure_client()
        try:
            async with httpx.AsyncClient(timeout=10.0) as hc:
                _ = await client._get_client()
                return bool(connection.base_url) and hc is not None
        except Exception:
            return False

    async def health_check(self, connection: Connection) -> HealthResult:
        t0 = time.perf_counter()
        client = self._ensure_client()
        cb_state = getattr(getattr(client, "circuit_breaker", None), "state", "closed")
        status = ConnectionStatus.DEGRADED if cb_state == "open" else ConnectionStatus.CONNECTED
        return HealthResult(
            connector_id="oracle_hcm",
            status=status,
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            details={"circuit_breaker": cb_state, "base_url": connection.base_url, "is_mock": self._is_mock},
        )

    def normalize(self, entity: str, raw: dict[str, Any]) -> dict[str, Any]:
        """Normalizes Oracle Fusion / mock fields into canonical AgentFabric ontology."""
        def pick(*keys: str) -> Any:
            for k in keys:
                if k in raw and raw[k] is not None:
                    return raw[k]
            return None

        if entity == "Employee":
            return {
                "entity": "Employee",
                "employee_id": pick("PersonNumber", "employeeNumber", "employee_id"),
                "full_name": pick("DisplayName", "displayName", "full_name"),
                "email": pick("WorkEmail", "workEmail", "email"),
                "department": pick("DepartmentName", "departmentName", "department"),
                "job_title": pick("JobName", "JobCode", "jobName", "job_title"),
                "employment_status": pick("AssignmentStatusType", "assignmentStatus", "employment_status"),
                "work_location": pick("LocationName", "LocationCode", "locationName", "work_location"),
                "manager": pick("ManagerName", "managerName", "manager"),
                "effective_from": pick("EffectiveStartDate", "effectiveStartDate", "effective_from"),
                "effective_to": pick("EffectiveEndDate", "effectiveEndDate", "effective_to"),
            }
        if entity == "Leave":
            return {
                "entity": "Leave",
                "leave_id": pick("PersonAbsenceEntryId", "personAbsenceEntryId", "absenceEntryId", "leave_id"),
                "employee_id": pick("PersonNumber", "personNumber", "employeeNumber", "employee_id"),
                "leave_type": pick("AbsenceType", "absenceType", "leave_type"),
                "start_date": pick("StartDate", "startDate", "start_date"),
                "end_date": pick("EndDate", "endDate", "end_date"),
                "duration_days": pick("DurationDays", "duration", "durationDays", "duration_days"),
                "status": pick("AbsenceStatusCd", "absenceStatusCd", "absenceStatus", "status"),
                "approval_status": pick("ApprovalStatusCd", "approvalStatusCd", "approvalStatus", "approval_status"),
            }
        return {"entity": entity, **raw}

    async def search(
        self,
        connection: Connection,
        entity: str,
        filters: dict[str, Any],
        *,
        limit: int = 25,
        offset: int = 0,
        correlation_id: str = "",
    ) -> ConnectorResult:
        client = self._ensure_client()
        if entity == "Employee":
            workers, pages, truncated = await client.get_all_workers_paginated(
                correlation_id=correlation_id or "af-search", page_size=limit
            )
            return ConnectorResult(
                success=True,
                connector_id="oracle_hcm",
                operation="search:Employee",
                data=[self.normalize("Employee", w) for w in workers[:limit]],
                metadata={"pages_fetched": pages, "truncated": truncated},
            )
        return ConnectorResult(
            success=False,
            connector_id="oracle_hcm",
            operation=f"search:{entity}",
            status_code=400,
            error_code="CONN-UNSUPPORTED",
            error_message=f"Search not implemented for entity '{entity}'",
        )

    async def get(
        self,
        connection: Connection,
        entity: str,
        entity_id: str,
        *,
        effective_date: str | None = None,
        correlation_id: str = "",
    ) -> ConnectorResult:
        return await self.execute(
            connection,
            "get_employee" if entity == "Employee" else f"get_{entity.lower()}",
            {"employee_id": entity_id, "effective_date": effective_date},
            correlation_id=correlation_id,
        )

    async def execute(
        self,
        connection: Connection,
        capability_name: str,
        arguments: dict[str, Any],
        *,
        correlation_id: str = "",
        idempotency_key: str | None = None,
    ) -> ConnectorResult:
        client = self._ensure_client()
        corr = correlation_id or "af-oracle-exec"
        emp_id = str(arguments.get("employee_id") or arguments.get("personNumber") or "")
        eff_date = arguments.get("effective_date") or arguments.get("effectiveDate")

        try:
            if capability_name == "get_employee":
                worker = await client.get_worker_by_person_number(
                    emp_id, correlation_id=corr, effective_date=eff_date
                )
                asgs = await client.get_assignments(
                    int(worker["PersonId"]), correlation_id=corr, effective_date=eff_date, person_number=emp_id, worker=worker
                )
                merged = {**worker, **(asgs[0] if asgs else {})}
                return ConnectorResult(
                    success=True,
                    connector_id="oracle_hcm",
                    operation=capability_name,
                    data=self.normalize("Employee", merged),
                )
            if capability_name == "get_assignment":
                worker = await client.get_worker_by_person_number(
                    emp_id, correlation_id=corr, effective_date=eff_date
                )
                asgs = await client.get_assignments(
                    int(worker["PersonId"]), correlation_id=corr, effective_date=eff_date, person_number=emp_id, worker=worker
                )
                merged = {**worker, **(asgs[0] if asgs else {})}
                return ConnectorResult(
                    success=True,
                    connector_id="oracle_hcm",
                    operation=capability_name,
                    data=self.normalize("Employee", merged),
                )
            if capability_name == "get_leave_balance":
                worker = await client.get_worker_by_person_number(emp_id, correlation_id=corr)
                pid = int(worker["PersonId"])
                balances = await client.get_absence_balances(emp_id, correlation_id=corr, person_id=pid)
                absences = await client.get_absences(emp_id, correlation_id=corr, person_id=pid)
                return ConnectorResult(
                    success=True,
                    connector_id="oracle_hcm",
                    operation=capability_name,
                    data={
                        "employee_id": emp_id,
                        "balances": balances,
                        "leave_history": [self.normalize("Leave", a) for a in absences],
                    },
                )
            if capability_name == "create_leave":
                worker = await client.get_worker_by_person_number(emp_id, correlation_id=corr, effective_date=arguments.get("start_date"))
                pid = int(worker["PersonId"])
                if not self._is_mock:
                    # Real Oracle Fusion Cloud HCM lowerCamelCase payload
                    payload: dict[str, Any] = {
                        "personId": pid,
                        "absenceType": arguments.get("leave_type", "Annual Leave"),
                        "startDate": arguments["start_date"],
                        "endDate": arguments["end_date"],
                        "comments": arguments.get("comments", "Submitted via AgentFabric"),
                    }
                else:
                    payload = {
                        "PersonId": pid,
                        "PersonNumber": emp_id,
                        "AbsenceType": arguments.get("leave_type", "Annual Leave"),
                        "StartDate": arguments["start_date"],
                        "EndDate": arguments["end_date"],
                        "Comments": arguments.get("comments", "Submitted via AgentFabric"),
                    }
                created, status_code, retry_count = await client.create_absence(
                    payload,
                    correlation_id=corr,
                    idempotency_key=idempotency_key or f"LEAVE-{emp_id}-{arguments['start_date']}-{arguments['end_date']}",
                    person_number=emp_id,
                    person_id=pid,
                    start_date=arguments["start_date"],
                    end_date=arguments["end_date"],
                )
                norm = self.normalize("Leave", created)
                return ConnectorResult(
                    success=True,
                    connector_id="oracle_hcm",
                    operation=capability_name,
                    data=norm,
                    external_transaction_id=str(norm.get("leave_id") or ""),
                    status_code=status_code,
                    retry_count=retry_count,
                )
            if capability_name == "withdraw_leave":
                updated = await client.withdraw_absence(
                    arguments["absence_id"],
                    comments=arguments.get("comments"),
                    correlation_id=corr,
                    person_number=emp_id,
                )
                norm = self.normalize("Leave", updated)
                return ConnectorResult(
                    success=True,
                    connector_id="oracle_hcm",
                    operation=capability_name,
                    data=norm,
                    external_transaction_id=str(norm.get("leave_id") or arguments["absence_id"]),
                )
            if capability_name == "get_goals":
                goals = await client.get_goals(emp_id, correlation_id=corr)
                return ConnectorResult(success=True, connector_id="oracle_hcm", operation=capability_name, data=goals)
            if capability_name == "get_learning_records":
                recs = await client.get_learning_records(emp_id, correlation_id=corr)
                return ConnectorResult(success=True, connector_id="oracle_hcm", operation=capability_name, data=recs)
            if capability_name == "get_documents":
                docs = await client.get_documents(emp_id, correlation_id=corr)
                return ConnectorResult(success=True, connector_id="oracle_hcm", operation=capability_name, data=docs)
            return ConnectorResult(
                success=False,
                connector_id="oracle_hcm",
                operation=capability_name,
                status_code=400,
                error_code="CONN-CAP-NOTFOUND",
                error_message=f"Unknown capability '{capability_name}'",
            )
        except Exception as exc:
            return ConnectorResult(
                success=False,
                connector_id="oracle_hcm",
                operation=capability_name,
                status_code=int(getattr(exc, "http_status", 500)),
                error_code=getattr(exc, "error_code", "CONN-ERROR"),
                error_message=str(exc),
                retryable=bool(getattr(exc, "retryable", False)),
            )

    async def verify(
        self,
        connection: Connection,
        capability_name: str,
        context: dict[str, Any],
        *,
        correlation_id: str = "",
    ) -> ConnectorResult:
        """Generalized reconciliation hook delegating to OracleHCMClient.reconcile_absence()."""
        if capability_name != "create_leave":
            return ConnectorResult(
                success=True,
                connector_id="oracle_hcm",
                operation=f"verify:{capability_name}",
                data={"verified": True},
            )
        client = self._ensure_client()
        found = await client.reconcile_absence(
            idempotency_key=context.get("idempotency_key"),
            person_id=context.get("person_id"),
            start_date=context.get("start_date"),
            end_date=context.get("end_date"),
            correlation_id=correlation_id or "af-verify",
        )
        if found:
            norm = self.normalize("Leave", found)
            return ConnectorResult(
                success=True,
                connector_id="oracle_hcm",
                operation="verify:create_leave",
                data=norm,
                external_transaction_id=str(norm.get("leave_id") or ""),
            )
        return ConnectorResult(
            success=False,
            connector_id="oracle_hcm",
            operation="verify:create_leave",
            status_code=404,
            error_code="RECONCILE-NOTFOUND",
            error_message="Transaction not found during reconciliation",
        )
