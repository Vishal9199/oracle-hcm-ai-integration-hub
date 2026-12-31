"""AgentFabric Universal Connector SDK exports."""

from agentfabric.connectors.base import (
    ConnectorResult,
    EnterpriseConnector,
    HealthResult,
)
from agentfabric.connectors.registry import ConnectorRegistry

__all__ = ["ConnectorRegistry", "ConnectorResult", "EnterpriseConnector", "HealthResult"]
