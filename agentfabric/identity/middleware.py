"""Authentication middleware helpers converting verified bearer tokens to IdentityContext.

SECURITY INVARIANT:
When a verified token exists, `tenant_id`, `user_id`, `employee_id`, `roles`, and `groups`
come EXCLUSIVELY from the token — NEVER from arbitrary query/body parameters.
An AI agent header (`X-Agent-Id`) records delegated agent identity separately alongside
the human principal and NEVER replaces or elevates `user_id`.
"""

import os
from typing import Any
from fastapi import HTTPException
from agentfabric.domain import IdentityContext
from agentfabric.identity.providers import (
    AuthenticationError,
    GenericOIDCProvider,
    IdentityProvider,
    LocalDemoAuthProvider,
    OIDCConfig,
)


def is_local_demo_auth_enabled() -> bool:
    env = os.environ.get("ENVIRONMENT", "dev").lower()
    flag = os.environ.get("LOCAL_DEMO_AUTH", "false").lower() in {"1", "true", "yes"}
    if env == "prod" and flag:
        raise RuntimeError(
            "LOCAL_DEMO_AUTH=true is strictly forbidden when ENVIRONMENT=prod. Configure an OIDC provider."
        )
    return flag


def build_default_identity_provider(user_status_lookup: Any = None) -> IdentityProvider:
    """Factory picking configured OIDC provider or dev-only LocalDemoAuthProvider."""
    env = os.environ.get("ENVIRONMENT", "dev").lower()
    issuer = os.environ.get("OIDC_ISSUER", "").strip()
    audience = os.environ.get("OIDC_AUDIENCE", "").strip()
    jwks_url = os.environ.get("OIDC_JWKS_URL", "").strip() or None

    if issuer and audience:
        cfg = OIDCConfig(
            provider_name=os.environ.get("OIDC_PROVIDER_NAME", "generic-oidc"),
            issuer=issuer,
            audience=audience,
            jwks_url=jwks_url,
            tenant_claim=os.environ.get("OIDC_TENANT_CLAIM", "tenant_id"),
            employee_id_claim=os.environ.get("OIDC_EMPLOYEE_ID_CLAIM", "employee_id"),
            roles_claim=os.environ.get("OIDC_ROLES_CLAIM", "roles"),
            groups_claim=os.environ.get("OIDC_GROUPS_CLAIM", "groups"),
        )
        return GenericOIDCProvider(cfg, user_status_lookup=user_status_lookup)

    if env == "prod":
        raise RuntimeError(
            "ENVIRONMENT=prod requires OIDC_ISSUER and OIDC_AUDIENCE to be configured."
        )

    return LocalDemoAuthProvider(user_status_lookup=user_status_lookup)


def extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid Authorization header format (expected Bearer <token>)")
    token = authorization[len("Bearer ") :].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Empty Bearer token")
    return token


def resolve_identity_context(
    *,
    provider: IdentityProvider,
    authorization: str | None,
    x_agent_id: str | None = None,
    require_token: bool = True,
) -> IdentityContext | None:
    """Verify Authorization Bearer token into an immutable IdentityContext.

    If `x_agent_id` is passed (delegated AI call), it is recorded as `agent_id`
    while preserving the authenticated human `user_id` and `roles` untouched.
    """
    token = extract_bearer_token(authorization)
    if not token:
        if require_token:
            raise HTTPException(status_code=401, detail="Authentication required (missing Bearer token)")
        return None

    try:
        ctx = provider.authenticate_token(token)
    except AuthenticationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=f"{exc.error_code}: {exc.message}") from exc

    clean_agent = x_agent_id.strip() if x_agent_id and x_agent_id.strip() else None
    if clean_agent and not ctx.agent_id:
        ctx = ctx.model_copy(update={"agent_id": clean_agent})
    return ctx


def assert_tenant_match(ctx: IdentityContext, requested_tenant_id: str | None) -> None:
    """Never allow a caller to override their authenticated token tenant via query/body param."""
    if requested_tenant_id and requested_tenant_id != ctx.tenant_id:
        raise HTTPException(
            status_code=403,
            detail=(
                f"AF-TENANT-MISMATCH: Request tenant '{requested_tenant_id}' does not match "
                f"authenticated token tenant '{ctx.tenant_id}'."
            ),
        )
