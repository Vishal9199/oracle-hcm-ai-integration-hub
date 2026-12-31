"""Tests for the offline Mock Oracle Fusion HCM REST API."""

import sys
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient

MOCK_ROOT = Path(__file__).resolve().parents[1]
if str(MOCK_ROOT) not in sys.path:
    sys.path.insert(0, str(MOCK_ROOT))

from app.config import settings
from app.fault_injection import fault_injector
from app.main import app
from app.seed import seed_database


@pytest.fixture(autouse=True)
def reset_mock_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_hcm_mock.db"
    monkeypatch.setattr(settings, "mock_hcm_db_path", str(db_path))
    seed_database(force=True)
    fault_injector.set_mode("normal")
    yield
    fault_injector.set_mode("normal")


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _get_token(client: AsyncClient, person_number: str = "100100") -> str:
    resp = await client.post("/mock/demo-token", json={"personNumber": person_number})
    assert resp.status_code == 200
    return resp.json()["access_token"]


async def test_health_and_worker_count(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["workerCount"] == 120


async def test_oauth_client_credentials_flow(client: AsyncClient):
    resp = await client.post(
        "/oauth/token",
        data={
            "grant_type": "client_credentials",
            "client_id": settings.mock_oauth_client_id,
            "client_secret": settings.mock_oauth_client_secret,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["token_type"] == "Bearer"
    assert "access_token" in resp.json()

    bad = await client.post(
        "/oauth/token",
        data={
            "grant_type": "client_credentials",
            "client_id": settings.mock_oauth_client_id,
            "client_secret": "wrong",
        },
    )
    assert bad.status_code == 401


async def test_unauthenticated_worker_request_returns_401(client: AsyncClient):
    resp = await client.get(f"{settings.api_prefix}/workers")
    assert resp.status_code == 401
    assert resp.json()["errorCode"] == "HCM-AUTH-000"


async def test_workers_pagination_over_120_records(client: AsyncClient):
    token = await _get_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    p1 = await client.get(f"{settings.api_prefix}/workers?limit=50&offset=0", headers=headers)
    p2 = await client.get(f"{settings.api_prefix}/workers?limit=50&offset=50", headers=headers)
    p3 = await client.get(f"{settings.api_prefix}/workers?limit=50&offset=100", headers=headers)

    assert p1.status_code == 200 and p1.json()["count"] == 50 and p1.json()["hasMore"] is True
    assert p2.status_code == 200 and p2.json()["count"] == 50 and p2.json()["hasMore"] is True
    assert p3.status_code == 200 and p3.json()["count"] == 20 and p3.json()["hasMore"] is False


async def test_date_effective_assignment_100100(client: AsyncClient):
    token = await _get_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    # 2026-12-28 -> Finance
    w2026 = await client.get(
        f"{settings.api_prefix}/workers?q=PersonNumber='100100'&expand=assignments&effectiveDate=2026-12-28",
        headers=headers,
    )
    assert w2026.status_code == 200
    assert w2026.json()["items"][0]["assignments"][0]["DepartmentName"] == "Finance"

    # 2027-01-15 -> IT
    w2027 = await client.get(
        f"{settings.api_prefix}/workers?q=PersonNumber='100100'&expand=assignments&effectiveDate=2027-01-15",
        headers=headers,
    )
    assert w2027.status_code == 200
    assert w2027.json()["items"][0]["assignments"][0]["DepartmentName"] == "IT"

    # Also verify Oracle Effective-Of header support
    w_hdr = await client.get(
        f"{settings.api_prefix}/workers/30000000100100/child/assignments",
        headers={
            **headers,
            "Effective-Of": "RangeMode=UPDATE;RangeStartDate=2027-02-01",
        },
    )
    assert w_hdr.status_code == 200
    assert w_hdr.json()["items"][0]["DepartmentName"] == "IT"


async def test_absence_create_idempotency_and_overlap(client: AsyncClient):
    token = await _get_token(client)
    headers = {
        "Authorization": f"Bearer {token}",
        "Idempotency-Key": "LEAVE-100100-20270105-20270106",
    }
    payload = {
        "PersonNumber": "100100",
        "AbsenceType": "Annual Leave",
        "StartDate": "2027-01-05",
        "EndDate": "2027-01-06",
        "Comments": "SIT test leave",
    }
    r1 = await client.post(f"{settings.api_prefix}/absences", json=payload, headers=headers)
    assert r1.status_code == 201
    assert r1.headers["X-Idempotent-Replay"] == "false"

    # Duplicate request with same Idempotency-Key returns original transaction
    r2 = await client.post(f"{settings.api_prefix}/absences", json=payload, headers=headers)
    assert r2.status_code == 200
    assert r2.headers["X-Idempotent-Replay"] == "true"
    assert r2.json()["PersonAbsenceEntryId"] == r1.json()["PersonAbsenceEntryId"]

    # Overlapping request with DIFFERENT Idempotency-Key returns 409 conflict
    r3 = await client.post(
        f"{settings.api_prefix}/absences",
        json=payload,
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "LEAVE-OTHER-KEY"},
    )
    assert r3.status_code == 409
    assert r3.json()["errorCode"] == "HCM-CONFLICT-001"


async def test_fault_injection_503_once(client: AsyncClient):
    token = await _get_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    await client.post("/mock/failure-mode", json={"mode": "503", "count": 1})

    r1 = await client.get(f"{settings.api_prefix}/workers", headers=headers)
    assert r1.status_code == 503
    assert r1.json()["retryable"] is True

    r2 = await client.get(f"{settings.api_prefix}/workers", headers=headers)
    assert r2.status_code == 200
