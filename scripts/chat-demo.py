"""Minimal natural-language CLI chat demo backed by the REAL MCP Server (Streamable HTTP).

Works with ZERO paid LLM API keys by parsing natural-language intents locally and
invoking real JSON-RPC MCP tools via `mcp.ClientSession` over `/mcp/`.

Usage:
    python scripts/chat-demo.py --persona 100100
    python scripts/chat-demo.py --persona 100100 --prompt "What department am I in on 2027-01-15?"
"""

import argparse
import asyncio
import json
import re
from typing import Any
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

MCP_URL = "http://127.0.0.1:8003/mcp/"
DEMO_TOKEN_URL = "http://127.0.0.1:8001/mock/demo-token"


def _extract_employee_id(text: str, default_id: str) -> str:
    # Strip ISO dates first so years like 2026/2027 are never mistaken for PersonNumbers
    cleaned = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", text)
    # Match explicit phrases like "employee 5514", "person 100105", "id E12345", "for 5514"
    explicit = re.search(
        r"\b(?:employee|worker|person|emp|id|for)\s+#?([A-Za-z0-9_-]{2,20})\b",
        cleaned,
        re.IGNORECASE,
    )
    if explicit:
        candidate = explicit.group(1)
        if candidate.lower() not in {"me", "my", "the", "a", "an", "on", "in", "is", "from"} and any(c.isdigit() for c in candidate):
            return candidate
    # Fallback: standalone 4-10 digit number not matching a calendar year
    standalone = re.search(r"\b(\d{4,10})\b", cleaned)
    if standalone and standalone.group(1) not in {"2024", "2025", "2026", "2027", "2028", "2029", "2030"}:
        return standalone.group(1)
    return default_id


def _extract_dates(text: str) -> list[str]:
    return re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", text)


def _extract_leave_type(text: str) -> str:
    low = text.lower()
    if "sick" in low:
        return "Sick Leave"
    if "casual" in low:
        return "Casual Leave"
    if "unpaid" in low:
        return "Unpaid Leave"
    return "Annual Leave"


def parse_intent(text: str, default_emp: str) -> tuple[str, dict[str, Any]] | None:
    low = text.lower().strip()
    emp_id = _extract_employee_id(text, default_emp)
    dates = _extract_dates(text)

    # Write intent: match any action verb + leave/absence/vacation/pto phrase
    is_write_leave = bool(
        re.search(
            r"\b(apply|submit|request|create|book|take|file)\b.*\b(leave|absence|vacation|pto)\b",
            low,
        )
    )
    if is_write_leave:
        if len(dates) < 2:
            return None  # Ask caller for missing start/end dates
        return (
            "create_employee_absence",
            {
                "employee_id": emp_id,
                "leave_type": _extract_leave_type(text),
                "start_date": dates[0],
                "end_date": dates[1],
                "comments": "Submitted via MCP CLI Demo",
                "confirmed": False,
            },
        )
    if re.search(r"\b(withdraw|cancel)\b.*\b(leave|absence)\b", low):
        id_match = re.search(r"\b(?:absence|id|#)\s*(\d+)\b", low)
        if not id_match:
            return None
        return (
            "withdraw_employee_absence",
            {"employee_id": emp_id, "absence_id": id_match.group(1)},
        )
    # HR Policy RAG intent (must run BEFORE generic "leave" balance lookup!)
    is_policy_question = bool(
        re.search(
            r"\b(policy|policies|carry[- ]?forward|carry[- ]?over|medical certificate|"
            r"notice period|advance notice|how many .*days|accrue|accrual|"
            r"eligible|eligibility|allowed|rule|rules|guideline|guidelines|handbook|wfh|remote work|reimbursement)\b",
            low,
        )
    )
    if is_policy_question:
        return ("search_hr_policy", {"query": text.strip(), "top_k": 3})

    if any(k in low for k in ("assignment", "department", "job", "manager")):
        args: dict[str, Any] = {"employee_id": emp_id}
        if dates:
            args["effective_date"] = dates[0]
        return ("get_employee_assignment", args)
    if any(k in low for k in ("profile", "who am i", "my details")):
        args = {"employee_id": emp_id}
        if dates:
            args["effective_date"] = dates[0]
        return ("get_employee_profile", args)
    if any(k in low for k in ("leave", "balance", "absence", "vacation")):
        return ("get_employee_leave_information", {"employee_id": emp_id})
    if any(k in low for k in ("goal", "objective", "okr")):
        return ("get_employee_goals", {"employee_id": emp_id})
    if any(k in low for k in ("learn", "course", "training")):
        return ("get_employee_learning_records", {"employee_id": emp_id})
    if any(k in low for k in ("doc", "certificate", "letter")):
        return ("get_employee_documents", {"employee_id": emp_id})
    return None


def _print_result(tool_name: str, data: dict[str, Any]) -> None:
    print(f"\n[MCP Tool: {tool_name}]")
    print(json.dumps(data, indent=2))


async def handle_prompt(
    session: ClientSession, text: str, default_emp: str, auto_confirm: bool = False
) -> None:
    parsed = parse_intent(text, default_emp)
    if parsed is None:
        print(
            "\nCould not determine a complete action. Examples:\n"
            "  - Show my employee profile\n"
            "  - What department am I in on 2026-12-28?\n"
            "  - What department am I in on 2027-01-15?\n"
            "  - What is our annual leave carry-forward policy?   (HR Policy RAG)\n"
            "  - Show my leave balance\n"
            "  - Apply annual leave from 2027-05-03 to 2027-05-04\n"
            "  - Show my goals\n"
            "  - Show my learning courses\n"
            "  - Show my documents\n"
            "  - Show profile for employee 100105   (triggers 403 AuthZ demo)"
        )
        return

    tool_name, args = parsed
    res = await session.call_tool(tool_name, arguments=args)
    data = json.loads(res.content[0].text)
    _print_result(tool_name, data)

    # Two-step explicit confirmation flow for write tool
    if tool_name == "create_employee_absence" and data.get("status") == "confirmation_required":
        if auto_confirm:
            confirm = "yes"
        else:
            confirm = input(f"\n{data['message']} [yes/no]: ").strip().lower()
        if confirm in {"y", "yes"}:
            args["confirmed"] = True
            res2 = await session.call_tool(tool_name, arguments=args)
            data2 = json.loads(res2.content[0].text)
            _print_result(f"{tool_name} (confirmed=true)", data2)
        else:
            print("Cancelled — no leave request submitted to HCM.")


async def fetch_demo_token(persona: str) -> str:
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(DEMO_TOKEN_URL, json={"personNumber": persona})
        resp.raise_for_status()
        return resp.json()["access_token"]


async def main() -> None:
    parser = argparse.ArgumentParser(description="No-API-key MCP CLI demo client")
    parser.add_argument("--persona", default="100100", help="Demo persona: 100100 (employee), 100010 (manager), 100001 (admin)")
    parser.add_argument("--prompt", default=None, help="Run a single natural-language prompt and exit")
    parser.add_argument("--token", default=None, help="Supply an explicit Bearer token instead of fetching local demo token")
    args = parser.parse_args()

    token = args.token or await fetch_demo_token(args.persona)
    headers = {"Authorization": f"Bearer {token}"}

    async with streamablehttp_client(MCP_URL, headers=headers) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            print(f"Connected to MCP Server ({MCP_URL}) as persona {args.persona}")
            print(f"Available tools ({len(tools.tools)}): {', '.join(t.name for t in tools.tools)}")

            if args.prompt:
                await handle_prompt(session, args.prompt, args.persona)
                return

            print("Type a natural-language request (or 'exit' to quit):")
            while True:
                try:
                    user_input = input("\nYou> ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if user_input.lower() in {"exit", "quit", "q"}:
                    break
                if not user_input:
                    continue
                await handle_prompt(session, user_input, args.persona)


if __name__ == "__main__":
    asyncio.run(main())
