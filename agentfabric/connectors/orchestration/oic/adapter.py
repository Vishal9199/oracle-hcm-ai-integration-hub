"""Oracle Integration Cloud (OIC Gen 3) execution backend connector.

Preserves ORCHESTRATION_MODE=oic as a first-class AgentFabric backend option.
"""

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

DEFAULT_OIC_FLOWS: dict[str, str] = {
    "get_employee": "/ic/api/integration/v1/flows/rest/EMP_PROFILE_ORCH/1.0/employee-profile",
    "get_assignment": "/ic/api/integration/v1/flows/rest/EMP_ASSIGNMENT_ORCH/1.0/employee-assignment",
    "get_leave_balance": "/ic/api/integration/v1/flows/rest/EMP_LEAVE_ORCH/1.0/employee-leave",
    "create_leave": "/ic/api/integration/v1/flows/rest/LEAVE_REQUEST_ORCH/1.0/leave-request",
    "withdraw_leave": "/ic/api/integration/v1/flows/rest/WITHDRAW_ABSENCE_ORCH/1.0/absences/{absence_id}/withdraw",
    "get_goals": "/ic/api/integration/v1/flows/rest/EMP_GOALS_ORCH/1.0/employee-goals",
    "get_learning_records": "/ic/api/integration/v1/flows/rest/EMP_LEARNING_ORCH/1.0/employee-learning",
    "get_documents": "/ic/api/integration/v1/flows/rest/EMP_DOCUMENTS_ORCH/1.0/employee-documents",
}


class OICOrchestrationConnector(EnterpriseConnector):
    """Routes governed AgentFabric actions through live OIC Gen 3 REST Trigger URLs."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    @property
    def metadata(self) -> Connector:
        return Connector(
            connector_id="oic_gen3",
            vendor="Oracle Integration Cloud",
            display_name="OIC Gen 3 Orchestration Backend",
            version="1.0.0",
            supported_entities=["Employee", "Assignment", "Leave", "Goal", "LearningRecord", "Document"],
            supported_operations=list(DEFAULT_OIC_FLOWS.keys()),
            is_mock=False,
        )

    def capabilities(self) -> list[Capability]:
        return [
            Capability(
                capability_id=f"oic_gen3.{name}",
                connector_id="oic_gen3",
                name=name,
                description=f"OIC REST Trigger flow for {name}",
                entity="Leave" if "leave" in name else "Employee",
                access_mode=AccessMode.WRITE if name in {"create_leave", "withdraw_leave"} else AccessMode.READ,
                lifecycle_status=LifecycleStatus.APPROVED,
                source="connector_metadata",
            )
            for name in DEFAULT_OIC_FLOWS
        ]

    def resolve_trigger_url(self, connection: Connection, capability_name: str, arguments: dict[str, Any] | None = None) -> str:
        flows = {**DEFAULT_OIC_FLOWS, **connection.config.get("flows", {})}
        path = flows[capability_name].format(**(arguments or {}))
        return f"{connection.base_url.rstrip('/')}{path}"

    async def discover(self, connection: Connection) -> list[dict[str, Any]]:
        return [{"capability": k, "trigger_path": v} for k, v in DEFAULT_OIC_FLOWS.items()]

    async def describe(self, connection: Connection, resource: str) -> dict[str, Any]:
        return {"connector_id": "oic_gen3", "resource": resource, "trigger_path": DEFAULT_OIC_FLOWS.get(resource)}

    async def authenticate(self, connection: Connection) -> bool:
        return bool(connection.base_url and connection.auth_mode)

    async def health_check(self, connection: Connection) -> HealthResult:
        return HealthResult(
            connector_id="oic_gen3",
            status=ConnectionStatus.UNKNOWN,
            details={"note": "Requires live OIC tenant credentials to probe"},
        )

    def normalize(self, entity: str, raw: dict[str, Any]) -> dict[str, Any]:
        return {"entity": entity, **raw}

    async def search(
        self, connection: Connection, entity: str, filters: dict[str, Any], *, limit: int = 25, offset: int = 0, correlation_id: str = ""
    ) -> ConnectorResult:
        return ConnectorResult(success=False, connector_id="oic_gen3", operation=f"search:{entity}", status_code=501, error_code="OIC-NOT-IMPL", error_message="Use capability-specific OIC trigger flows")

    async def get(
        self, connection: Connection, entity: str, entity_id: str, *, effective_date: str | None = None, correlation_id: str = ""
    ) -> ConnectorResult:
        return await self.execute(connection, "get_employee", {"personNumber": entity_id, "effectiveDate": effective_date}, correlation_id=correlation_id)

    async def execute(
        self, connection: Connection, capability_name: str, arguments: dict[str, Any], *, correlation_id: str = "", idempotency_key: str | None = None
    ) -> ConnectorResult:
        if capability_name not in DEFAULT_OIC_FLOWS and capability_name not in connection.config.get("flows", {}):
            return ConnectorResult(success=False, connector_id="oic_gen3", operation=capability_name, status_code=404, error_code="OIC-FLOW-NOTFOUND", error_message=f"Unknown OIC flow '{capability_name}'")
        url = self.resolve_trigger_url(connection, capability_name, arguments)
        headers = {"Accept": "application/json", "Content-Type": "application/json", "X-Correlation-Id": correlation_id or "af-oic"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        async with httpx.AsyncClient(timeout=15.0, transport=self._transport) as client:
            resp = await client.post(url, json=arguments, headers=headers)
            if 200 <= resp.status_code < 300:
                body = resp.json()
                return ConnectorResult(success=True, connector_id="oic_gen3", operation=capability_name, data=body, status_code=resp.status_code)
            return ConnectorResult(
                success=False,
                connector_id="oic_gen3",
                operation=capability_name,
                status_code=resp.status_code,
                error_code=f"OIC-HTTP-{resp.status_code}",
                error_message=resp.text[:300],
                retryable=resp.status_code in (429, 503),
            )

    async def verify(
        self, connection: Connection, capability_name: str, context: dict[str, Any], *, correlation_id: str = ""
    ) -> ConnectorResult:
        return ConnectorResult(
            success=False,
            connector_id="oic_gen3",
            operation=f"verify:{capability_name}",
            status_code=501,
            error_code="OIC-VERIFY-PENDING",
            error_message="Configure an OIC status-check trigger flow for live verification",
        )
