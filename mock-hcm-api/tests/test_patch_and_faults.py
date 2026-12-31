"""Additional tests covering PATCH endpoints and all fault injection modes."""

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
def reset_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "mock_hcm_db_path", str(tmp_path / "patch_test.db"))
    seed_database(force=True)
    fault_injector.set_mode("normal")
    yield
    fault_injector.set_mode("normal")


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _token(client: AsyncClient) -> str:
    return (await client.post("/mock/demo-token", json={"personNumber": "100100"})).json()["access_token"]


async def test_patch_worker_assignment_and_absence(client: AsyncClient):
    headers = {"Authorization": f"Bearer {await _token(client)}"}

    # PATCH worker
    pw = await client.patch(
        f"{settings.api_prefix}/workers/30000000100100",
        json={"DisplayName": "Aarav S."},
        headers=headers,
    )
    assert pw.status_code == 200 and pw.json()["DisplayName"] == "Aarav S."

    # PATCH assignment (2027 slice)
    asgs = (await client.get(f"{settings.api_prefix}/workers/30000000100100/child/assignments?effectiveDate=2027-01-15", headers=headers)).json()["items"]
    asg_id = asgs[0]["AssignmentId"]
    pa = await client.patch(
        f"{settings.api_prefix}/workers/30000000100100/child/assignments/{asg_id}?effectiveDate=2027-01-15",
        json={"LocationName": "Hyderabad"},
        headers=headers,
    )
    assert pa.status_code == 200 and pa.json()["LocationName"] == "Hyderabad"

    # POST + PATCH withdraw absence
    created = await client.post(
        f"{settings.api_prefix}/absences",
        json={"PersonNumber": "100100", "AbsenceType": "Annual Leave", "StartDate": "2027-05-10", "EndDate": "2027-05-10"},
        headers=headers,
    )
    assert created.status_code == 201
    abs_id = created.json()["PersonAbsenceEntryId"]
    wd = await client.patch(
        f"{settings.api_prefix}/absences/{abs_id}",
        json={"AbsenceStatusCd": "WITHDRAWN", "Comments": "Cancelled plan"},
        headers=headers,
    )
    assert wd.status_code == 200 and wd.json()["AbsenceStatusCd"] == "WITHDRAWN"


@pytest.mark.parametrize("mode,expected_status", [("500", 500), ("429", 429), ("invalid-data", 400)])
async def test_additional_fault_injection_modes(client: AsyncClient, mode: str, expected_status: int):
    headers = {"Authorization": f"Bearer {await _token(client)}"}
    await client.post("/mock/failure-mode", json={"mode": mode, "count": 1})
    r = await client.get(f"{settings.api_prefix}/workers", headers=headers)
    assert r.status_code == expected_status
