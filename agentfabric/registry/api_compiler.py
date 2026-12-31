"""Prototype API-to-Agent Compiler.

Pipeline:
  Discover -> Inspect schemas -> Identify operations -> Infer semantic entity
  -> Generate canonical schema -> Generate DRAFT Capability + validation rules
  + policy template + generated test cases.

SAFETY INVARIANT: Compiled capabilities ALWAYS enter LifecycleStatus.DRAFT.
They can NEVER become active/callable in production without REVIEW -> APPROVED -> PUBLISHED.
"""

import re
from typing import Any
from agentfabric.domain import (
    AccessMode,
    ApprovalType,
    Capability,
    LifecycleStatus,
    RiskLevel,
)

ENTITY_KEYWORDS: list[tuple[str, str]] = [
    ("leave", "Leave"),
    ("absence", "Leave"),
    ("assignment", "Assignment"),
    ("goal", "Goal"),
    ("learning", "LearningRecord"),
    ("document", "Document"),
    ("incident", "Incident"),
    ("ticket", "Incident"),
    ("customer", "Customer"),
    ("invoice", "Invoice"),
    ("employee", "Employee"),
    ("worker", "Employee"),
    ("profile", "Employee"),
]


def _infer_entity(path: str, summary: str) -> str:
    text = f"{path} {summary}".lower()
    for kw, entity in ENTITY_KEYWORDS:
        if kw in text:
            return entity
    return "GenericRecord"


def _infer_access_mode(method: str, path: str, summary: str) -> AccessMode:
    m = method.upper()
    text = f"{path} {summary}".lower()
    # Read-style POST orchestration endpoints (e.g. /integrations/employee-profile)
    if m == "GET":
        return AccessMode.READ
    if m == "POST" and any(w in text for w in ("profile", "assignment", "leave-info", "goals", "learning", "documents", "search", "lookup", "query")):
        if not any(w in text for w in ("request", "create", "submit", "apply", "update", "withdraw", "delete")):
            return AccessMode.READ
    return AccessMode.WRITE


def _to_snake_name(method: str, path: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", path.strip("/")).strip("_").lower()
    cleaned = re.sub(r"^(integrations_|hcmrestapi_resources_[\d_]+_)", "", cleaned)
    return f"{method.lower()}_{cleaned}"[:64]


def compile_from_openapi(
    openapi_doc: dict[str, Any], *, connector_id: str
) -> list[Capability]:
    """Compiles an OpenAPI 3.0 document into DRAFT Capability definitions."""
    capabilities: list[Capability] = []
    paths = openapi_doc.get("paths", {})
    for path, methods in paths.items():
        if path in {"/health", "/openapi.json"}:
            continue
        for method, spec in methods.items():
            if method.lower() not in {"get", "post", "patch", "put", "delete"}:
                continue
            summary = spec.get("summary") or spec.get("description") or f"{method.upper()} {path}"
            entity = _infer_entity(path, summary)
            access_mode = _infer_access_mode(method, path, summary)
            cap_name = spec.get("operationId") or _to_snake_name(method, path)
            cap_name = re.sub(r"[^a-zA-Z0-9_]+", "_", cap_name).strip("_").lower()[:64]
            risk = RiskLevel.LOW if access_mode == AccessMode.READ else RiskLevel.MEDIUM
            approval_type = ApprovalType.USER_CONFIRMATION if access_mode == AccessMode.WRITE else None

            input_schema = (
                spec.get("requestBody", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema", {"type": "object"})
            )
            validation_rules = ["Validate caller identity and tenant_id before invocation"]
            if access_mode == AccessMode.WRITE:
                validation_rules.extend(
                    [
                        "Require explicit approval/confirmation before execution",
                        "Require Idempotency-Key and post-execution verification",
                    ]
                )

            policy_template = {
                "effect": "REQUIRE_APPROVAL" if access_mode == AccessMode.WRITE else "ALLOW",
                "risk_level": risk.value,
                "approval_type": approval_type.value if approval_type else None,
                "require_tenant_match": True,
            }

            test_cases = [
                {"name": f"{cap_name}_happy_path", "expect_policy": policy_template["effect"]},
                {"name": f"{cap_name}_cross_tenant_denied", "expect_policy": "DENY"},
            ]

            capabilities.append(
                Capability(
                    capability_id=f"{connector_id}.{cap_name}",
                    connector_id=connector_id,
                    name=cap_name,
                    description=str(summary)[:300],
                    entity=entity,
                    access_mode=access_mode,
                    input_schema=input_schema,
                    output_schema={"type": "object"},
                    lifecycle_status=LifecycleStatus.DRAFT,  # NEVER auto-publish!
                    source="openapi",
                    validation_rules=validation_rules,
                    policy_template=policy_template,
                    generated_test_cases=test_cases,
                )
            )
    return capabilities


def compile_from_oracle_describe(
    resource_name: str, describe_doc: dict[str, Any], *, connector_id: str = "oracle_hcm"
) -> Capability:
    """Compiles a Fusion /describe metadata snippet into a DRAFT Capability."""
    entity = _infer_entity(resource_name, "")
    fields = describe_doc.get("attributes") or describe_doc.get("fields") or {}
    return Capability(
        capability_id=f"{connector_id}.describe_{resource_name.lower()}",
        connector_id=connector_id,
        name=f"get_{resource_name.lower()}",
        description=f"Auto-discovered Oracle HCM resource '{resource_name}' (requires review before publish)",
        entity=entity,
        access_mode=AccessMode.READ,
        input_schema={"type": "object", "properties": {"id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {k: {"type": "string"} for k in list(fields.keys())[:20]}},
        lifecycle_status=LifecycleStatus.DRAFT,
        source="describe",
        validation_rules=["Verify data security policies and DFFs before review"],
        policy_template={"effect": "ALLOW", "risk_level": "LOW", "require_tenant_match": True},
        generated_test_cases=[{"name": f"{resource_name}_read_smoke", "expect_policy": "ALLOW"}],
    )
