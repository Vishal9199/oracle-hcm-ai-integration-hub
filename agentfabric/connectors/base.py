"""Universal EnterpriseConnector base interface and normalized connector results."""

from abc import ABC, abstractmethod
from typing import Any
from pydantic import BaseModel, Field
from agentfabric.domain import Capability, Connection, ConnectionStatus, Connector


class ConnectorResult(BaseModel):
    success: bool
    connector_id: str
    operation: str
    data: dict[str, Any] | list[dict[str, Any]] | None = None
    external_transaction_id: str | None = None
    status_code: int = 200
    retry_count: int = 0
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class HealthResult(BaseModel):
    connector_id: str
    status: ConnectionStatus
    latency_ms: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class EnterpriseConnector(ABC):
    """Vendor-agnostic contract every AgentFabric enterprise connector must implement."""

    @property
    @abstractmethod
    def metadata(self) -> Connector:
        """Static connector descriptor (id, vendor, entities, operations)."""

    @abstractmethod
    async def discover(self, connection: Connection) -> list[dict[str, Any]]:
        """Discover available remote API resources/objects."""

    @abstractmethod
    async def describe(self, connection: Connection, resource: str) -> dict[str, Any]:
        """Return schema metadata for a specific resource (e.g. /describe or OpenAPI slice)."""

    @abstractmethod
    async def authenticate(self, connection: Connection) -> bool:
        """Verify credentials / acquire session token without exposing secrets."""

    @abstractmethod
    async def health_check(self, connection: Connection) -> HealthResult:
        """Check downstream reachability and latency."""

    @abstractmethod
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
        """Search canonical entities using normalized filters and pagination."""

    @abstractmethod
    async def get(
        self,
        connection: Connection,
        entity: str,
        entity_id: str,
        *,
        effective_date: str | None = None,
        correlation_id: str = "",
    ) -> ConnectorResult:
        """Fetch a single canonical entity by identifier."""

    @abstractmethod
    async def execute(
        self,
        connection: Connection,
        capability_name: str,
        arguments: dict[str, Any],
        *,
        correlation_id: str = "",
        idempotency_key: str | None = None,
    ) -> ConnectorResult:
        """Execute a governed business capability against the target enterprise system."""

    @abstractmethod
    async def verify(
        self,
        connection: Connection,
        capability_name: str,
        context: dict[str, Any],
        *,
        correlation_id: str = "",
    ) -> ConnectorResult:
        """Verify/reconcile an uncertain write outcome (e.g. POST timeout)."""

    @abstractmethod
    def normalize(self, entity: str, raw: dict[str, Any]) -> dict[str, Any]:
        """Map vendor-specific payload fields into canonical AgentFabric semantic fields."""

    @abstractmethod
    def capabilities(self) -> list[Capability]:
        """Advertise business capabilities supported by this connector."""
