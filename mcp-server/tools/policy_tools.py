"""MCP tool handler for HR Policy RAG search & cited Q&A."""

from typing import Any
from app.rag import rag_store


async def run_search_hr_policy(
    _client: Any = None,
    query: str = "",
    top_k: int = 3,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    _ = (_client, caller_token)
    result = await rag_store.ask(query, top_k=top_k)
    if correlation_id:
        result["correlation_id"] = correlation_id
    return result
