"""Official Model Context Protocol (MCP) Server using FastMCP (mcp Python SDK).

Supports:
- Transport 1: Streamable HTTP at /mcp (standard remote MCP transport)
- Transport 2: stdio (run `python -m app.server --stdio` for Claude Desktop / Cursor)

Routes all 7 fine-grained business tools to either:
- Local integration-service (ORCHESTRATION_MODE=local), OR
- Live Oracle Integration Cloud REST Triggers (ORCHESTRATION_MODE=oic).
"""

import argparse
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from mcp.server.fastmcp import Context, FastMCP

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("mcp_server")
from app.client import orchestration_client
from app.config import settings
from app.rag import active_synthesis_mode, rag_store
from schemas.tool_models import CreateAbsenceInput, EmployeeQueryInput
from tools.document_tools import run_get_employee_documents
from tools.employee_tools import run_get_employee_assignment, run_get_employee_profile
from tools.leave_tools import (
    run_create_employee_absence,
    run_get_employee_leave_information,
    run_withdraw_employee_absence,
)
from tools.policy_tools import run_search_hr_policy
from tools.talent_tools import run_get_employee_goals, run_get_employee_learning_records

mcp = FastMCP(
    "Oracle HCM AI Integration Hub",
    stateless_http=True,
    streamable_http_path="/",
)


def _extract_caller_headers(ctx: Context | None) -> tuple[str | None, str | None]:
    """Extracts Authorization bearer token & X-Correlation-Id from HTTP MCP requests when present."""
    if ctx is None:
        return None, None
    try:
        req = ctx.request_context.request
        if req is None:
            return None, None
        auth = req.headers.get("authorization", "")
        token = auth[len("Bearer ") :].strip() if auth.lower().startswith("bearer ") else None
        corr_id = req.headers.get("x-correlation-id")
        return token, corr_id
    except Exception:
        return None, None


@mcp.tool(
    name="get_employee_profile",
    description=(
        "Retrieve an employee's enterprise profile (name, email, department, job title, "
        "manager, legal employer, employment status). Supports date-effective lookup via "
        "effective_date (YYYY-MM-DD)."
    ),
)
async def get_employee_profile(
    employee_id: str,
    effective_date: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    validated = EmployeeQueryInput(employee_id=employee_id, effective_date=effective_date)
    token, corr_id = _extract_caller_headers(ctx)
    return await run_get_employee_profile(
        orchestration_client,
        validated.employee_id,
        validated.effective_date,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="get_employee_assignment",
    description=(
        "Retrieve an employee's active assignment details (department, job title, location, "
        "business unit, manager, effective dates). Pass effective_date (YYYY-MM-DD) for "
        "historical or future-dated Oracle HCM queries."
    ),
)
async def get_employee_assignment(
    employee_id: str,
    effective_date: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    validated = EmployeeQueryInput(employee_id=employee_id, effective_date=effective_date)
    token, corr_id = _extract_caller_headers(ctx)
    return await run_get_employee_assignment(
        orchestration_client,
        validated.employee_id,
        validated.effective_date,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="get_employee_leave_information",
    description=(
        "Retrieve an employee's current leave balances and submitted absence history."
    ),
)
async def get_employee_leave_information(
    employee_id: str,
    ctx: Context | None = None,
) -> dict[str, Any]:
    validated = EmployeeQueryInput(employee_id=employee_id)
    token, corr_id = _extract_caller_headers(ctx)
    return await run_get_employee_leave_information(
        orchestration_client,
        validated.employee_id,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="create_employee_absence",
    description=(
        "Submit a leave/absence request for an employee. SAFETY RULE: First call with "
        "confirmed=false to preview the request and ask the user for explicit confirmation. "
        "Only call with confirmed=true after the user explicitly confirms."
    ),
)
async def create_employee_absence(
    employee_id: str,
    leave_type: str,
    start_date: str,
    end_date: str,
    comments: str | None = None,
    confirmed: bool = False,
    idempotency_key: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    validated = CreateAbsenceInput(
        employee_id=employee_id,
        leave_type=leave_type,
        start_date=start_date,
        end_date=end_date,
        comments=comments,
        confirmed=confirmed,
        idempotency_key=idempotency_key,
    )
    token, corr_id = _extract_caller_headers(ctx)
    return await run_create_employee_absence(
        orchestration_client,
        validated.employee_id,
        validated.leave_type,
        validated.start_date,
        validated.end_date,
        validated.comments,
        validated.confirmed,
        validated.idempotency_key,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="get_employee_goals",
    description="Retrieve an employee's performance and development goals.",
)
async def get_employee_goals(
    employee_id: str,
    ctx: Context | None = None,
) -> dict[str, Any]:
    validated = EmployeeQueryInput(employee_id=employee_id)
    token, corr_id = _extract_caller_headers(ctx)
    return await run_get_employee_goals(
        orchestration_client,
        validated.employee_id,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="get_employee_learning_records",
    description="Retrieve an employee's assigned and completed learning courses.",
)
async def get_employee_learning_records(
    employee_id: str,
    ctx: Context | None = None,
) -> dict[str, Any]:
    validated = EmployeeQueryInput(employee_id=employee_id)
    token, corr_id = _extract_caller_headers(ctx)
    return await run_get_employee_learning_records(
        orchestration_client,
        validated.employee_id,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="get_employee_documents",
    description="Retrieve an employee's HR document records (metadata only, no attachments).",
)
async def get_employee_documents(
    employee_id: str,
    ctx: Context | None = None,
) -> dict[str, Any]:
    validated = EmployeeQueryInput(employee_id=employee_id)
    token, corr_id = _extract_caller_headers(ctx)
    return await run_get_employee_documents(
        orchestration_client,
        validated.employee_id,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="withdraw_employee_absence",
    description="Withdraw an existing absence record by absence_id for an authorized employee.",
)
async def withdraw_employee_absence(
    employee_id: str,
    absence_id: str,
    comments: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    token, corr_id = _extract_caller_headers(ctx)
    return await run_withdraw_employee_absence(
        orchestration_client,
        employee_id,
        absence_id,
        comments=comments,
        caller_token=token,
        correlation_id=corr_id,
    )


@mcp.tool(
    name="search_hr_policy",
    description=(
        "Search uploaded HR policy documents (.md, .txt, .pdf) using RAG and return a "
        "citation-grounded answer covering leave carry-forward, sick leave rules, notice periods, "
        "approval workflows, and other company policies."
    ),
)
async def search_hr_policy(
    query: str,
    top_k: int = 3,
    ctx: Context | None = None,
) -> dict[str, Any]:
    _, corr_id = _extract_caller_headers(ctx)
    return await run_search_hr_policy(query=query, top_k=top_k, correlation_id=corr_id)


TOOL_DISPATCH = {
    "get_employee_profile": run_get_employee_profile,
    "get_employee_assignment": run_get_employee_assignment,
    "get_employee_leave_information": run_get_employee_leave_information,
    "create_employee_absence": run_create_employee_absence,
    "withdraw_employee_absence": run_withdraw_employee_absence,
    "get_employee_goals": run_get_employee_goals,
    "get_employee_learning_records": run_get_employee_learning_records,
    "get_employee_documents": run_get_employee_documents,
    "search_hr_policy": run_search_hr_policy,
}


# --- Phase 10: MCP Resources & Prompts (Enterprise Context Exposure) ---
@mcp.resource("agentfabric://capabilities")
def resource_capabilities() -> str:
    """Exposes registered AgentFabric enterprise capability metadata as JSON."""
    return json.dumps(
        {
            "platform": "AgentFabric",
            "orchestration_mode": settings.orchestration_mode,
            "tools": sorted(TOOL_DISPATCH.keys()),
            "write_tools": ["create_employee_absence", "withdraw_employee_absence"],
        },
        indent=2,
    )


@mcp.resource("agentfabric://semantic-mapping")
def resource_semantic_mapping() -> str:
    """Exposes canonical semantic field mappings for AI agent grounding."""
    return json.dumps(
        {
            "Employee": {
                "PersonNumber": "employee_id",
                "DisplayName": "full_name",
                "DepartmentName": "department",
                "JobName": "job_title",
                "AssignmentStatusType": "employment_status",
            }
        },
        indent=2,
    )


@mcp.prompt(name="governed_leave_request")
def prompt_governed_leave_request(employee_id: str, start_date: str, end_date: str, leave_type: str = "Annual Leave") -> str:
    """Reusable governed workflow prompt enforcing preview before write execution."""
    return (
        f"Prepare a {leave_type} request for employee {employee_id} from {start_date} to {end_date}. "
        "FIRST call create_employee_absence with confirmed=false to retrieve the preview, "
        "present the balance and department clearly, and WAIT for explicit user confirmation "
        "before calling with confirmed=true."
    )


@mcp.prompt(name="employee_onboarding_plan")
def prompt_employee_onboarding_plan(employee_name: str) -> str:
    """Reusable multi-system onboarding planning prompt (Oracle HCM + ServiceNow)."""
    return (
        f"Prepare a governed onboarding execution plan for {employee_name}. "
        "Do NOT execute writes automatically; list target systems, risk level, and required approvals first."
    )


mcp_http_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Oracle HCM AI Integration Hub — Official MCP Server",
    description=(
        "Real Model Context Protocol (MCP) server built with FastMCP. "
        "Connect MCP clients to /mcp (Streamable HTTP) or run with --stdio."
    ),
    version="1.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def correlation_and_logging_middleware(request: Request, call_next):
    corr_id = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Correlation-Id"] = corr_id
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "service": "mcp-server",
                "correlationId": corr_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "durationMs": duration_ms,
                "orchestrationMode": settings.orchestration_mode,
            }
        )
    )
    return response


@app.get("/health", tags=["Operations"])
async def health() -> dict[str, Any]:
    return {
        "status": "healthy",
        "service": "mcp-server",
        "protocol": "Model Context Protocol (FastMCP)",
        "transport": "streamable-http",
        "mcpEndpoint": "/mcp",
        "orchestrationMode": settings.orchestration_mode,
        "toolCount": len(TOOL_DISPATCH),
        "ragSynthesisMode": active_synthesis_mode(),
        "ragDocumentCount": len(rag_store.list_documents()),
    }


@app.get("/rag/documents", tags=["HR Policy RAG"])
async def list_rag_documents() -> dict[str, Any]:
    return {
        "synthesisMode": active_synthesis_mode(),
        "documents": rag_store.list_documents(),
    }


@app.post("/rag/documents/upload", status_code=201, tags=["HR Policy RAG"])
async def upload_rag_document(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 15 MB upload limit.")
    try:
        return rag_store.ingest_document(file.filename or "policy.txt", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/rag/documents/{doc_id}", tags=["HR Policy RAG"])
async def delete_rag_document(doc_id: str) -> dict[str, Any]:
    if not rag_store.delete_document(doc_id):
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found")
    return {"deleted": True, "doc_id": doc_id}


@app.post("/rag/ask", tags=["HR Policy RAG"])
async def ask_rag(payload: dict[str, Any]) -> dict[str, Any]:
    query = str(payload.get("query") or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="Missing 'query'")
    top_k = int(payload.get("top_k", 3))
    return await rag_store.ask(query, top_k=top_k)


@app.get("/tools", tags=["MCP Inspection"])
async def list_tools_rest() -> dict[str, Any]:
    """Convenience inspection endpoint for Postman/debugging alongside native MCP list_tools."""
    tools = await mcp.list_tools()
    return {
        "count": len(tools),
        "tools": [
            {
                "name": t.name,
                "description": t.description,
                "inputSchema": t.inputSchema,
            }
            for t in tools
        ],
    }


@app.post("/tools/{tool_name}/invoke", tags=["MCP Inspection"])
async def invoke_tool_rest(
    tool_name: str,
    arguments: dict[str, Any],
    authorization: str | None = Header(default=None),
    x_correlation_id: str | None = Header(default=None, alias="X-Correlation-Id"),
) -> dict[str, Any]:
    """REST debug adapter for Postman; real AI agents use JSON-RPC over /mcp or stdio."""
    fn = TOOL_DISPATCH.get(tool_name)
    if not fn:
        raise HTTPException(status_code=404, detail=f"Unknown MCP tool '{tool_name}'")
    token = (
        authorization[len("Bearer ") :].strip()
        if authorization and authorization.lower().startswith("bearer ")
        else None
    )
    return await fn(
        orchestration_client,
        **arguments,
        caller_token=token,
        correlation_id=x_correlation_id,
    )


app.mount("/mcp", mcp_http_app)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Oracle HCM AI Integration Hub MCP Server")
    parser.add_argument(
        "--stdio",
        action="store_true",
        help="Run using stdio transport (for Claude Desktop / Cursor / local MCP hosts)",
    )
    args = parser.parse_args()
    if args.stdio:
        mcp.run(transport="stdio")
    else:
        uvicorn.run(app, host="127.0.0.1", port=settings.mcp_server_port)
