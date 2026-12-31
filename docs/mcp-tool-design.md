# MCP Tool Design & Semantic Mapping

## 1. Exposed Tools (Official `FastMCP` SDK)
| Tool Name | Type | Purpose | Safety Guardrail |
| --- | --- | --- | --- |
| `get_employee_profile` | Read | Profile + active assignment + legal employer | Server-side AuthZ |
| `get_employee_assignment` | Read | Date-effective assignment lookup | Server-side AuthZ |
| `get_employee_leave_information` | Read | Leave balances + history | Server-side AuthZ |
| `create_employee_absence` | **Write** | Submit leave request | **Two-step confirmation (`confirmed=false` → `confirmed=true`)** + `Idempotency-Key` |
| `get_employee_goals` | Read | Performance/development goals | Server-side AuthZ |
| `get_employee_learning_records` | Read | Assigned/completed courses | Server-side AuthZ |
| `get_employee_documents` | Read | Document metadata only (no raw files/PII) | Server-side AuthZ |

## 2. Why Fine-Grained Tools Beat a Monolithic `do_anything_in_hcm()` Tool
1. **Authorization:** Read vs. write permissions can be scoped per tool (`create_employee_absence` requires `hcm.absence.write` + explicit confirmation).
2. **Discoverability:** LLMs pick the exact right tool accurately when names & descriptions describe narrow business intents.
3. **Observability:** Per-tool invocation latency, error rate, and audit logs are immediately actionable.
4. **Testing:** Each tool has an independent Pydantic input contract and small unit test footprint.
5. **Maintainability:** Changing how Goals are fetched from Fusion never risks breaking Absence submissions.
6. **Least-Privilege AI Safety:** You can disable write tools completely for read-only HR chatbot personas.

## 3. Transports Supported
- **Streamable HTTP** (`http://127.0.0.1:8003/mcp`) — standard remote MCP transport for enterprise gateways.
- **stdio** (`python -m app.server --stdio`) — standard local transport for Claude Desktop, Cursor, and MCP Inspector.
