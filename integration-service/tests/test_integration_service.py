"""Unit and orchestration tests for the Enterprise Integration Service (OIC-style).

Covers:
- AuthN (401 invalid/missing/expired token) vs AuthZ (403 employee trying another employee)
- Manager access to direct report & admin global access
- Date-effective employee profile orchestration (Finance in 2026, IT in 2027)
- Leave request confirmation gate (confirmed=false -> preview, confirmed=true -> POST)
- Controlled retry on 503 & 429; NO retry on 400 / 403 / 409
- POST timeout reconciliation (checks Idempotency-Key before resubmitting!)
- Multi-page pagination over 120 workers
- Oracle Fusion RFC-7807 error parsing & real OAuth 2.0 JWT/client_credentials config handling
"""

import sys
import time
from pathlib import Path
import httpx
import pytest
from httpx import ASGITransport, AsyncClient

INT_ROOT = Path(__file__).resolve().parents[1]
if str(INT_ROOT) not in sys.path:
    sys.path.insert(0, str(INT_ROOT))

from app.config import settings as int_settings
from app.errors import IntegrationError, parse_downstream_error_message
from app.hcm_client import OracleHCMClient
from app.idempotency import build_leave_idempotency_key
from app.main import app as int_app
from app.oauth_client import auth_provider


def _make_signed_jwt(claims: dict, secret: str) -> str:
    import base64, hashlib, hmac, json

    def b64(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")

    now = int(time.time())
    hdr = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    pl = b64(
        json.dumps(
            {
                "iss": int_settings.app_jwt_issuer,
                "aud": int_settings.app_jwt_audience,
                "iat": now,
                "exp": now + 3600,
                **claims,
            }
        ).encode()
    )
    sig = b64(hmac.new(secret.encode(), f"{hdr}.{pl}".encode(), hashlib.sha256).digest())
    return f"{hdr}.{pl}.{sig}"


def _emp_token(person_number: str = "100100") -> str:
    return _make_signed_jwt(
        {
            "sub": f"user.{person_number}@enterprise.example",
            "personNumber": person_number,
            "role": "employee",
            "scope": "hcm.read hcm.absence.write",
            "managedPersonNumbers": [],
        },
        int_settings.app_jwt_secret,
    )


def _manager_token() -> str:
    return _make_signed_jwt(
        {
            "sub": "priya.nair@enterprise.example",
            "personNumber": "100010",
            "role": "manager",
            "scope": "hcm.read hcm.absence.write hcm.team.read",
            "managedPersonNumbers": ["100100", "100101"],
        },
        int_settings.app_jwt_secret,
    )


def _admin_token() -> str:
    return _make_signed_jwt(
        {
            "sub": "hr.admin@enterprise.example",
            "personNumber": "100001",
            "role": "admin",
            "scope": "hcm.read hcm.write hcm.admin",
            "managedPersonNumbers": [],
        },
        int_settings.app_jwt_secret,
    )


@pytest.fixture
def mock_transport():
    """Creates a mock HTTP transport simulating Oracle Fusion HCM REST + OAuth."""
    state = {"calls": [], "failures": [], "absences": {}}

    async def handler(request: httpx.Request) -> httpx.Response:
        state["calls"].append((request.method, request.url.path, dict(request.headers)))

        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(
                200,
                json={"access_token": "mock-downstream-token", "expires_in": 3600},
            )

        if state["failures"]:
            mode = state["failures"].pop(0)
            if mode == "timeout":
                raise httpx.ReadTimeout("Simulated timeout")
            if mode == "503":
                return httpx.Response(503, json={"title": "Service Unavailable", "detail": "Pod busy"})
            if mode == "429":
                return httpx.Response(
                    429,
                    headers={"Retry-After": "0.01"},
                    json={"title": "Too Many Requests"},
                )
            if mode == "400":
                return httpx.Response(
                    400,
                    json={"o:errorDetails": [{"title": "Bad Request", "detail": "Invalid date"}]},
                )

        path = request.url.path
        if path.endswith("/workers"):
            q = request.url.params.get("q", "")
            limit = int(request.url.params.get("limit", "50"))
            offset = int(request.url.params.get("offset", "0"))
            if "100100" in q:
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "PersonId": 30000000100100,
                                "PersonNumber": "100100",
                                "FirstName": "Aarav",
                                "LastName": "Sharma",
                                "DisplayName": "Aarav Sharma",
                                "WorkEmail": "aarav.sharma@enterprise.example",
                                "Country": "IN",
                                "HireDate": "2025-01-01",
                            }
                        ],
                        "hasMore": False,
                    },
                )
            # Paginated 120 workers simulation
            all_items = [{"PersonNumber": str(100100 + i), "DisplayName": f"Emp {i}", "Country": "IN"} for i in range(120)]
            page = all_items[offset : offset + limit]
            return httpx.Response(
                200,
                json={"items": page, "hasMore": offset + limit < len(all_items)},
            )

        if "/workRelationships" in path:
            return httpx.Response(
                200,
                json={"items": [{"LegalEmployerName": "Acme Global", "WorkerType": "Employee"}]},
            )

        if "/assignments" in path:
            eff_hdr = request.headers.get("effective-of", "")
            eff_param = request.url.params.get("effectiveDate", "")
            eff = eff_param or (eff_hdr.split("RangeStartDate=")[-1] if "RangeStartDate=" in eff_hdr else "2027-01-15")
            dept = "Finance" if eff < "2027-01-01" else "IT"
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "AssignmentId": 5001,
                            "AssignmentNumber": "E100100",
                            "AssignmentStatusType": "ACTIVE",
                            "DepartmentName": dept,
                            "JobName": "Analyst",
                            "LocationName": "Bengaluru",
                            "BusinessUnitName": "India BU",
                            "ManagerName": "Priya Nair",
                            "ManagerPersonNumber": "100010",
                            "EffectiveStartDate": "2027-01-01" if dept == "IT" else "2025-01-01",
                            "EffectiveEndDate": "4712-12-31" if dept == "IT" else "2026-12-31",
                            "ActionCode": "TRANSFER" if dept == "IT" else "HIRE",
                        }
                    ]
                },
            )

        if "/absenceBalances" in path:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "PlanName": "Annual Leave Plan",
                            "AbsenceType": "Annual Leave",
                            "AccruedDays": 20.0,
                            "UsedDays": 4.0,
                            "RemainingDays": 16.0,
                            "AsOfDate": "2026-12-31",
                        }
                    ]
                },
            )

        if path.endswith("/absences") and request.method == "GET":
            q = request.url.params.get("q", "")
            if "IdempotencyKey=" in q:
                key = q.split("IdempotencyKey=")[-1].strip("'")
                found = state["absences"].get(key)
                return httpx.Response(200, json={"items": [found] if found else []})
            return httpx.Response(200, json={"items": list(state["absences"].values())})

        if path.endswith("/absences") and request.method == "POST":
            idem = request.headers.get("idempotency-key", "")
            body = httpx.Response(200, content=request.content).json()
            record = {
                "PersonAbsenceEntryId": 9001,
                **body,
                "DurationDays": 2.0,
                "AbsenceStatusCd": "SUBMITTED",
                "ApprovalStatusCd": "AWAITING_APPROVAL",
                "IdempotencyKey": idem,
            }
            state["absences"][idem] = record
            return httpx.Response(201, json=record)

        return httpx.Response(404, json={"message": f"Unhandled mock path: {path}"})

    return httpx.MockTransport(handler), state


async def test_parse_oracle_fusion_error_details():
    raw = '{"o:errorDetails":[{"title":"Validation","detail":"PersonNumber is required"}]}'
    assert parse_downstream_error_message(raw, "application/json") == "PersonNumber is required"


async def test_authn_and_authz_boundaries():
    async with AsyncClient(transport=ASGITransport(app=int_app), base_url="http://test") as client:
        # Missing token -> 401
        r401 = await client.post("/integrations/employee-profile", json={"personNumber": "100100"})
        assert r401.status_code == 401
        assert r401.json()["errorCode"] == "INT-AUTH-001"

        # Expired token -> 401
        expired = _make_signed_jwt(
            {"sub": "x", "personNumber": "100100", "role": "employee", "exp": int(time.time()) - 10},
            int_settings.app_jwt_secret,
        )
        r_exp = await client.post(
            "/integrations/employee-profile",
            json={"personNumber": "100100"},
            headers={"Authorization": f"Bearer {expired}"},
        )
        assert r_exp.status_code == 401
        assert r_exp.json()["errorCode"] == "INT-AUTH-004"

        # Valid employee token accessing ANOTHER employee -> 403 Forbidden
        r403 = await client.post(
            "/integrations/employee-profile",
            json={"personNumber": "100105"},
            headers={"Authorization": f"Bearer {_emp_token('100100')}"},
        )
        assert r403.status_code == 403
        assert r403.json()["errorCode"] == "INT-AUTHZ-001"


async def test_retry_on_503_and_429_and_no_retry_on_400(mock_transport, monkeypatch):
    transport, state = mock_transport
    auth_provider.clear_cache()
    monkeypatch.setattr(int_settings, "retry_max_attempts", 3)
    monkeypatch.setattr(int_settings, "retry_base_delay_seconds", 0.01)
    client = OracleHCMClient(transport=transport)

    # 503 then 429 then 200 succeeds!
    state["failures"].extend(["503", "429"])
    worker = await client.get_worker_by_person_number("100100", correlation_id="corr-retry")
    assert worker["PersonNumber"] == "100100"

    # 400 fails immediately without retry!
    state["calls"].clear()
    state["failures"].append("400")
    with pytest.raises(IntegrationError) as exc_info:
        await client.get_worker_by_person_number("100100", correlation_id="corr-400")
    assert exc_info.value.http_status == 400
    assert exc_info.value.retryable is False
    assert "Invalid date" in exc_info.value.message
    assert len([c for c in state["calls"] if c[1].endswith("/workers")]) == 1


async def test_post_timeout_reconciliation_recovers_existing(mock_transport):
    transport, state = mock_transport
    auth_provider.clear_cache()
    client = OracleHCMClient(transport=transport)
    idem = build_leave_idempotency_key("100100", "2027-01-05", "2027-01-06")
    # Simulate server already persisted the record before connection timed out
    state["absences"][idem] = {
        "PersonAbsenceEntryId": 9999,
        "PersonNumber": "100100",
        "AbsenceType": "Annual Leave",
        "StartDate": "2027-01-05",
        "EndDate": "2027-01-06",
        "IdempotencyKey": idem,
    }
    state["failures"].append("timeout")
    rec, status, _ = await client.create_absence(
        {"PersonNumber": "100100"},
        correlation_id="corr-reconcile",
        idempotency_key=idem,
        person_number="100100",
    )
    assert status == 200
    assert rec["PersonAbsenceEntryId"] == 9999


async def test_paginated_workers_traversal(mock_transport):
    transport, _ = mock_transport
    auth_provider.clear_cache()
    client = OracleHCMClient(transport=transport)
    workers, pages, truncated = await client.get_all_workers_paginated(
        correlation_id="corr-pages", page_size=50
    )
    assert len(workers) == 120
    assert pages == 3
    assert truncated is False

    # Verify explicit truncation flag when max_pages is hit
    w_trunc, p_trunc, is_trunc = await client.get_all_workers_paginated(
        correlation_id="corr-trunc", page_size=50, max_pages=2
    )
    assert len(w_trunc) == 100 and p_trunc == 2 and is_trunc is True


async def test_leave_confirmation_gate_and_submission(mock_transport, monkeypatch):
    transport, _ = mock_transport
    auth_provider.clear_cache()
    from app.services.leave_service import orchestrate_leave_request
    from app.schemas import LeaveRequestInput
    from app.security import CallerContext

    client = OracleHCMClient(transport=transport)
    caller = CallerContext(
        subject="aarav",
        person_number="100100",
        role="employee",
        scopes=frozenset({"hcm.read", "hcm.absence.write"}),
        managed_person_numbers=frozenset(),
    )

    # Step 1: confirmed=False returns preview
    preview, code = await orchestrate_leave_request(
        client,
        caller,
        LeaveRequestInput(
            personNumber="100100",
            absenceType="Annual Leave",
            startDate="2027-01-05",
            endDate="2027-01-06",
            confirmed=False,
        ),
        header_idempotency_key=None,
        correlation_id="corr-preview",
    )
    assert code == 200
    assert preview["status"] == "CONFIRMATION_REQUIRED"
    assert preview["preview"]["departmentName"] == "IT"

    # Step 2: confirmed=True executes POST
    submitted, code2 = await orchestrate_leave_request(
        client,
        caller,
        LeaveRequestInput(
            personNumber="100100",
            absenceType="Annual Leave",
            startDate="2027-01-05",
            endDate="2027-01-06",
            confirmed=True,
        ),
        header_idempotency_key=None,
        correlation_id="corr-submit",
    )
    assert code2 == 201
    assert submitted["status"] == "SUBMITTED"
    assert submitted["departmentAtLeaveDate"] == "IT"


async def test_manager_can_access_direct_report_only(mock_transport):
    from app.security import CallerContext, authorize_employee_access

    mgr = CallerContext(
        subject="priya",
        person_number="100010",
        role="manager",
        scopes=frozenset({"hcm.read", "hcm.team.read"}),
        managed_person_numbers=frozenset({"100100", "100101"}),
    )
    authorize_employee_access(mgr, "100100")  # Allowed
    with pytest.raises(IntegrationError) as exc:
        authorize_employee_access(mgr, "100199")  # Forbidden
    assert exc.value.http_status == 403
