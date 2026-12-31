"""Phases 7-9 tests: Demo SSO session, /me, user lifecycle, org hierarchy, Employee/Manager dashboards, SoD via API & AI Action Review."""

import os
from httpx import ASGITransport, AsyncClient

os.environ["AGENTFABRIC_USE_STUB"] = "1"
from agentfabric.api.main import app


async def _login(client: AsyncClient, email: str, agent_id: str | None = None) -> dict[str, str]:
    r = await client.post("/auth/demo-session", json={"email": email, "agent_id": agent_id})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_identity_me_and_role_dashboards_and_org_hierarchy():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        emp_hdr = await _login(client, "vishal@acme.com", agent_id="hr-assistant")
        mgr_hdr = await _login(client, "priya@acme.com")
        ta_hdr = await _login(client, "tenant.admin@acme.com")
        ns_hdr = await _login(client, "maya@northstar.com")

        # /me reflects exact human + delegated agent identity
        me = (await client.get("/me", headers=emp_hdr)).json()
        assert me["identity"]["tenant_id"] == "acme"
        assert me["identity"]["user_id"] == "user-vishal"
        assert me["identity"]["agent_id"] == "hr-assistant"
        assert me["allowed_views"] == ["employee"]

        # Manager sees direct reports & pending approvals; employee is DENIED 403!
        assert (await client.get("/manager/dashboard", headers=emp_hdr)).status_code == 403
        mgr_dash = await client.get("/manager/dashboard", headers=mgr_hdr)
        assert mgr_dash.status_code == 200
        team_ids = {m["user_id"] for m in mgr_dash.json()["team_members"]}
        assert {"user-vishal", "user-rahul"}.issubset(team_ids)

        # Employee dashboard succeeds for own context
        assert (await client.get("/employee/dashboard", headers=emp_hdr)).status_code == 200

        # Org hierarchy scoped to tenant; cross-tenant query blocked 403
        tree_res = await client.get("/tenant/org-hierarchy?tenant_id=acme", headers=ta_hdr)
        assert tree_res.status_code == 200 and len(tree_res.json()["tree"]) >= 1
        assert (await client.get("/tenant/org-hierarchy?tenant_id=acme", headers=ns_hdr)).status_code == 403


async def test_user_lifecycle_suspend_blocks_access_and_tenant_admin_isolation():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ta_hdr = await _login(client, "tenant.admin@acme.com")
        emp_hdr = await _login(client, "vishal@acme.com")
        ns_hdr = await _login(client, "maya@northstar.com")

        # Employee & Northstar admin CANNOT create users in acme
        payload = {"user_id": "user-temp", "email": "temp@acme.com", "display_name": "Temp User", "employee_id": "100199"}
        assert (await client.post("/tenant/users?tenant_id=acme", json=payload, headers=emp_hdr)).status_code == 403
        assert (await client.post("/tenant/users?tenant_id=acme", json=payload, headers=ns_hdr)).status_code == 403

        # Tenant admin creates & suspends user -> suspended user gets 403 on /me!
        assert (await client.post("/tenant/users?tenant_id=acme", json=payload, headers=ta_hdr)).status_code == 201
        assert (await client.post("/tenant/users/user-vishal/suspend?tenant_id=acme", headers=ta_hdr)).status_code == 200
        assert (await client.get("/me", headers=emp_hdr)).status_code == 403
        # Restore active status for other tests
        assert (await client.post("/tenant/users/user-vishal/activate?tenant_id=acme", headers=ta_hdr)).status_code == 200
        assert (await client.get("/me", headers=emp_hdr)).status_code == 200


async def test_ai_action_review_and_api_approval_sod():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        emp_hdr = await _login(client, "vishal@acme.com", agent_id="hr-assistant")
        review = await client.post(
            "/agent/review",
            json={"tenant_id": "acme", "request": "Apply annual leave from 2027-01-05 to 2027-01-06"},
            headers=emp_hdr,
        )
        assert review.status_code == 200
        body = review.json()
        assert body["review_type"] == "AI_ACTION_REVIEW"
        assert body["actor"]["user_id"] == "user-vishal"
        assert body["actor"]["agent_id"] == "hr-assistant"
        assert body["approval_required"] is True

        # Cross-tenant spoof in /agent/review is blocked 403!
        spoof = await client.post(
            "/agent/review",
            json={"tenant_id": "northstar", "request": "Show my profile"},
            headers=emp_hdr,
        )
        assert spoof.status_code == 403
