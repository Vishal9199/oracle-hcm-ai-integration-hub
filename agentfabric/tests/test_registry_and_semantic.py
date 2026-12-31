"""Phase 4 & 5 tests: Capability Registry, Tool Registry, API-to-Agent Compiler, and Semantic Layer."""

import json
from pathlib import Path
import pytest
from agentfabric.domain import AccessMode, Environment, LifecycleStatus, RiskLevel, Tool
from agentfabric.registry import (
    CapabilityRegistry,
    ToolRegistry,
    compile_from_openapi,
    compile_from_oracle_describe,
)
from agentfabric.semantic import CANONICAL_ONTOLOGY, SemanticMapper, validate_canonical

ROOT = Path(__file__).resolve().parents[2]


def test_capability_lifecycle_blocks_draft_to_published_jump():
    reg = CapabilityRegistry()
    cap = compile_from_oracle_describe("workers", {"attributes": {"PersonNumber": "str"}})
    assert cap.lifecycle_status == LifecycleStatus.DRAFT
    reg.register(cap)

    with pytest.raises(ValueError, match="Illegal lifecycle transition"):
        reg.transition(cap.capability_id, LifecycleStatus.PUBLISHED)

    reg.transition(cap.capability_id, LifecycleStatus.REVIEW, actor="fde-lead")
    reg.transition(cap.capability_id, LifecycleStatus.APPROVED, actor="sec-arch")
    pub = reg.transition(
        cap.capability_id,
        LifecycleStatus.PUBLISHED,
        actor="release-mgr",
        to_environment=Environment.PROD,
    )
    assert pub.lifecycle_status == LifecycleStatus.PUBLISHED
    assert pub.promotion.to_environment == Environment.PROD


def test_api_compiler_compiles_real_exported_openapi_to_draft():
    spec_path = ROOT / "oic-artifacts" / "openapi" / "integration-service.openapi.json"
    doc = json.loads(spec_path.read_text(encoding="utf-8"))
    caps = compile_from_openapi(doc, connector_id="oracle_hcm")
    assert len(caps) >= 5
    # Every generated capability MUST start in DRAFT
    assert all(c.lifecycle_status == LifecycleStatus.DRAFT for c in caps)
    # Write endpoint should produce REQUIRE_APPROVAL template
    leave_caps = [c for c in caps if "leave_request" in c.name or "leave-request" in c.description.lower()]
    assert leave_caps and leave_caps[0].policy_template["effect"] == "REQUIRE_APPROVAL"


def test_tool_registry_exposes_only_published_tools():
    tr = ToolRegistry()
    draft_tool = Tool(
        name="draft_tool",
        description="not ready",
        connector="oracle_hcm",
        capability="oracle_hcm.draft",
        lifecycle_status=LifecycleStatus.DRAFT,
    )
    tr.register(draft_tool)
    assert tr.list_callable_tools() == []

    tr.publish("draft_tool")
    assert [t.name for t in tr.list_callable_tools()] == ["draft_tool"]


def test_semantic_layer_maps_oracle_and_servicenow_and_redacts_pii():
    assert {"Employee", "Leave", "Incident", "Customer", "Invoice"}.issubset(CANONICAL_ONTOLOGY.keys())
    mapper = SemanticMapper()

    emp = mapper.map_to_canonical(
        "oracle_hcm",
        "Employee",
        {"PersonNumber": "100100", "DisplayName": "Rahul Verma", "DepartmentName": "IT", "national_id": "SECRET"},
    )
    assert emp["employee_id"] == "100100" and emp["department"] == "IT"
    assert validate_canonical("Employee", emp) == []

    # Invalid date detected
    assert validate_canonical("Leave", {"leave_id": "1", "start_date": "01-05-2027"})

    # Sensitive field redaction
    safe, redacted = mapper.redact_sensitive("Employee", {**emp, "salary": 150000})
    assert "salary" not in safe and "salary" in redacted

    # ServiceNow canonical mapping
    inc = mapper.map_to_canonical(
        "servicenow",
        "Incident",
        {"sys_id": "abc123", "number": "INC001001", "short_description": "Laptop provisioning", "state": "New"},
    )
    assert inc["incident_id"] == "abc123" and inc["title"] == "Laptop provisioning"
    assert validate_canonical("Incident", inc) == []
