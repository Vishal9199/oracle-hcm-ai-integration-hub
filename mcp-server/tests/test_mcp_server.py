"""Tests for the official MCP server (FastMCP), tool discovery, semantic mapping, and dual mode."""

import sys
from pathlib import Path
import httpx
import pytest

MCP_ROOT = Path(__file__).resolve().parents[1]
if str(MCP_ROOT) not in sys.path:
    sys.path.insert(0, str(MCP_ROOT))

from app.client import OrchestrationClient
from app.config import settings as mcp_settings
from app.semantic_mapper import to_semantic_assignment, to_semantic_profile
from app.server import mcp
from tools.employee_tools import run_get_employee_profile
from tools.leave_tools import run_create_employee_absence


async def test_mcp_exposes_all_7_fine_grained_tools():
    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    expected = {
        "get_employee_profile",
        "get_employee_assignment",
        "get_employee_leave_information",
        "create_employee_absence",
        "get_employee_goals",
        "get_employee_learning_records",
        "get_employee_documents",
    }
    assert expected.issubset(names)
    for t in tools:
        assert t.description
        assert t.inputSchema


async def test_semantic_mapping_profile_and_assignment():
    canonical = {
        "employeeNumber": "100100",
        "displayName": "Aarav Sharma",
        "departmentName": "IT",
        "jobName": "Senior HCM Integration Analyst",
        "assignmentStatus": "ACTIVE",
        "locationName": "Bengaluru",
        "managerName": "Priya Nair",
        "effectiveStartDate": "2027-01-01",
        "effectiveEndDate": "4712-12-31",
        "correlationId": "corr-123",
    }
    sem_profile = to_semantic_profile(canonical)
    assert sem_profile["employee_id"] == "100100"
    assert sem_profile["full_name"] == "Aarav Sharma"
    assert sem_profile["department"] == "IT"
    assert sem_profile["job_title"] == "Senior HCM Integration Analyst"
    assert sem_profile["employment_status"] == "ACTIVE"

    sem_asg = to_semantic_assignment(canonical)
    assert sem_asg["employee_id"] == "100100"
    assert sem_asg["department"] == "IT"


async def test_oic_mode_endpoint_resolution(monkeypatch):
    monkeypatch.setattr(mcp_settings, "orchestration_mode", "oic")
    monkeypatch.setattr(mcp_settings, "oic_base_url", "https://demo-oic.integration.ocp.oraclecloud.com")
    url = mcp_settings.resolve_endpoint("employee_profile")
    assert url.startswith("https://demo-oic.integration.ocp.oraclecloud.com/ic/api/integration/v1/flows/rest/")

    monkeypatch.setattr(mcp_settings, "orchestration_mode", "local")
    url_local = mcp_settings.resolve_endpoint("employee_profile")
    assert url_local.endswith("/integrations/employee-profile")


async def test_mcp_tools_route_to_integration_service():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/employee-profile"):
            return httpx.Response(
                200,
                json={
                    "employeeNumber": "100100",
                    "displayName": "Aarav Sharma",
                    "departmentName": "Finance",
                    "jobName": "Financial Systems Analyst",
                    "assignmentStatus": "ACTIVE",
                    "correlationId": request.headers.get("x-correlation-id"),
                },
            )
        if request.url.path.endswith("/leave-request"):
            return httpx.Response(
                200,
                json={
                    "status": "CONFIRMATION_REQUIRED",
                    "message": "Please confirm submission.",
                    "preview": {
                        "employeeNumber": "100100",
                        "departmentName": "IT",
                        "absenceType": "Annual Leave",
                        "startDate": "2027-01-05",
                        "endDate": "2027-01-06",
                        "durationDays": 2.0,
                    },
                    "correlationId": "corr-leave",
                },
            )
        return httpx.Response(404, json={"message": "not found"})

    client = OrchestrationClient(transport=httpx.MockTransport(handler))
    profile = await run_get_employee_profile(client, "100100", effective_date="2026-12-28")
    assert profile["employee_id"] == "100100"
    assert profile["department"] == "Finance"

    preview = await run_create_employee_absence(
        client, "100100", "Annual Leave", "2027-01-05", "2027-01-06", confirmed=False
    )
    assert preview["status"] == "confirmation_required"
    assert preview["preview"]["duration_days"] == 2.0


async def test_mcp_error_wrapping_and_withdraw_tool():
    from app.server import withdraw_employee_absence
    from pydantic import ValidationError
    from schemas.tool_models import EmployeeQueryInput
    from tools.leave_tools import run_withdraw_employee_absence

    # Invalid ISO date rejected by Pydantic before HTTP call
    with pytest.raises(ValidationError):
        EmployeeQueryInput(employee_id="100100", effective_date="15-01-2027")

    # Downstream timeout converted into normalized error envelope
    async def timeout_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Simulated downstream timeout")

    t_client = OrchestrationClient(transport=httpx.MockTransport(timeout_handler))
    err = await run_get_employee_profile(t_client, "100100")
    assert err["error"] is True and err["errorCode"] == "MCP-DOWNSTREAM-TIMEOUT" and err["httpStatus"] == 504

    # Downstream 403 propagates cleanly
    async def authz_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"errorCode": "INT-AUTHZ-001", "message": "Forbidden", "httpStatus": 403})

    a_client = OrchestrationClient(transport=httpx.MockTransport(authz_handler))
    e403 = await run_get_employee_profile(a_client, "100105")
    assert e403["error"] is True and e403["httpStatus"] == 403

    # Withdraw tool routes via PATCH
    async def wd_handler(req: httpx.Request) -> httpx.Response:
        assert req.method == "PATCH" and req.url.path.endswith("/absences/55/withdraw")
        return httpx.Response(200, json={"status": "WITHDRAWN"})

    w_client = OrchestrationClient(transport=httpx.MockTransport(wd_handler))
    wd = await run_withdraw_employee_absence(w_client, "100100", "55", comments="cancel")
    assert wd["status"] == "WITHDRAWN"
    assert withdraw_employee_absence is not None
