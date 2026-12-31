"""Phase 3 tests: tenant-scoped SQLite persistence for Users, Roles, Groups, Hierarchy & Agents."""

from pathlib import Path
from agentfabric.domain import (
    AgentIdentity,
    Group,
    ManagerRelationship,
    Role,
    RoleCode,
    User,
    UserStatus,
)
from agentfabric.storage.sqlite_store import SQLiteControlPlaneStore


def test_tenant_scoped_identity_persistence_and_isolation(tmp_path: Path):
    db_file = tmp_path / "identity_test.db"
    store = SQLiteControlPlaneStore(db_file)

    # Same user_id across two tenants MUST stay completely isolated via composite PK!
    u_acme = User(
        user_id="user-1",
        tenant_id="acme",
        email="vishal@acme.com",
        display_name="Vishal (ACME)",
        employee_id="100100",
        roles=frozenset({RoleCode.EMPLOYEE.value}),
        status=UserStatus.ACTIVE,
    )
    u_acme_mgr = User(
        user_id="user-mgr",
        tenant_id="acme",
        email="priya@acme.com",
        display_name="Priya (ACME)",
        employee_id="100010",
        roles=frozenset({RoleCode.MANAGER.value}),
    )
    u_ns = User(
        user_id="user-1",
        tenant_id="northstar",
        email="alex@northstar.com",
        display_name="Alex (Northstar)",
        employee_id="NS-100",
        roles=frozenset({RoleCode.EMPLOYEE.value}),
    )
    store.save_user(u_acme)
    store.save_user(u_acme_mgr)
    store.save_user(u_ns)

    store.save_role(Role(role_code=RoleCode.HR_ADMIN.value, tenant_id="acme", display_name="HR Admin"))
    store.save_group(Group(group_id="grp-it", tenant_id="acme", name="IT Group"))
    store.save_manager_relationship(
        ManagerRelationship(tenant_id="acme", user_id="user-1", manager_user_id="user-mgr")
    )
    store.save_agent_identity(
        AgentIdentity(agent_id="hr-assistant", tenant_id="acme", name="HR Assistant")
    )

    # Re-open DB simulating process restart
    reopened = SQLiteControlPlaneStore(db_file)
    assert reopened.get_user("acme", "user-1").email == "vishal@acme.com"  # type: ignore[union-attr]
    assert reopened.get_user("northstar", "user-1").email == "alex@northstar.com"  # type: ignore[union-attr]
    assert reopened.get_user_by_email("northstar", "vishal@acme.com") is None
    assert len(reopened.load_users("acme")) == 2
    assert len(reopened.load_users("northstar")) == 1
    assert len(reopened.load_roles("acme")) == 1 and reopened.load_roles("northstar") == []
    assert len(reopened.load_groups("acme")) == 1 and reopened.load_groups("northstar") == []
    assert len(reopened.load_manager_relationships("acme")) == 1
    assert reopened.load_manager_relationships("northstar") == []
    assert len(reopened.load_agent_identities("acme")) == 1
    assert reopened.load_agent_identities("northstar") == []

    # Deleting user cleans up reporting edges inside that tenant ONLY
    assert reopened.delete_user("acme", "user-1") is True
    assert reopened.load_manager_relationships("acme") == []
    assert reopened.get_user("northstar", "user-1") is not None


def test_postgres_rls_migration_blueprint_present():
    mig = Path(__file__).resolve().parents[1] / "storage" / "migrations" / "002_identity_rls.sql"
    sql = mig.read_text(encoding="utf-8")
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "FORCE ROW LEVEL SECURITY" in sql
    assert "CREATE POLICY tenant_isolation" in sql
    assert "app.current_tenant_id" in sql
    for tbl in ("users", "roles", "groups", "manager_relationships", "agent_identities", "sessions"):
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in sql
