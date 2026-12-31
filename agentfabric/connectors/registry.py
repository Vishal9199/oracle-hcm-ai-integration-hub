"""Registry of available EnterpriseConnector implementations."""

from agentfabric.connectors.base import EnterpriseConnector
from agentfabric.domain import Capability


class ConnectorRegistry:
    def __init__(self) -> None:
        self._connectors: dict[str, EnterpriseConnector] = {}

    def register(self, connector: EnterpriseConnector) -> None:
        cid = connector.metadata.connector_id
        self._connectors[cid] = connector

    def get(self, connector_id: str) -> EnterpriseConnector:
        if connector_id not in self._connectors:
            raise KeyError(f"Connector '{connector_id}' is not registered")
        return self._connectors[connector_id]

    def list_connectors(self) -> list[EnterpriseConnector]:
        return list(self._connectors.values())

    def all_capabilities(self) -> list[Capability]:
        caps: list[Capability] = []
        for conn in self._connectors.values():
            caps.extend(conn.capabilities())
        return caps
