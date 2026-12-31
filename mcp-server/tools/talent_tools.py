"""Fine-grained MCP tools for goals and learner learning records."""

from typing import Any
from app.client import IntegrationClientError, OrchestrationClient
from app.semantic_mapper import to_semantic_goals, to_semantic_learning


async def run_get_employee_goals(
    client: OrchestrationClient,
    employee_id: str,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    try:
        data = await client.invoke(
            "employee_goals",
            {"personNumber": employee_id},
            caller_token=caller_token,
            correlation_id=correlation_id,
        )
        return to_semantic_goals(data)
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}


async def run_get_employee_learning_records(
    client: OrchestrationClient,
    employee_id: str,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    try:
        data = await client.invoke(
            "employee_learning",
            {"personNumber": employee_id},
            caller_token=caller_token,
            correlation_id=correlation_id,
        )
        return to_semantic_learning(data)
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}
