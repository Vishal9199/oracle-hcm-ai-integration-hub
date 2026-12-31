"""OIDC/OAuth identity provider abstractions and development-only local demo auth.

NO password authentication is built into AgentFabric's production architecture.
Enterprise identity providers (Microsoft Entra ID, Okta, OCI IAM Identity Domains,
Auth0, or any standards-compliant OIDC IdP) plug into `GenericOIDCProvider`.
"""

from abc import ABC, abstractmethod
import os
import time
import uuid
from typing import Any, Callable
import jwt
from pydantic import BaseModel, ConfigDict, Field
from agentfabric.domain import IdentityContext, RoleCode, UserStatus


class AuthenticationError(Exception):
    """Structured AuthN/AuthZ rejection raised by identity providers and middleware."""

    def __init__(self, message: str, *, error_code: str = "AF-AUTH-401", status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code


class OIDCConfig(BaseModel):
    """Provider-agnostic OIDC configuration mapping IdP claims to AgentFabric IdentityContext."""

    model_config = ConfigDict(extra="forbid")

    provider_name: str = "generic-oidc"
    issuer: str
    audience: str
    jwks_url: str | None = None
    algorithms: list[str] = Field(default_factory=lambda: ["RS256"])
    tenant_claim: str = "tenant_id"
    user_id_claim: str = "sub"
    employee_id_claim: str = "employee_id"
    email_claim: str = "email"
    roles_claim: str = "roles"
    groups_claim: str = "groups"
    manager_id_claim: str = "manager_id"
    leeway_seconds: int = 30

    @classmethod
    def entra_id(cls, *, tenant_guid: str, audience: str) -> "OIDCConfig":
        """Microsoft Entra ID (Azure AD) v2.0 claim layout."""
        return cls(
            provider_name="microsoft-entra-id",
            issuer=f"https://login.microsoftonline.com/{tenant_guid}/v2.0",
            audience=audience,
            jwks_url=f"https://login.microsoftonline.com/{tenant_guid}/discovery/v2.0/keys",
            tenant_claim="tid",
            email_claim="preferred_username",
            roles_claim="roles",
            groups_claim="groups",
        )

    @classmethod
    def okta(cls, *, issuer: str, audience: str) -> "OIDCConfig":
        """Okta OIDC claim layout."""
        clean = issuer.rstrip("/")
        return cls(
            provider_name="okta",
            issuer=clean,
            audience=audience,
            jwks_url=f"{clean}/v1/keys",
            tenant_claim="tenant_id",
            roles_claim="roles",
            groups_claim="groups",
        )

    @classmethod
    def oci_iam(cls, *, domain_url: str, audience: str) -> "OIDCConfig":
        """OCI IAM Identity Domains (Oracle IDCS) OIDC claim layout."""
        clean = domain_url.rstrip("/")
        return cls(
            provider_name="oci-iam-identity-domains",
            issuer=clean,
            audience=audience,
            jwks_url=f"{clean}/admin/v1/SigningCert/jwk",
            tenant_claim="tenant",
            employee_id_claim="user_employee_number",
            roles_claim="app_roles",
            groups_claim="groups",
        )

    @classmethod
    def auth0(cls, *, domain: str, audience: str) -> "OIDCConfig":
        """Auth0 OIDC claim layout (namespaced custom claims recommended)."""
        clean = domain.rstrip("/")
        if not clean.startswith("https://"):
            clean = f"https://{clean}"
        return cls(
            provider_name="auth0",
            issuer=f"{clean}/",
            audience=audience,
            jwks_url=f"{clean}/.well-known/jwks.json",
            tenant_claim="https://agentfabric.io/tenant_id",
            employee_id_claim="https://agentfabric.io/employee_id",
            roles_claim="https://agentfabric.io/roles",
            groups_claim="https://agentfabric.io/groups",
        )


def _as_frozenset(value: Any) -> frozenset[str]:
    if value is None:
        return frozenset()
    if isinstance(value, str):
        return frozenset(part.strip() for part in value.replace(",", " ").split() if part.strip())
    if isinstance(value, (list, tuple, set, frozenset)):
        return frozenset(str(v).strip() for v in value if str(v).strip())
    return frozenset()


class IdentityProvider(ABC):
    """Canonical authentication interface — returns a verified IdentityContext."""

    @abstractmethod
    def authenticate_token(self, token: str) -> IdentityContext:
        """Validate a bearer token and return an immutable IdentityContext."""


class GenericOIDCProvider(IdentityProvider):
    """Standards-compliant OIDC JWT verifier (works with any IdP via JWKS or injected key)."""

    def __init__(
        self,
        config: OIDCConfig,
        *,
        verification_key: Any = None,
        jwks_key_resolver: Callable[[str], Any] | None = None,
        user_status_lookup: Callable[[str, str], UserStatus | None] | None = None,
    ) -> None:
        self.config = config
        self._verification_key = verification_key
        self._jwks_key_resolver = jwks_key_resolver
        self._user_status_lookup = user_status_lookup
        self._jwks_client = jwt.PyJWKClient(config.jwks_url) if (config.jwks_url and not verification_key and not jwks_key_resolver) else None

    def _resolve_key(self, token: str) -> Any:
        if self._verification_key is not None:
            return self._verification_key
        if self._jwks_key_resolver is not None:
            return self._jwks_key_resolver(token)
        if self._jwks_client is not None:
            return self._jwks_client.get_signing_key_from_jwt(token).key
        raise AuthenticationError(
            "OIDC provider has no configured verification key or JWKS URL",
            error_code="AF-OIDC-CONFIG",
            status_code=500,
        )

    def authenticate_token(self, token: str) -> IdentityContext:
        if not token or not token.strip():
            raise AuthenticationError("Missing bearer token", error_code="AF-AUTH-MISSING")

        try:
            key = self._resolve_key(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                key=key,
                algorithms=self.config.algorithms,
                audience=self.config.audience,
                issuer=self.config.issuer,
                leeway=self.config.leeway_seconds,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Token expired", error_code="AF-AUTH-EXPIRED") from exc
        except jwt.InvalidIssuerError as exc:
            raise AuthenticationError("Invalid token issuer", error_code="AF-AUTH-ISSUER") from exc
        except jwt.InvalidAudienceError as exc:
            raise AuthenticationError("Invalid token audience", error_code="AF-AUTH-AUDIENCE") from exc
        except jwt.PyJWTError as exc:
            raise AuthenticationError(f"Invalid bearer token: {exc}", error_code="AF-AUTH-INVALID") from exc

        tenant_id = str(claims.get(self.config.tenant_claim) or "").strip()
        user_id = str(claims.get(self.config.user_id_claim) or "").strip()
        if not tenant_id:
            raise AuthenticationError(
                f"Token missing required tenant claim '{self.config.tenant_claim}'",
                error_code="AF-AUTH-NO-TENANT",
                status_code=403,
            )
        if not user_id:
            raise AuthenticationError(
                f"Token missing required user claim '{self.config.user_id_claim}'",
                error_code="AF-AUTH-NO-USER",
                status_code=401,
            )

        roles = frozenset(r.upper() for r in _as_frozenset(claims.get(self.config.roles_claim)))
        groups = _as_frozenset(claims.get(self.config.groups_claim))
        emp_id_raw = claims.get(self.config.employee_id_claim)
        email_raw = claims.get(self.config.email_claim)
        mgr_raw = claims.get(self.config.manager_id_claim)

        status = UserStatus.ACTIVE
        if self._user_status_lookup is not None:
            resolved = self._user_status_lookup(tenant_id, user_id)
            if resolved is not None:
                status = resolved

        if status != UserStatus.ACTIVE:
            raise AuthenticationError(
                f"User '{user_id}' in tenant '{tenant_id}' is not active (status={status.value})",
                error_code="AF-AUTH-USER-INACTIVE",
                status_code=403,
            )

        return IdentityContext(
            tenant_id=tenant_id,
            user_id=user_id,
            employee_id=str(emp_id_raw) if emp_id_raw is not None else None,
            email=str(email_raw) if email_raw is not None else None,
            roles=roles,
            groups=groups,
            manager_id=str(mgr_raw) if mgr_raw is not None else None,
            claims=claims,
            authentication_method=f"oidc:{self.config.provider_name}",
            session_id=str(claims.get("sid") or claims.get("jti") or uuid.uuid4().hex[:12]),
            agent_id=str(claims["act_agent_id"]) if claims.get("act_agent_id") else None,
            service_identity=str(claims["svc"]) if claims.get("svc") else None,
            user_status=status,
        )


# Deterministic DEVELOPMENT-ONLY personas (NO real passwords, disabled in ENVIRONMENT=prod)
LOCAL_DEMO_PERSONAS: dict[str, dict[str, Any]] = {
    "vishal@acme.com": {
        "tenant_id": "acme",
        "user_id": "user-vishal",
        "employee_id": "100100",
        "roles": [RoleCode.EMPLOYEE.value],
        "groups": ["grp-finance-it"],
        "manager_id": "user-priya",
    },
    "rahul@acme.com": {
        "tenant_id": "acme",
        "user_id": "user-rahul",
        "employee_id": "100101",
        "roles": [RoleCode.EMPLOYEE.value],
        "groups": ["grp-engineering"],
        "manager_id": "user-priya",
    },
    "priya@acme.com": {
        "tenant_id": "acme",
        "user_id": "user-priya",
        "employee_id": "100010",
        "roles": [RoleCode.MANAGER.value, RoleCode.EMPLOYEE.value],
        "groups": ["grp-managers"],
        "manager_id": "user-director",
    },
    "director@acme.com": {
        "tenant_id": "acme",
        "user_id": "user-director",
        "employee_id": "100005",
        "roles": [RoleCode.DIRECTOR.value, RoleCode.MANAGER.value],
        "groups": ["grp-leadership"],
        "manager_id": None,
    },
    "hr.admin@acme.com": {
        "tenant_id": "acme",
        "user_id": "user-hr-admin",
        "employee_id": "100001",
        "roles": [RoleCode.HR_ADMIN.value],
        "groups": ["grp-hr-ops"],
        "manager_id": None,
    },
    "tenant.admin@acme.com": {
        "tenant_id": "acme",
        "user_id": "user-tenant-admin",
        "employee_id": "100002",
        "roles": [RoleCode.TENANT_ADMIN.value],
        "groups": ["grp-tenant-admins"],
        "manager_id": None,
    },
    "platform.admin@agentfabric.io": {
        "tenant_id": "platform",
        "user_id": "user-platform-admin",
        "employee_id": None,
        "roles": [RoleCode.PLATFORM_ADMIN.value],
        "groups": ["grp-platform-ops"],
        "manager_id": None,
    },
    "alex@northstar.com": {
        "tenant_id": "northstar",
        "user_id": "user-ns-alex",
        "employee_id": "NS-100",
        "roles": [RoleCode.EMPLOYEE.value],
        "groups": ["grp-ns-staff"],
        "manager_id": "user-ns-mgr",
    },
    "maya@northstar.com": {
        "tenant_id": "northstar",
        "user_id": "user-ns-mgr",
        "employee_id": "NS-010",
        "roles": [RoleCode.MANAGER.value, RoleCode.TENANT_ADMIN.value],
        "groups": ["grp-ns-admins"],
        "manager_id": None,
    },
}


class LocalDemoAuthProvider(IdentityProvider):
    """DEVELOPMENT-ONLY identity provider for offline demos and automated tests.

    Strictly refuses to initialize when ENVIRONMENT=prod.
    """

    ISSUER = "https://local-demo.agentfabric.invalid"
    AUDIENCE = "agentfabric-api"

    def __init__(
        self,
        *,
        secret: str | None = None,
        environment: str | None = None,
        user_status_lookup: Callable[[str, str], UserStatus | None] | None = None,
    ) -> None:
        env = (environment or os.environ.get("ENVIRONMENT", "dev")).lower()
        if env == "prod":
            raise RuntimeError(
                "LocalDemoAuthProvider is DEVELOPMENT-ONLY and strictly forbidden when ENVIRONMENT=prod."
            )
        self._secret = secret or os.environ.get(
            "APP_JWT_SECRET", "dev-local-only-change-me-32-chars-minimum"
        )
        self._oidc = GenericOIDCProvider(
            OIDCConfig(
                provider_name="local_demo_auth",
                issuer=self.ISSUER,
                audience=self.AUDIENCE,
                algorithms=["HS256"],
            ),
            verification_key=self._secret,
            user_status_lookup=user_status_lookup,
        )

    def issue_demo_token(
        self,
        email: str,
        *,
        ttl_seconds: int = 3600,
        agent_id: str | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> str:
        persona = LOCAL_DEMO_PERSONAS.get(email.lower())
        if not persona:
            raise AuthenticationError(f"Unknown local demo persona '{email}'", status_code=404)
        now = int(time.time())
        payload: dict[str, Any] = {
            "iss": self.ISSUER,
            "aud": self.AUDIENCE,
            "iat": now,
            "exp": now + ttl_seconds,
            "jti": uuid.uuid4().hex[:16],
            "sub": persona["user_id"],
            "tenant_id": persona["tenant_id"],
            "email": email.lower(),
            "employee_id": persona["employee_id"],
            "roles": persona["roles"],
            "groups": persona["groups"],
            "manager_id": persona["manager_id"],
            "local_demo_only": True,
        }
        if agent_id:
            payload["act_agent_id"] = agent_id
        if overrides:
            payload.update(overrides)
        return jwt.encode(payload, self._secret, algorithm="HS256")

    def authenticate_token(self, token: str) -> IdentityContext:
        ctx = self._oidc.authenticate_token(token)
        return ctx.model_copy(update={"authentication_method": "local_demo_auth"})
