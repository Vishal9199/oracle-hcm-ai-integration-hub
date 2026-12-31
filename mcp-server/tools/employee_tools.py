"""Fine-grained business-oriented MCP tools for employee profile & assignment."""

from typing import Any
from app.client import IntegrationClientError, OrchestrationClient
from app.semantic_mapper import to_semantic_assignment, to_semantic_profile


async def run_get_employee_profile(
    client: OrchestrationClient,
    employee_id: str,
    effective_date: str | None = None,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"personNumber": employee_id}
    if effective_date:
        payload["effectiveDate"] = effective_date
    try:
        data = await client.invoke(
            "employee_profile",
            payload,
            caller_token=caller_token,
            correlation_id=correlation_id,
        )
        return to_semantic_profile(data)
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}


async def run_get_employee_assignment(
    client: OrchestrationClient,
    employee_id: str,
    effective_date: str | None = None,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"personNumber": employee_id}
    if effective_date:
        payload["effectiveDate"] = effective_date
    try:
        data = await client.invoke(
            "employee_assignment",
            payload,
            caller_token=caller_token,
            correlation_id=correlation_id,
        )
        return to_semantic_assignment(data)
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}
