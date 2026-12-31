"""Additional integration-service tests for real Fusion shapes, circuit breaker, timeout miss, and withdrawal."""

import sys
from pathlib import Path
import httpx
import pytest

INT_ROOT = Path(__file__).resolve().parents[1]
if str(INT_ROOT) not in sys.path:
    sys.path.insert(0, str(INT_ROOT))

from app.config import settings as int_settings
from app.errors import IntegrationError
from app.hcm_client import OracleHCMClient, _parse_retry_after
from app.mappers import map_absence, map_balance, map_employee_profile, map_goal, map_learning
from app.oauth_client import auth_provider
from app.schemas import LeaveRequestInput
from app.security import CallerContext
from app.services.leave_service import orchestrate_leave_request, orchestrate_withdraw_absence


async def test_real_fusion_nested_worker_and_lower_camel_mappers(monkeypatch):
    monkeypatch.setattr(int_settings, "hcm_mode", "oracle")
    monkeypatch.setattr(int_settings, "oracle_auth_mode", "basic")
    monkeypatch.setattr(int_settings, "oracle_basic_username", "u")
    monkeypatch.setattr(int_settings, "oracle_basic_password", "p")

    async def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/workers"):
            assert "workRelationships.assignments" in req.url.params.get("expand", "")
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "PersonId": 999,
                            "PersonNumber": "5514",
                            "names": {"items": [
                                {"NameType": "LOCAL", "DisplayName": "Local Name", "EffectiveStartDate": "2020-01-01", "EffectiveEndDate": "4712-12-31"},
                                {"NameType": "GLOBAL", "DisplayName": "Global Name", "FirstName": "Global", "LastName": "Name", "EffectiveStartDate": "2020-01-01", "EffectiveEndDate": "4712-12-31"},
                            ]},
                            "emails": {"items": [{"EmailAddress": "g@example.com", "PrimaryFlag": True}]},
                            "workRelationships": {"items": [
                                {
                                    "LegalEmployerName": "Acme Corp",
                                    "WorkerType": "E",
                                    "PrimaryFlag": True,
                                    "StartDate": "2022-01-01",
                                    "assignments": {"items": [
                                        {"AssignmentId": 1, "AssignmentNumber": "E5514-OLD", "DepartmentName": "Ops", "AssignmentStatusType": "ACTIVE", "PrimaryAssignmentFlag": True, "EffectiveLatestChange": "Y", "EffectiveStartDate": "2022-01-01", "EffectiveEndDate": "2026-12-31"},
                                        {"AssignmentId": 1, "AssignmentNumber": "E5514", "DepartmentName": "Engineering", "AssignmentStatusType": "ACTIVE", "PrimaryAssignmentFlag": True, "EffectiveLatestChange": "Y", "EffectiveStartDate": "2027-01-01", "EffectiveEndDate": "4712-12-31"},
                                    ]},
                                }
                            ]},
                        }
                    ]
                },
            )
        if req.url.path.endswith("/planBalances"):
            return httpx.Response(200, json={"items": [{"assignmentName": "Annual Leave", "balanceAsOfBalanceCalculationDate": 12.5, "planUnitOfMeasure": "DAYS"}]})
        if req.url.path.endswith("/absences") and req.method == "POST":
            body = httpx.Response(200, content=req.content).json()
            assert "personId" in body and "startDate" in body  # lowerCamelCase verified!
            return httpx.Response(201, json={"personAbsenceEntryId": 77, **body, "absenceStatusCd": "SUBMITTED"})
        return httpx.Response(200, json={"items": []})

    client = OracleHCMClient(transport=httpx.MockTransport(handler))
    w = await client.get_worker_by_person_number("5514", correlation_id="c1", effective_date="2027-02-01")
    assert w["DisplayName"] == "Global Name"
    wrs = await client.get_work_relationships(999, correlation_id="c1", worker=w)
    asgs = await client.get_assignments(999, correlation_id="c1", effective_date="2027-02-01", worker=w)
    assert asgs[0]["DepartmentName"] == "Engineering"

    prof = map_employee_profile(w, wrs, asgs, effective_date="2027-02-01", correlation_id="c1", hcm_mode="oracle")
    assert prof["departmentName"] == "Engineering" and prof["displayName"] == "Global Name"

    assert map_absence({"personAbsenceEntryId": 1, "startDate": "2027-01-01", "duration": 2})["absenceEntryId"] == 1
    assert map_balance({"assignmentName": "Annual", "balanceAsOfBalanceCalculationDate": 10})["remainingDays"] == 10
    assert map_goal({"GoalId": 5, "GoalName": "G", "StatusMeaning": "In Progress"})["goalStatus"] == "In Progress"
    assert map_learning({"assignmentRecordId": 8, "assignmentRecordNumber": "C1", "assignmentStatusMeaning": "Completed"})["completionStatus"] == "Completed"

    # Submit oracle-mode leave (verifies lowerCamelCase POST payload & planBalances match)
    admin = CallerContext("adm", "100001", "admin", frozenset({"hcm.read", "hcm.absence.write"}), frozenset())
    res, code = await orchestrate_leave_request(
        client, admin, LeaveRequestInput(personNumber="5514", absenceType="Annual Leave", startDate="2027-03-01", endDate="2027-03-02", confirmed=True),
        header_idempotency_key=None, correlation_id="c-post",
    )
    assert code == 201 and res["status"] == "SUBMITTED"
    await client.close()


async def test_post_timeout_reconcile_not_found_raises_504(monkeypatch):
    monkeypatch.setattr(int_settings, "hcm_mode", "mock")
    auth_provider.clear_cache()

    async def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if req.method == "POST":
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(200, json={"items": []})  # Not found during reconciliation

    client = OracleHCMClient(transport=httpx.MockTransport(handler))
    with pytest.raises(IntegrationError) as exc:
        await client.create_absence(
            {"PersonNumber": "100100"}, correlation_id="c-504", idempotency_key="K-MISS", person_number="100100"
        )
    assert exc.value.http_status == 504
    assert exc.value.error_code == "HCM-TIMEOUT-RECONCILE"
    assert exc.value.retryable is False
    await client.close()


async def test_circuit_breaker_opens_and_blocks(monkeypatch):
    monkeypatch.setattr(int_settings, "hcm_mode", "mock")
    monkeypatch.setattr(int_settings, "circuit_breaker_threshold", 2)
    monkeypatch.setattr(int_settings, "retry_max_attempts", 1)
    auth_provider.clear_cache()

    async def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        return httpx.Response(503, json={"message": "Down"})

    client = OracleHCMClient(transport=httpx.MockTransport(handler))
    for _ in range(2):
        with pytest.raises(IntegrationError):
            await client.get_worker_by_person_number("100100", correlation_id="cb")
    assert client.circuit_breaker.state == "open"
    with pytest.raises(IntegrationError) as exc:
        await client.get_worker_by_person_number("100100", correlation_id="cb")
    assert exc.value.error_code == "HCM-CIRCUIT-OPEN"
    await client.close()


async def test_withdraw_absence_and_retry_after_parser(monkeypatch):
    assert _parse_retry_after("1.5", 4.0) == 1.5
    assert _parse_retry_after("99", 4.0) == 4.0
    assert _parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT", 4.0) == 0.0

    monkeypatch.setattr(int_settings, "hcm_mode", "mock")
    auth_provider.clear_cache()

    async def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if req.method == "PATCH":
            return httpx.Response(200, json={"PersonAbsenceEntryId": 55, "AbsenceStatusCd": "WITHDRAWN"})
        return httpx.Response(404)

    client = OracleHCMClient(transport=httpx.MockTransport(handler))
    admin = CallerContext("adm", "100001", "admin", frozenset({"hcm.read", "hcm.absence.write"}), frozenset())
    res = await orchestrate_withdraw_absence(client, admin, 55, "100100", correlation_id="c-wd")
    assert res["status"] == "WITHDRAWN"
    await client.close()
