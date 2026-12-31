"""Fine-grained MCP tool for HR document records."""

from typing import Any
from app.client import IntegrationClientError, OrchestrationClient
from app.semantic_mapper import to_semantic_documents


async def run_get_employee_documents(
    client: OrchestrationClient,
    employee_id: str,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    try:
        data = await client.invoke(
            "employee_documents",
            {"personNumber": employee_id},
            caller_token=caller_token,
            correlation_id=correlation_id,
        )
        return to_semantic_documents(data)
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}
