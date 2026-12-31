"""Phases 13–16 E2E tests: ServiceNow connector, SQLite/Cache storage, Control Plane API & Rahul Onboarding Demo."""

import os
from pathlib import Path
from httpx import ASGITransport, AsyncClient

os.environ["AGENTFABRIC_USE_STUB"] = "1"
from agentfabric.api.main import app
from agentfabric.connectors.servicenow import ServiceNowConnector
from agentfabric.domain import AuditEvent, Connection, Transaction, TransactionStatus, compute_input_hash
from agentfabric.storage import InMemoryCache, SQLiteControlPlaneStore


async def test_servicenow_second_connector_lifecycle():
    snow = ServiceNowConnector(is_mock=True)
    conn = Connection(connection_id="c-snow", tenant_id="acme", connector_id="servicenow", base_url="mock://servicenow")

    created = await snow.execute(conn, "create_incident", {"title": "New laptop", "requester_id": "100100"})
    assert created.success is True and created.external_transaction_id.startswith("INC")
    num = created.external_transaction_id

    verified = await snow.verify(conn, "create_incident", {"external_transaction_id": num})
    assert verified.success is True

    closed = await snow.execute(conn, "close_incident", {"number": num})
    assert closed.success is True and closed.data["status"] == "Closed"


def test_sqlite_store_and_cache_backend(tmp_path: Path):
    cache = InMemoryCache()
    cache.set("k1", {"ok": True}, ttl_seconds=60)
    assert cache.get("k1") == {"ok": True}

    store = SQLiteControlPlaneStore(tmp_path / "af_test.db")
    tx = Transaction(
        transaction_id="tx-db-1",
        tenant_id="acme",
        user_id="u1",
        agent_id="a1",
        action="create_incident",
        connector="servicenow",
        input_hash=compute_input_hash({"a": 1}),
        policy_result="REQUIRE_APPROVAL",
        execution_status=TransactionStatus.VERIFIED,
        correlation_id="c1",
    )
    store.save_transaction(tx)
    loaded = store.load_transactions("acme")
    assert len(loaded) == 1 and loaded[0].transaction_id == "tx-db-1"

    evt = AuditEvent(event_id="e1", tenant_id="acme", event_type="test", actor_id="u1").seal()
    store.append_audit(evt)
    assert store.load_audit("acme")[0].verify_integrity() is True


async def test_control_plane_api_and_rahul_onboarding_demo():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/")).status_code == 200
        h = (await client.get("/health")).json()
        assert h["product"] == "AgentFabric" and h["connectors"] == 3 and h["auditIntegrityOk"] is True

        demo = (await client.post("/demo/onboarding")).json()
        assert demo["audit_integrity_ok"] is True
        assert set(demo["plan"]["systems_involved"]) == {"oracle_hcm", "servicenow"}
        assert any(s["status"] == "APPROVAL_REQUIRED" for s in demo["executions"])
        assert any(s["status"] == "VERIFIED" for s in demo["executions"])

        rt = (await client.post("/evals/red-team")).json()
        assert rt["security_score_pct"] == 100.0

        ev = (await client.post("/evals/run")).json()
        assert ev["tool_selection_accuracy"] == 1.0

        dash = (await client.get("/dashboard")).json()
        assert dash["connected_systems"] == 3 and dash["published_tools"] == 10

        ver = (await client.get("/audit/verify")).json()
        assert ver["integrity_ok"] is True

        # Live Settings (read & patch — zero secrets leaked!)
        st = (await client.get("/settings")).json()
        assert "runtime" in st and "password" not in str(st).lower()
        upd = (await client.patch("/settings", json={"tenant_id": "acme", "execution_mode": "SHADOW"})).json()
        assert upd["tenant"]["execution_mode"] == "SHADOW"
        await client.patch("/settings", json={"tenant_id": "acme", "execution_mode": "LIVE"})

        # Dynamic Tenant creation
        t_resp = await client.post("/tenants", json={"tenant_id": "northstar", "name": "Northstar Health", "environment": "SIT"})
        assert t_resp.status_code == 201
        assert any(t["tenant_id"] == "northstar" for t in (await client.get("/tenants")).json())

        # Deep health & traces endpoint
        dh = (await client.get("/health?deep=true")).json()
        assert dh["connectorHealth"] and "oracle_hcm" in dh["connectorHealth"]
        assert isinstance((await client.get("/traces")).json(), list)

        # Bug #1 & #6 fix: Execute write -> APPROVAL_REQUIRED -> Approve auto-executes & updates SAME tx!
        gated = (await client.post("/agent/execute", json={
            "tenant_id": "acme", "user_id": "hr.admin", "role": "admin", "employee_ref": "100001",
            "tool_name": "create_incident",
            "arguments": {"title": "Auto-resume test", "requester_id": "100100"},
        })).json()
        assert gated["status"] == "APPROVAL_REQUIRED"
        tx_id = gated["transaction_id"]
        apr_id = gated["approval_id"]

        approved = (await client.post(f"/approvals/{apr_id}/approve", json={"actor_id": "hr.admin", "auto_execute": True})).json()
        assert approved["approval"]["status"] == "APPROVED"
        assert approved["execution"] is not None
        assert approved["execution"]["transaction_id"] == tx_id  # EXACT SAME tx updated!
        assert approved["execution"]["status"] == "VERIFIED"

        # Deny updates linked tx -> CANCELLED
        gated2 = (await client.post("/agent/execute", json={
            "tenant_id": "acme", "user_id": "hr.admin", "role": "admin", "employee_ref": "100001",
            "tool_name": "create_incident",
            "arguments": {"title": "Will deny", "requester_id": "100100"},
        })).json()
        await client.post(f"/approvals/{gated2['approval_id']}/deny", json={"actor_id": "hr.admin", "reason": "Not needed"})
        txs = (await client.get("/transactions")).json()
        denied_tx = next(t for t in txs if t["transaction_id"] == gated2["transaction_id"])
        assert denied_tx["execution_status"] == "CANCELLED"

        # Capability lifecycle promotion API (blocks DRAFT -> PUBLISHED jump!)
        comp = (await client.post("/capabilities/compile")).json()
        cap_id = comp["capabilities"][0]
        bad_tr = await client.post(f"/capabilities/{cap_id}/transition", json={"target_status": "PUBLISHED"})
        assert bad_tr.status_code == 400
        assert (await client.post(f"/capabilities/{cap_id}/transition", json={"target_status": "REVIEW"})).status_code == 200
        assert (await client.post(f"/capabilities/{cap_id}/transition", json={"target_status": "APPROVED"})).status_code == 200
        assert (await client.post(f"/capabilities/{cap_id}/transition", json={"target_status": "PUBLISHED"})).status_code == 200

        # Prod auth enforcement check
        old_env = os.environ.get("ENVIRONMENT")
        os.environ["ENVIRONMENT"] = "prod"
        try:
            r401 = await client.post("/agent/execute", json={"tool_name": "get_employee", "arguments": {"employee_id": "100100"}})
            assert r401.status_code == 401
        finally:
            if old_env is None:
                os.environ.pop("ENVIRONMENT", None)
            else:
                os.environ["ENVIRONMENT"] = old_env

        # Evaluations endpoint returns BOTH functional & red-team reports
        evs = (await client.get("/evaluations")).json()
        assert evs["functional"] and evs["red_team"]
