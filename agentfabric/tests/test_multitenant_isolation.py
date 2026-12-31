"""Dedicated multi-tenant isolation & security tests for AgentFabric Control Plane."""

import os
from httpx import ASGITransport, AsyncClient

os.environ["AGENTFABRIC_USE_STUB"] = "1"
from agentfabric.api.main import app


async def test_strict_multitenant_isolation_across_connections_txs_approvals_traces_and_audit():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Create a brand new isolated tenant 'beta-corp'
        r_t = await client.post("/tenants", json={"tenant_id": "beta-corp", "name": "Beta Corp", "environment": "UAT"})
        assert r_t.status_code == 201

        # 2. Executing as beta-corp WITHOUT configuring its own connection MUST fail 403 (never reuse acme's connection!)
        r_no_conn = await client.post("/agent/execute", json={
            "tenant_id": "beta-corp", "user_id": "admin", "role": "admin", "employee_ref": "B1",
            "tool_name": "get_employee", "arguments": {"employee_id": "B1"},
        })
        assert r_no_conn.status_code == 403
        assert "no configured connection" in r_no_conn.json()["detail"].lower()

        # 3. Configure beta-corp's OWN ServiceNow connection
        r_cn = await client.post("/tenants/beta-corp/connections", json={
            "connector_id": "servicenow", "base_url": "mock://beta-snow", "auth_mode": "oauth_client_credentials",
        })
        assert r_cn.status_code == 201

        # 4. Run a read/write in acme and verify ZERO leakage into beta-corp!
        acme_exec = (await client.post("/agent/execute", json={
            "tenant_id": "acme", "user_id": "hr.admin", "role": "admin", "employee_ref": "100001",
            "tool_name": "create_incident", "arguments": {"title": "ACME secret ticket", "requester_id": "100100"},
        })).json()
        assert acme_exec["status"] == "APPROVAL_REQUIRED"
        acme_apr = acme_exec["approval_id"]

        # beta-corp CANNOT see acme's approvals, transactions, traces, or audit!
        assert (await client.get("/approvals?tenant_id=beta-corp")).json() == []
        assert (await client.get("/transactions?tenant_id=beta-corp")).json() == []
        assert all(t["tenant_id"] == "beta-corp" for t in (await client.get("/traces?tenant_id=beta-corp")).json())
        beta_audit = (await client.get("/audit?tenant_id=beta-corp")).json()
        assert all(e["tenant_id"] == "beta-corp" for e in beta_audit)
        assert not any("ACME" in str(e) for e in beta_audit)

        # beta-corp CANNOT approve acme's approval_id!
        steal = await client.post(f"/approvals/{acme_apr}/approve?tenant_id=beta-corp", json={"actor_id": "evil"})
        assert steal.status_code == 400

        # 5. Settings isolation: switching beta-corp to SHADOW does NOT affect acme (LIVE)
        await client.patch("/settings", json={"tenant_id": "beta-corp", "execution_mode": "SHADOW"})
        beta_set = (await client.get("/settings?tenant_id=beta-corp")).json()
        acme_set = (await client.get("/settings?tenant_id=acme")).json()
        assert beta_set["tenant"]["execution_mode"] == "SHADOW"
        assert acme_set["tenant"]["execution_mode"] == "LIVE"
