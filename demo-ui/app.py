r"""Minimal, zero-extra-dependency Web Demo UI for interview screen-shares.

Connects directly to the REAL MCP Server (http://127.0.0.1:8003/mcp/) over
Streamable HTTP using `mcp.ClientSession` — NO Docker and NO paid LLM API key required.

Run:
    .\.venv\Scripts\python.exe demo-ui/app.py
Open:
    http://127.0.0.1:8004
"""

import base64
import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path
from typing import Any
import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT / "scripts"))

# Reuse the intent parser from chat-demo.py cleanly
import importlib.util

_spec = importlib.util.spec_from_file_location("chat_demo", ROOT / "scripts" / "chat-demo.py")
_chat_demo = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(_chat_demo)  # type: ignore[union-attr]

MCP_URL = "http://127.0.0.1:8003/mcp/"
MCP_REST_BASE = "http://127.0.0.1:8003"
DEMO_TOKEN_URL = "http://127.0.0.1:8001/mock/demo-token"
FAULT_URL = "http://127.0.0.1:8001/mock/failure-mode"

app = FastAPI(title="Oracle HCM AI Integration Hub — Web Demo UI")


class ChatRequest(BaseModel):
    persona: str = "100100"
    message: str


class ConfirmLeaveRequest(BaseModel):
    persona: str = "100100"
    arguments: dict[str, Any]


class FaultRequest(BaseModel):
    mode: str = "503"
    count: int = 1


def _mint_local_caller_token(persona: str) -> str:
    """Mints a local Boundary-1 caller JWT using APP_JWT_SECRET when mock-hcm-api is offline."""
    secret = os.environ.get("APP_JWT_SECRET", "dev-local-only-change-me-32-chars-minimum")
    issuer = os.environ.get("APP_JWT_ISSUER", "oracle-hcm-ai-integration-hub")
    audience = os.environ.get("APP_JWT_AUDIENCE", "hcm-integration-api")
    now = int(time.time())
    role = "admin" if persona == "100001" else ("manager" if persona == "100010" else "employee")
    claims = {
        "iss": issuer,
        "aud": audience,
        "iat": now,
        "exp": now + 3600,
        "sub": f"demo-ui:{persona}",
        "personNumber": persona,
        "role": role,
        "scope": "hcm.read hcm.absence.write hcm.admin" if role == "admin" else "hcm.read hcm.absence.write",
        "managedPersonNumbers": ["100100", "100101", "100102", "100103", "100104"] if role == "manager" else [],
    }
    def b64(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")
    hdr = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    pl = b64(json.dumps(claims).encode("utf-8"))
    sig = b64(hmac.new(secret.encode("utf-8"), f"{hdr}.{pl}".encode("ascii"), hashlib.sha256).digest())
    return f"{hdr}.{pl}.{sig}"


async def _call_mcp(
    persona: str, tool_name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    t0 = time.perf_counter()
    if os.environ.get("HCM_MODE", "mock") == "oracle":
        token = _mint_local_caller_token(persona)
    else:
        async with httpx.AsyncClient(timeout=5.0) as hc:
            tok_resp = await hc.post(DEMO_TOKEN_URL, json={"personNumber": persona})
            tok_resp.raise_for_status()
            token = tok_resp.json()["access_token"]

    async with streamablehttp_client(
        MCP_URL, headers={"Authorization": f"Bearer {token}"}
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            res = await session.call_tool(tool_name, arguments=arguments)
            parsed = json.loads(res.content[0].text)
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {
        "tool": tool_name,
        "arguments": arguments,
        "latencyMs": latency_ms,
        "result": parsed,
    }


@app.get("/health")
async def health() -> dict[str, str]:
    return {
        "status": "healthy",
        "service": "demo-ui",
        "hcmMode": os.environ.get("HCM_MODE", "mock"),
    }


@app.get("/api/rag/documents")
async def rag_list_documents() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(f"{MCP_REST_BASE}/rag/documents")
        return r.json()


@app.post("/api/rag/upload")
async def rag_upload_document(file: UploadFile = File(...)) -> dict[str, Any]:
    data = await file.read()
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(
            f"{MCP_REST_BASE}/rag/documents/upload",
            files={"file": (file.filename or "policy.txt", data, file.content_type or "application/octet-stream")},
        )
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.text)
        return r.json()


@app.delete("/api/rag/documents/{doc_id}")
async def rag_delete_document(doc_id: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.delete(f"{MCP_REST_BASE}/rag/documents/{doc_id}")
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.text)
        return r.json()


@app.post("/api/chat")
async def chat(req: ChatRequest) -> dict[str, Any]:
    parsed = _chat_demo.parse_intent(req.message, req.persona)
    if not parsed:
        return {
            "tool": None,
            "latencyMs": 0,
            "result": {
                "message": (
                    "Try a specific HR request such as 'Show my profile on 2026-12-28', "
                    "'What department am I in on 2027-01-15?', or "
                    "'Apply annual leave from 2027-05-03 to 2027-05-04'."
                )
            },
        }
    tool_name, args = parsed
    try:
        return await _call_mcp(req.persona, tool_name, args)
    except Exception as exc:
        return {
            "tool": tool_name,
            "arguments": args,
            "latencyMs": 0,
            "result": {"error": True, "message": str(exc)},
        }


@app.post("/api/confirm-leave")
async def confirm_leave(req: ConfirmLeaveRequest) -> dict[str, Any]:
    args = dict(req.arguments)
    args["confirmed"] = True
    try:
        return await _call_mcp(req.persona, "create_employee_absence", args)
    except Exception as exc:
        return {
            "tool": "create_employee_absence",
            "arguments": args,
            "latencyMs": 0,
            "result": {"error": True, "message": str(exc)},
        }


@app.post("/api/inject-fault")
async def inject_fault(req: FaultRequest) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=5.0) as hc:
        r = await hc.post(FAULT_URL, json={"mode": req.mode, "count": req.count})
        return r.json()


UI_HTML_FILE = Path(__file__).resolve().parent / "index.html"


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return UI_HTML_FILE.read_text(encoding="utf-8")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8004)
