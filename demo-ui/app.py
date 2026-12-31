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


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Oracle HCM AI Integration Hub — Live MCP Demo</title>
<style>
  :root {
    --bg: #0b1120;
    --panel: #111827;
    --panel-2: #1a2335;
    --border: #26334d;
    --text: #e5ecf6;
    --muted: #93a4c3;
    --accent: #38bdf8;
    --accent-2: #6366f1;
    --ok: #22c55e;
    --warn: #f59e0b;
    --err: #ef4444;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: Inter, Segoe UI, system-ui, sans-serif;
    background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column;
  }
  header {
    padding: 14px 24px; border-bottom: 1px solid var(--border); background: var(--panel);
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
  }
  .brand { display: flex; flex-direction: column; }
  .brand h1 { margin: 0; font-size: 16px; font-weight: 700; letter-spacing: 0.2px; }
  .brand span { font-size: 12px; color: var(--muted); }
  .controls { display: flex; align-items: center; gap: 10px; }
  select, button, input {
    font-family: inherit; font-size: 13px; border-radius: 8px; border: 1px solid var(--border);
    background: var(--panel-2); color: var(--text); padding: 8px 12px;
  }
  button { cursor: pointer; font-weight: 600; transition: 0.15s; }
  button:hover { border-color: var(--accent); }
  .btn-primary { background: linear-gradient(135deg, var(--accent-2), var(--accent)); border: none; color: #fff; }
  .btn-warn { border-color: var(--warn); color: var(--warn); }
  .btn-ok { background: var(--ok); border: none; color: #06210f; }
  main { flex: 1; display: grid; grid-template-columns: 1.25fr 1fr; overflow: hidden; }
  .chat-col { display: flex; flex-direction: column; border-right: 1px solid var(--border); overflow: hidden; }
  .chips { padding: 12px 20px; display: flex; flex-wrap: wrap; gap: 8px; border-bottom: 1px solid var(--border); background: #0d1526; }
  .chip { font-size: 12px; padding: 6px 10px; border-radius: 999px; background: var(--panel-2); border: 1px solid var(--border); }
  .messages { flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 14px; }
  .msg { max-width: 88%; padding: 12px 14px; border-radius: 12px; line-height: 1.45; font-size: 13.5px; }
  .msg.user { align-self: flex-end; background: var(--accent-2); color: #fff; }
  .msg.bot { align-self: flex-start; background: var(--panel-2); border: 1px solid var(--border); }
  .msg.err { border-color: var(--err); background: rgba(239,68,68,0.12); }
  .confirm-box { margin-top: 10px; display: flex; gap: 8px; }
  .composer { padding: 14px 20px; border-top: 1px solid var(--border); display: flex; gap: 10px; background: var(--panel); }
  .composer input { flex: 1; padding: 11px 14px; }
  .trace-col { display: flex; flex-direction: column; overflow-y: auto; padding: 18px 20px; gap: 16px; background: #0d1424; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
  .card h2 { margin: 0 0 10px 0; font-size: 12px; text-transform: uppercase; letter-spacing: 0.7px; color: var(--accent); }
  .kv { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12.5px; color: var(--muted); }
  .kv b { color: var(--text); }
  pre {
    margin: 0; font-size: 12px; line-height: 1.45; overflow-x: auto; max-height: 300px;
    background: #080d19; border: 1px solid var(--border); border-radius: 8px; padding: 12px; color: #c7d9f8;
  }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); font-weight: 600; }
  @media (max-width: 900px) { main { grid-template-columns: 1fr; } .trace-col { border-top: 1px solid var(--border); } }
</style>
</head>
<body>
<header>
  <div class="brand">
    <h1>Oracle HCM AI Integration Hub</h1>
    <span>Live MCP Streamable HTTP (:8003/mcp/) → OIC-style Orchestration (:8002) → Oracle HCM / Mock (:8001)</span>
  </div>
  <div class="controls">
    <span id="mode-badge" style="font-size:11px;font-weight:700;padding:4px 8px;border-radius:999px;border:1px solid var(--accent);color:var(--accent);">LOADING</span>
    <input id="emp-id" placeholder="Employee ID" title="Target PersonNumber for quick chips" style="width:120px;" />
    <select id="persona" title="Authenticated Caller Persona">
      <option value="100100">Employee: 100100 (Aarav Sharma)</option>
      <option value="100010">Manager: 100010 (Priya Nair)</option>
      <option value="100001">HR Admin: 100001 (Meera Kulkarni)</option>
    </select>
    <button id="btn-fault" class="btn-warn" onclick="inject503()">Inject 503 (x1)</button>
  </div>
</header>
<main>
  <section class="chat-col">
    <div class="chips">
      <button class="chip" onclick="sendChip('dept2026')">2026 Dept</button>
      <button class="chip" onclick="sendChip('dept2027')">2027 Dept</button>
      <button class="chip" onclick="sendChip('profile')">Profile</button>
      <button class="chip" onclick="sendChip('leave')">Leave Balance</button>
      <button class="chip" onclick="sendChip('applyLeave')">Apply Leave (2-step)</button>
      <button class="chip" onclick="sendChip('goals')">Goals</button>
      <button class="chip" onclick="sendChip('learning')">Learning</button>
      <button class="chip" onclick="sendChip('docs')">Documents</button>
      <button class="chip" style="border-color:#38bdf8;color:#7dd3fc" onclick="sendPreset('What is our annual leave carry-forward policy?')">HR Policy (RAG)</button>
      <button id="chip-403" class="chip" onclick="sendPreset('Show profile for employee 100105')">403 AuthZ Demo</button>
    </div>
    <div id="messages" class="messages">
      <div class="msg bot">Connected to the real <b>FastMCP Server</b>. Choose a persona above and click any chip or type a natural-language request to watch live MCP tool discovery, semantic mapping, RBAC, retries, and 2-step leave confirmation.</div>
    </div>
    <div class="composer">
      <input id="input" placeholder="Ask about profile, effective-dated department, leave, goals, learning, or documents..." onkeydown="if(event.key==='Enter') sendMsg()" />
      <button class="btn-primary" onclick="sendMsg()">Send</button>
    </div>
  </section>
  <aside class="trace-col">
    <div class="card">
      <h2>HR Policy Library (RAG — PDF / MD / TXT)</h2>
      <div style="display:flex;gap:6px;align-items:center;margin-bottom:8px">
        <input type="file" id="rag-file" accept=".pdf,.md,.txt" style="font-size:11px;flex:1" />
        <button onclick="uploadPolicy()">Upload</button>
      </div>
      <div id="rag-meta" style="font-size:11px;color:var(--muted);margin-bottom:6px">Synthesis: —</div>
      <div id="rag-docs" style="font-size:11.5px;display:flex;flex-direction:column;gap:4px"></div>
    </div>
    <div class="card">
      <h2>Live MCP Invocation Trace</h2>
      <div class="kv">
        <span>Tool: <b id="t-name">—</b></span>
        <span>Latency: <b id="t-lat">—</b></span>
        <span>Correlation ID: <b id="t-corr">—</b></span>
      </div>
    </div>
    <div class="card">
      <h2>Semantic MCP Output (JSON)</h2>
      <pre id="t-json">{ "status": "Waiting for first MCP tool call..." }</pre>
    </div>
    <div class="card">
      <h2>3-Layer Semantic Field Mapping</h2>
      <table>
        <thead><tr><th>Oracle HCM</th><th>Integration</th><th>MCP Semantic</th></tr></thead>
        <tbody>
          <tr><td>PersonNumber</td><td>employeeNumber</td><td>employee_id</td></tr>
          <tr><td>DisplayName</td><td>displayName</td><td>full_name</td></tr>
          <tr><td>DepartmentName</td><td>departmentName</td><td>department</td></tr>
          <tr><td>JobName</td><td>jobName</td><td>job_title</td></tr>
          <tr><td>AssignmentStatusType</td><td>assignmentStatus</td><td>employment_status</td></tr>
        </tbody>
      </table>
    </div>
  </aside>
</main>
<script>
const msgs = document.getElementById('messages');
const empInput = document.getElementById('emp-id');
const personaSel = document.getElementById('persona');
let activeMode = 'mock';

fetch('/health').then(r => r.json()).then(h => {
  activeMode = (h.hcmMode || 'mock').toLowerCase();
  const badge = document.getElementById('mode-badge');
  badge.textContent = activeMode.toUpperCase();
  if (activeMode === 'oracle') {
    badge.style.borderColor = '#22c55e';
    badge.style.color = '#22c55e';
    personaSel.value = '100001'; // Default to HR Admin role for broad dev-pod read access
    empInput.placeholder = 'PersonNumber';
    document.getElementById('btn-fault').style.display = 'none';
    document.getElementById('chip-403').style.display = 'none';
  } else {
    empInput.value = '100100';
  }
}).catch(() => {});

function sendChip(kind) {
  const target = (empInput.value || '').trim();
  const who = target ? `employee ${target}` : 'my';
  const whoFor = target ? `for employee ${target}` : '';
  const map = {
    dept2026: target ? `Show assignment for employee ${target} on 2026-12-28` : 'What department am I in on 2026-12-28?',
    dept2027: target ? `Show assignment for employee ${target} on 2027-01-15` : 'What department am I in on 2027-01-15?',
    profile: target ? `Show profile for employee ${target}` : 'Show my employee profile',
    leave: target ? `Show leave balance for employee ${target}` : 'Show my leave balance',
    applyLeave: target ? `Apply annual leave for employee ${target} from 2027-06-02 to 2027-06-03` : 'Apply annual leave from 2027-06-02 to 2027-06-03',
    goals: target ? `Show goals for employee ${target}` : 'Show my goals',
    learning: target ? `Show learning records for employee ${target}` : 'Show my learning courses',
    docs: target ? `Show documents for employee ${target}` : 'Show my documents',
  };
  sendPreset(map[kind] || `Show profile ${whoFor}`.trim());
}

function addMsg(html, cls='bot') {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  d.innerHTML = html;
  msgs.appendChild(d);
  msgs.scrollTop = msgs.scrollHeight;
  return d;
}
function updateTrace(data) {
  document.getElementById('t-name').textContent = data.tool || 'none';
  document.getElementById('t-lat').textContent = data.latencyMs ? data.latencyMs + ' ms' : '—';
  const r = data.result || {};
  document.getElementById('t-corr').textContent = r.correlation_id || r.correlationId || '—';
  document.getElementById('t-json').textContent = JSON.stringify(r, null, 2);
}
function sendPreset(txt) {
  document.getElementById('input').value = txt;
  sendMsg();
}
async function inject503() {
  const res = await fetch('/api/inject-fault', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({mode:'503', count:1})
  });
  const d = await res.json();
  addMsg('⚠️ Injected <b>503 Service Unavailable (count=1)</b> on mock HCM. Next request will auto-retry and recover.', 'bot');
  document.getElementById('t-json').textContent = JSON.stringify(d, null, 2);
}
async function sendMsg() {
  const input = document.getElementById('input');
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  const persona = document.getElementById('persona').value;
  addMsg(text, 'user');
  const res = await fetch('/api/chat', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({persona, message: text})
  });
  const data = await res.json();
  updateTrace(data);
  const r = data.result || {};
  if (r.error) {
    addMsg(`<b>${r.errorCode || 'ERROR'} (${r.httpStatus || ''}):</b> ${r.message || 'Request failed'}`, 'bot err');
  } else if (r.status === 'confirmation_required') {
    const box = addMsg(`<b>Confirmation Required:</b> ${r.message}<div class="confirm-box"><button class="btn-ok" id="c-yes">Confirm & Submit</button><button id="c-no">Cancel</button></div>`, 'bot');
    box.querySelector('#c-yes').onclick = async () => {
      box.querySelector('.confirm-box').remove();
      const cr = await fetch('/api/confirm-leave', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({persona, arguments: data.arguments})
      });
      const cd = await cr.json();
      updateTrace(cd);
      const cr2 = cd.result || {};
      if (cr2.error) addMsg(`<b>${cr2.errorCode}:</b> ${cr2.message}`, 'bot err');
      else addMsg(`✅ Leave <b>${cr2.status}</b>! Absence ID: <b>${cr2.absence_id}</b> (Dept: ${cr2.department_at_leave_date})`, 'bot');
    };
    box.querySelector('#c-no').onclick = () => {
      box.querySelector('.confirm-box').remove();
      addMsg('Cancelled — no transaction submitted to HCM.', 'bot');
    };
  } else if (r.department) {
    addMsg(`<b>${r.full_name}</b> (${r.employee_id}) — Department: <b>${r.department}</b>, Job: ${r.job_title}, Status: ${r.employment_status}, Manager: ${r.manager || 'N/A'}`, 'bot');
  } else if (r.leave_balances) {
    const lines = r.leave_balances.map(b => `${b.leave_type}: <b>${b.remaining_days}</b> left (${b.used_days}/${b.accrued_days})`).join('<br>');
    addMsg(`<b>Leave Balances for ${r.full_name}:</b><br>${lines}`, 'bot');
  } else if (r.goals) {
    addMsg(`<b>${r.total_goals} Goals</b> for ${r.full_name}: ` + r.goals.map(g => `${g.title} (${g.percent_complete}%)`).join(' · '), 'bot');
  } else if (r.learning_records) {
    addMsg(`<b>${r.total_courses} Learning Records</b>: ` + r.learning_records.map(l => `${l.course_code} [${l.completion_status}]`).join(' · '), 'bot');
  } else if (r.documents) {
    addMsg(`<b>${r.total_documents} Document Records</b>: ` + r.documents.map(d => `${d.document_type}: ${d.title}`).join(' · '), 'bot');
  } else if (Array.isArray(r.citations)) {
    const modeTag = `<span class="badge" style="font-size:10px;padding:2px 6px">${escHtml(r.synthesis_mode || 'extractive')}</span>`;
    const cites = r.citations.map(c =>
      `<details style="margin-top:6px;font-size:11.5px;color:#b8c7e0"><summary style="cursor:pointer"><b>${escHtml(c.filename)}</b> · ${escHtml(c.section)} (score ${c.score})</summary><div style="margin-top:4px;padding:6px;background:#0a1222;border-radius:6px">${escHtml(c.excerpt)}</div></details>`
    ).join('');
    addMsg(`<b>HR Policy Answer</b> ${modeTag}<br><div style="margin-top:5px">${escHtml(r.answer || '')}</div>${cites}`, 'bot');
  } else {
    addMsg(r.message || 'Done — inspect the JSON trace on the right.', 'bot');
  }
}
function escHtml(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
async function loadRagDocs() {
  try {
    const d = await fetch('/api/rag/documents').then(r => r.json());
    document.getElementById('rag-meta').textContent = `Synthesis mode: ${(d.synthesisMode || 'extractive').toUpperCase()} (${(d.documents||[]).length} doc(s))`;
    const box = document.getElementById('rag-docs');
    if (!d.documents || !d.documents.length) { box.textContent = 'No policy documents indexed.'; return; }
    box.innerHTML = d.documents.map(doc =>
      `<div style="display:flex;justify-content:space-between;align-items:center;padding:4px 6px;background:#0a1222;border-radius:6px">
        <span><b>${escHtml(doc.filename)}</b> <span style="color:var(--muted)">(${doc.file_type}, ${doc.chunk_count} chunks)</span></span>
        <button style="padding:2px 6px;font-size:10px" onclick="deletePolicy('${escHtml(doc.doc_id)}')">Del</button>
      </div>`
    ).join('');
  } catch (e) {}
}
async function uploadPolicy() {
  const f = document.getElementById('rag-file').files[0];
  if (!f) { alert('Choose a .pdf, .md, or .txt HR policy file first.'); return; }
  const fd = new FormData();
  fd.append('file', f);
  const r = await fetch('/api/rag/upload', { method: 'POST', body: fd });
  if (!r.ok) { alert('Upload failed: ' + await r.text()); return; }
  const d = await r.json();
  document.getElementById('rag-file').value = '';
  addMsg(`📄 Indexed <b>${escHtml(d.filename)}</b> (${d.chunk_count} searchable chunks). Ask a question about it anytime!`, 'bot');
  loadRagDocs();
}
async function deletePolicy(docId) {
  await fetch('/api/rag/documents/' + encodeURIComponent(docId), { method: 'DELETE' });
  loadRagDocs();
}
loadRagDocs();
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return HTML_PAGE


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8004)
