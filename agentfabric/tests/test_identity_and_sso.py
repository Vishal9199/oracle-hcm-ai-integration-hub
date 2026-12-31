"""Phase 2 tests: OIDC provider abstraction, claim validation, LOCAL_DEMO_AUTH guard & delegation."""

import time
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from agentfabric.domain import RoleCode, UserStatus
from agentfabric.identity import (
    AuthenticationError,
    GenericOIDCProvider,
    LocalDemoAuthProvider,
    OIDCConfig,
    assert_tenant_match,
    is_local_demo_auth_enabled,
    resolve_identity_context,
)


def _generate_rsa_pair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


def test_oidc_rs256_valid_token_and_provider_presets():
    priv, pub = _generate_rsa_pair()
    cfg = OIDCConfig.entra_id(tenant_guid="acme-guid-123", audience="api://agentfabric")
    provider = GenericOIDCProvider(cfg, verification_key=pub)

    now = int(time.time())
    token = jwt.encode(
        {
            "iss": cfg.issuer,
            "aud": cfg.audience,
            "iat": now,
            "exp": now + 600,
            "sub": "oid-vishal-1",
            "tid": "acme-guid-123",
            "preferred_username": "vishal@acme.com",
            "employee_id": "100100",
            "roles": ["EMPLOYEE"],
            "groups": ["grp-it"],
        },
        priv,
        algorithm="RS256",
    )
    ctx = provider.authenticate_token(token)
    assert ctx.tenant_id == "acme-guid-123"
    assert ctx.user_id == "oid-vishal-1"
    assert ctx.employee_id == "100100"
    assert ctx.email == "vishal@acme.com"
    assert ctx.has_role(RoleCode.EMPLOYEE) is True
    assert ctx.authentication_method == "oidc:microsoft-entra-id"

    # Also verify Okta, OCI IAM, Auth0 preset claim layouts construct cleanly
    assert OIDCConfig.okta(issuer="https://acme.okta.com/oauth2/default", audience="af").jwks_url.endswith("/v1/keys")
    assert "oci-iam" in OIDCConfig.oci_iam(domain_url="https://idcs.oraclecloud.com", audience="af").provider_name
    assert OIDCConfig.auth0(domain="acme.us.auth0.com", audience="af").issuer == "https://acme.us.auth0.com/"


def test_oidc_rejects_expired_wrong_issuer_audience_bad_sig_and_missing_tenant():
    priv, pub = _generate_rsa_pair()
    other_priv, _ = _generate_rsa_pair()
    cfg = OIDCConfig(provider_name="okta", issuer="https://acme.okta.com", audience="agentfabric")
    provider = GenericOIDCProvider(cfg, verification_key=pub)
    now = int(time.time())

    def mint(**overrides):
        body = {"iss": cfg.issuer, "aud": cfg.audience, "sub": "u1", "tenant_id": "acme", "exp": now + 300}
        body.update(overrides)
        return jwt.encode(body, priv, algorithm="RS256")

    # Expired
    with pytest.raises(AuthenticationError) as e:
        provider.authenticate_token(mint(exp=now - 120))
    assert e.value.error_code == "AF-AUTH-EXPIRED"

    # Wrong issuer
    with pytest.raises(AuthenticationError) as e:
        provider.authenticate_token(mint(iss="https://evil.example"))
    assert e.value.error_code == "AF-AUTH-ISSUER"

    # Wrong audience
    with pytest.raises(AuthenticationError) as e:
        provider.authenticate_token(mint(aud="other-app"))
    assert e.value.error_code == "AF-AUTH-AUDIENCE"

    # Bad signature
    bad_sig = jwt.encode({"iss": cfg.issuer, "aud": cfg.audience, "sub": "u1", "tenant_id": "acme", "exp": now + 300}, other_priv, algorithm="RS256")
    with pytest.raises(AuthenticationError) as e:
        provider.authenticate_token(bad_sig)
    assert e.value.error_code == "AF-AUTH-INVALID"

    # Missing tenant claim -> 403 fail closed
    no_tenant = mint()
    no_tenant_body = {"iss": cfg.issuer, "aud": cfg.audience, "sub": "u1", "exp": now + 300}
    with pytest.raises(AuthenticationError) as e:
        provider.authenticate_token(jwt.encode(no_tenant_body, priv, algorithm="RS256"))
    assert e.value.status_code == 403 and e.value.error_code == "AF-AUTH-NO-TENANT"


def test_inactive_user_blocked_and_local_demo_auth_forbidden_in_prod(monkeypatch):
    # Suspended / disabled / deprovisioned users MUST be rejected 403
    for bad_status in (UserStatus.INVITED, UserStatus.SUSPENDED, UserStatus.DISABLED, UserStatus.DEPROVISIONED):
        provider = LocalDemoAuthProvider(user_status_lookup=lambda _t, _u, s=bad_status: s)
        tok = provider.issue_demo_token("vishal@acme.com")
        with pytest.raises(AuthenticationError) as exc:
            provider.authenticate_token(tok)
        assert exc.value.status_code == 403
        assert exc.value.error_code == "AF-AUTH-USER-INACTIVE"

    # Forbidden in ENVIRONMENT=prod
    with pytest.raises(RuntimeError):
        LocalDemoAuthProvider(environment="prod")

    monkeypatch.setenv("ENVIRONMENT", "prod")
    monkeypatch.setenv("LOCAL_DEMO_AUTH", "true")
    with pytest.raises(RuntimeError):
        is_local_demo_auth_enabled()


def test_middleware_delegation_and_tenant_mismatch_guard():
    provider = LocalDemoAuthProvider(environment="dev")
    tok = provider.issue_demo_token("vishal@acme.com")

    ctx = resolve_identity_context(
        provider=provider,
        authorization=f"Bearer {tok}",
        x_agent_id="hr-assistant",
    )
    assert ctx is not None
    assert ctx.tenant_id == "acme"
    assert ctx.user_id == "user-vishal"
    assert ctx.employee_id == "100100"
    assert ctx.agent_id == "hr-assistant"
    assert ctx.is_delegated() is True

    # Caller trying to pass another tenant_id MUST get 403!
    assert_tenant_match(ctx, "acme")
    with pytest.raises(HTTPException) as exc:
        assert_tenant_match(ctx, "northstar")
    assert exc.value.status_code == 403
