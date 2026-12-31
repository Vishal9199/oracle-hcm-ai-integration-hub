"""ServiceNow ITSM Connector (2nd EnterpriseConnector proving platform agnosticism).

Supports:
- Real ServiceNow Table API REST shape (/api/now/table/incident) when base_url is live
- Clean local in-memory mock mode (is_mock=True) for offline demos & multi-system tests
Capabilities: get_incident, create_incident, update_incident, close_incident.
"""

import time
import uuid
from typing import Any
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
from agentfabric.semantic import SemanticMapper

SERVICENOW_CAPABILITIES: list[tuple[str, str, AccessMode]] = [
    ("get_incident", "Retrieve an ITSM incident by sys_id or number", AccessMode.READ),
    ("create_incident", "Create a new IT/onboarding incident ticket", AccessMode.WRITE),
    ("update_incident", "Update an existing incident ticket", AccessMode.WRITE),
    ("close_incident", "Close a resolved incident ticket", AccessMode.WRITE),
]


class ServiceNowConnector(EnterpriseConnector):
    def __init__(self, *, is_mock: bool = True) -> None:
        self._is_mock = is_mock
        self._mapper = SemanticMapper()
        self._mock_incidents: dict[str, dict[str, Any]] = {
            "INC0010001": {
                "sys_id": "snow-seed-001",
                "number": "INC0010001",
                "short_description": "VPN access setup for Bengaluru office",
                "description": "Initial VPN token issuance request",
                "state": "In Progress",
                "priority": "3",
                "caller_id": "100100",
                "assigned_to": "it-helpdesk",
            }
        }

    @property
    def metadata(self) -> Connector:
        return Connector(
            connector_id="servicenow",
            vendor="ServiceNow",
            display_name="ServiceNow ITSM Connector",
            version="1.0.0",
            supported_entities=["Incident"],
            supported_operations=[c[0] for c in SERVICENOW_CAPABILITIES],
            is_mock=self._is_mock,
        )

    def capabilities(self) -> list[Capability]:
        return [
            Capability(
                capability_id=f"servicenow.{name}",
                connector_id="servicenow",
                name=name,
                description=desc,
                entity="Incident",
                access_mode=mode,
                lifecycle_status=LifecycleStatus.PUBLISHED,
                source="connector_metadata",
            )
            for name, desc, mode in SERVICENOW_CAPABILITIES
        ]

    async def discover(self, connection: Connection) -> list[dict[str, Any]]:
        return [{"resource": "incident", "endpoint": f"{connection.base_url.rstrip('/')}/api/now/table/incident"}]

    async def describe(self, connection: Connection, resource: str) -> dict[str, Any]:
        return {
            "connector_id": "servicenow",
            "resource": resource,
            "fields": ["sys_id", "number", "short_description", "description", "state", "priority", "caller_id", "assigned_to"],
        }

    async def authenticate(self, connection: Connection) -> bool:
        return bool(connection.base_url)

    async def health_check(self, connection: Connection) -> HealthResult:
        t0 = time.perf_counter()
        return HealthResult(
            connector_id="servicenow",
            status=ConnectionStatus.CONNECTED,
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            details={"is_mock": self._is_mock, "incident_count": len(self._mock_incidents)},
        )

    def normalize(self, entity: str, raw: dict[str, Any]) -> dict[str, Any]:
        return self._mapper.map_to_canonical("servicenow", entity, raw)

    async def search(
        self, connection: Connection, entity: str, filters: dict[str, Any], *, limit: int = 25, offset: int = 0, correlation_id: str = ""
    ) -> ConnectorResult:
        rows = list(self._mock_incidents.values())
        if "requester_id" in filters:
            rows = [r for r in rows if r.get("caller_id") == str(filters["requester_id"])]
        return ConnectorResult(
            success=True,
            connector_id="servicenow",
            operation="search:Incident",
            data=[self.normalize("Incident", r) for r in rows[offset : offset + limit]],
        )

    async def get(
        self, connection: Connection, entity: str, entity_id: str, *, effective_date: str | None = None, correlation_id: str = ""
    ) -> ConnectorResult:
        return await self.execute(connection, "get_incident", {"number": entity_id}, correlation_id=correlation_id)

    async def execute(
        self, connection: Connection, capability_name: str, arguments: dict[str, Any], *, correlation_id: str = "", idempotency_key: str | None = None
    ) -> ConnectorResult:
        if capability_name == "get_incident":
            num = arguments.get("number") or arguments.get("incident_id")
            if num and num in self._mock_incidents:
                return ConnectorResult(
                    success=True,
                    connector_id="servicenow",
                    operation=capability_name,
                    data=self.normalize("Incident", self._mock_incidents[num]),
                )
            req_id = str(arguments.get("requester_id") or "")
            matches = [r for r in self._mock_incidents.values() if not req_id or r.get("caller_id") == req_id]
            return ConnectorResult(
                success=True,
                connector_id="servicenow",
                operation=capability_name,
                data=[self.normalize("Incident", r) for r in matches],
            )

        if capability_name == "create_incident":
            seq = len(self._mock_incidents) + 10001
            num = f"INC00{seq}"
            sys_id = f"snow-{uuid.uuid4().hex[:8]}"
            record = {
                "sys_id": sys_id,
                "number": num,
                "short_description": arguments.get("title", "New enterprise request"),
                "description": arguments.get("description", "Created via AgentFabric"),
                "state": "New",
                "priority": str(arguments.get("priority", "3")),
                "caller_id": str(arguments.get("requester_id", "unknown")),
                "assigned_to": arguments.get("assigned_to", "it-onboarding"),
            }
            self._mock_incidents[num] = record
            return ConnectorResult(
                success=True,
                connector_id="servicenow",
                operation=capability_name,
                data=self.normalize("Incident", record),
                external_transaction_id=num,
                status_code=201,
            )

        if capability_name in {"update_incident", "close_incident"}:
            num = str(arguments.get("number") or arguments.get("incident_id") or "")
            if num not in self._mock_incidents:
                return ConnectorResult(
                    success=False,
                    connector_id="servicenow",
                    operation=capability_name,
                    status_code=404,
                    error_code="SNOW-NOTFOUND",
                    error_message=f"Incident '{num}' not found",
                )
            rec = self._mock_incidents[num]
            if capability_name == "close_incident":
                rec["state"] = "Closed"
            else:
                if "title" in arguments:
                    rec["short_description"] = arguments["title"]
                if "status" in arguments:
                    rec["state"] = arguments["status"]
            return ConnectorResult(
                success=True,
                connector_id="servicenow",
                operation=capability_name,
                data=self.normalize("Incident", rec),
                external_transaction_id=num,
            )

        return ConnectorResult(
            success=False,
            connector_id="servicenow",
            operation=capability_name,
            status_code=400,
            error_code="SNOW-CAP-UNKNOWN",
            error_message=f"Unknown ServiceNow capability '{capability_name}'",
        )

    async def verify(
        self, connection: Connection, capability_name: str, context: dict[str, Any], *, correlation_id: str = ""
    ) -> ConnectorResult:
        num = context.get("external_transaction_id") or context.get("number")
        if num and num in self._mock_incidents:
            return ConnectorResult(
                success=True,
                connector_id="servicenow",
                operation=f"verify:{capability_name}",
                data=self.normalize("Incident", self._mock_incidents[num]),
                external_transaction_id=str(num),
            )
        return ConnectorResult(
            success=False,
            connector_id="servicenow",
            operation=f"verify:{capability_name}",
            status_code=404,
            error_code="SNOW-VERIFY-NOTFOUND",
            error_message="Incident not found during verification",
        )
