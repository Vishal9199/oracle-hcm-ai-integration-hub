"""Phase 2 & 3 tests for Universal Connector SDK, OracleHCMConnector, and OICOrchestrationConnector."""

import httpx
from agentfabric.connectors import ConnectorRegistry, EnterpriseConnector
from agentfabric.connectors.oracle_hcm import OracleHCMConnector
from agentfabric.connectors.orchestration.oic import OICOrchestrationConnector
from agentfabric.domain import Connection, ConnectionStatus, Environment


class _FakeHCMClient:
    class _CB:
        state = "closed"

    circuit_breaker = _CB()

    async def get_worker_by_person_number(self, pnum: str, *, correlation_id: str, effective_date: str | None = None):
        return {"PersonId": 100, "PersonNumber": pnum, "DisplayName": "Rahul Verma", "WorkEmail": "rahul@acme.example"}

    async def get_assignments(self, pid: int, *, correlation_id: str, effective_date: str | None = None, person_number=None, worker=None):
        return [{"DepartmentName": "Engineering", "JobName": "Staff Engineer", "AssignmentStatusType": "ACTIVE", "EffectiveStartDate": "2027-01-01", "EffectiveEndDate": "4712-12-31"}]

    async def create_absence(self, payload, *, correlation_id, idempotency_key, person_number, person_id=None, start_date=None, end_date=None):
        return ({"PersonAbsenceEntryId": 701, **payload, "AbsenceStatusCd": "SUBMITTED"}, 201, 0)

    async def reconcile_absence(self, **kwargs):
        return {"PersonAbsenceEntryId": 701, "PersonNumber": "100100", "AbsenceStatusCd": "SUBMITTED"}


async def test_connector_registry_and_oracle_adapter():
    reg = ConnectorRegistry()
    oracle = OracleHCMConnector(client=_FakeHCMClient(), is_mock=True)
    oic = OICOrchestrationConnector()
    assert isinstance(oracle, EnterpriseConnector)
    assert isinstance(oic, EnterpriseConnector)

    reg.register(oracle)
    reg.register(oic)
    assert len(reg.list_connectors()) == 2
    assert len(reg.all_capabilities()) == 16

    conn = Connection(
        connection_id="c-oracle-1",
        tenant_id="acme",
        connector_id="oracle_hcm",
        environment=Environment.DEV,
        base_url="http://127.0.0.1:8001",
    )
    h = await oracle.health_check(conn)
    assert h.status == ConnectionStatus.CONNECTED

    emp = await oracle.get(conn, "Employee", "100100", effective_date="2027-01-15", correlation_id="c1")
    assert emp.success is True
    assert emp.data["employee_id"] == "100100"
    assert emp.data["full_name"] == "Rahul Verma"
    assert emp.data["department"] == "Engineering"

    leave = await oracle.execute(
        conn, "create_leave", {"employee_id": "100100", "leave_type": "Annual Leave", "start_date": "2027-02-01", "end_date": "2027-02-02"}
    )
    assert leave.success is True and leave.external_transaction_id == "701"

    verified = await oracle.verify(conn, "create_leave", {"idempotency_key": "K1"})
    assert verified.success is True and verified.external_transaction_id == "701"


async def test_oic_connector_routing_and_execution():
    async def handler(req: httpx.Request) -> httpx.Response:
        assert "/ic/api/integration/v1/flows/rest/EMP_PROFILE_ORCH/1.0/employee-profile" in req.url.path
        return httpx.Response(200, json={"employeeNumber": "100100", "departmentName": "IT"})

    oic = OICOrchestrationConnector(transport=httpx.MockTransport(handler))
    conn = Connection(
        connection_id="c-oic-1",
        tenant_id="acme",
        connector_id="oic_gen3",
        base_url="https://demo-oic.integration.oraclecloud.com",
    )
    res = await oic.execute(conn, "get_employee", {"personNumber": "100100"}, correlation_id="oic-c1")
    assert res.success is True and res.data["departmentName"] == "IT"
