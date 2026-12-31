"""Phases 10-11 tests: 5-tier field-level Data Classification redaction & SecretProvider abstraction."""

import pytest
from agentfabric.domain import DataClassification, IdentityContext, RoleCode
from agentfabric.governance import classify_field, filter_payload_for_identity
from agentfabric.storage import (
    AWSSecretsManagerProvider,
    AzureKeyVaultProvider,
    InMemorySecretProvider,
    LocalEnvironmentSecretProvider,
    OCIVaultProvider,
)


def test_five_tier_data_classification_and_recursive_redaction():
    assert classify_field("employee_id") == DataClassification.INTERNAL
    assert classify_field("manager") == DataClassification.CONFIDENTIAL
    assert classify_field("salary") == DataClassification.SENSITIVE
    assert classify_field("medical_reason") == DataClassification.RESTRICTED

    record = {
        "employee_id": "100100",
        "full_name": "Vishal",
        "department": "IT",
        "manager": "Priya",
        "salary": 150000,
        "national_id": "ABC12345",
        "absences": [{"type": "Sick", "medical_reason": "Surgery"}],
    }

    # Self sees salary (SENSITIVE) & manager (CONFIDENTIAL), NOT national_id / medical_reason (RESTRICTED)
    emp = IdentityContext(tenant_id="acme", user_id="vishal", employee_id="100100", roles=frozenset({RoleCode.EMPLOYEE.value}))
    self_view, self_redacted = filter_payload_for_identity(record, emp, is_self=True)
    assert self_view["salary"] == 150000
    assert self_view["manager"] == "Priya"
    assert self_view["national_id"] == "[REDACTED:RESTRICTED]"
    assert self_view["absences"][0]["medical_reason"] == "[REDACTED:RESTRICTED]"
    assert set(self_redacted) == {"medical_reason", "national_id"}

    # Manager sees manager (CONFIDENTIAL), NOT salary (SENSITIVE) or RESTRICTED
    mgr = IdentityContext(tenant_id="acme", user_id="priya", employee_id="100010", roles=frozenset({RoleCode.MANAGER.value}))
    mgr_view, mgr_redacted = filter_payload_for_identity(record, mgr, is_self=False)
    assert mgr_view["manager"] == "Priya"
    assert mgr_view["salary"] == "[REDACTED:SENSITIVE]"
    assert mgr_view["national_id"] == "[REDACTED:RESTRICTED]"
    assert "salary" in mgr_redacted

    # HR_ADMIN receives authorized record
    hr = IdentityContext(tenant_id="acme", user_id="hr", roles=frozenset({RoleCode.HR_ADMIN.value}))
    hr_view, hr_redacted = filter_payload_for_identity(record, hr, is_self=False)
    assert hr_view["salary"] == 150000 and hr_redacted == []


def test_secret_providers_and_unconfigured_cloud_vaults(monkeypatch):
    monkeypatch.setenv("AF_TEST_ORACLE_TOKEN", "initial-secret")
    env_p = LocalEnvironmentSecretProvider()
    assert env_p.get_secret("env://AF_TEST_ORACLE_TOKEN") == "initial-secret"
    env_p.rotate_secret("env://AF_TEST_ORACLE_TOKEN", "rotated-secret")
    assert env_p.get_secret("env://AF_TEST_ORACLE_TOKEN") == "rotated-secret"
    assert env_p.delete_secret("env://AF_TEST_ORACLE_TOKEN") is True
    assert env_p.get_secret("env://AF_TEST_ORACLE_TOKEN") is None

    mem = InMemorySecretProvider()
    mem.set_secret("tenant/acme/oracle", "v1")
    mem.rotate_secret("tenant/acme/oracle", "v2")
    assert mem.get_secret("tenant/acme/oracle") == "v2"
    with pytest.raises(KeyError):
        mem.rotate_secret("tenant/acme/missing", "x")

    # Cloud vault blueprints MUST fail loudly rather than faking live success!
    for vault in (AzureKeyVaultProvider(), AWSSecretsManagerProvider(), OCIVaultProvider()):
        with pytest.raises(NotImplementedError):
            vault.get_secret("secret-ref")
