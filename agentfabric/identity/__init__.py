"""Public exports for AgentFabric OIDC / Identity authentication layer."""

from agentfabric.identity.manager_graph import ManagerGraph
from agentfabric.identity.middleware import (
    assert_tenant_match,
    build_default_identity_provider,
    extract_bearer_token,
    is_local_demo_auth_enabled,
    resolve_identity_context,
)
from agentfabric.identity.providers import (
    LOCAL_DEMO_PERSONAS,
    AuthenticationError,
    GenericOIDCProvider,
    IdentityProvider,
    LocalDemoAuthProvider,
    OIDCConfig,
)

__all__ = [
    "AuthenticationError",
    "GenericOIDCProvider",
    "IdentityProvider",
    "LOCAL_DEMO_PERSONAS",
    "LocalDemoAuthProvider",
    "ManagerGraph",
    "OIDCConfig",
    "assert_tenant_match",
    "build_default_identity_provider",
    "extract_bearer_token",
    "is_local_demo_auth_enabled",
    "resolve_identity_context",
]
