"""Phase 4 tests: ManagerGraph (self, direct, indirect, peer, cross-tenant, cycles, effective dates)."""

from datetime import datetime, timedelta, timezone
from agentfabric.domain import ManagerRelationship, RoleCode, User
from agentfabric.identity import ManagerGraph


def _build_acme_org() -> ManagerGraph:
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    users = [
        User(user_id="ceo", tenant_id="acme", email="ceo@acme.com", display_name="CEO", employee_id="100001", roles=frozenset({RoleCode.DIRECTOR.value}), created_at=t0),
        User(user_id="dir", tenant_id="acme", email="dir@acme.com", display_name="Director", employee_id="100005", manager_id="ceo", roles=frozenset({RoleCode.DIRECTOR.value}), created_at=t0),
        User(user_id="priya", tenant_id="acme", email="priya@acme.com", display_name="Priya", employee_id="100010", manager_id="dir", roles=frozenset({RoleCode.MANAGER.value}), created_at=t0),
        User(user_id="vishal", tenant_id="acme", email="vishal@acme.com", display_name="Vishal", employee_id="100100", manager_id="priya", roles=frozenset({RoleCode.EMPLOYEE.value}), created_at=t0),
        User(user_id="rahul", tenant_id="acme", email="rahul@acme.com", display_name="Rahul", employee_id="100101", manager_id="priya", roles=frozenset({RoleCode.EMPLOYEE.value}), created_at=t0),
        # Different tenant with overlapping employee_id!
        User(user_id="ns-emp", tenant_id="northstar", email="ns@northstar.com", display_name="NS Emp", employee_id="100100", roles=frozenset({RoleCode.EMPLOYEE.value}), created_at=t0),
    ]
    return ManagerGraph(users=users)


def test_self_direct_indirect_peer_and_cross_tenant():
    g = _build_acme_org()
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)

    # Self-access
    assert g.can_access_user("acme", "vishal", "vishal", as_of=now) is True
    assert g.can_access_employee("acme", "vishal", "100100", as_of=now) is True

    # Direct reports (priya -> vishal, rahul)
    assert g.direct_reports("acme", "priya", as_of=now) == {"vishal", "rahul"}
    assert g.can_access_employee("acme", "priya", "100100", as_of=now) is True
    assert g.can_access_employee("acme", "priya", "100005", as_of=now) is False  # cannot access own director!

    # Indirect reports (dir -> vishal requires allow_indirect=True)
    assert g.can_access_employee("acme", "dir", "100100", allow_indirect=False, as_of=now) is False
    assert g.can_access_employee("acme", "dir", "100100", allow_indirect=True, as_of=now) is True
    assert g.can_access_employee("acme", "ceo", "100100", allow_indirect=True, max_depth=2, as_of=now) is False
    assert g.can_access_employee("acme", "ceo", "100100", allow_indirect=True, max_depth=3, as_of=now) is True

    # Unauthorized peer access
    assert g.can_access_user("acme", "vishal", "rahul", as_of=now) is False
    assert g.can_access_employee("acme", "vishal", "100101", as_of=now) is False

    # Cross-tenant isolation (even with matching employee_id!)
    assert g.can_access_user("acme", "ceo", "ns-emp", allow_indirect=True, as_of=now) is False
    assert g.can_access_employee("northstar", "priya", "100100", as_of=now) is False

    # Manager chain + org tree
    assert g.get_manager_chain("acme", "vishal", as_of=now) == ["priya", "dir", "ceo"]
    tree = g.org_tree("acme", as_of=now)
    assert len(tree) == 1 and tree[0]["user_id"] == "ceo"


def test_cycle_safety_and_effective_date_expiry():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    t_end = datetime(2026, 6, 30, tzinfo=timezone.utc)
    g = ManagerGraph(
        users=[
            User(user_id="a", tenant_id="acme", email="a@acme.com", display_name="A", employee_id="E1", created_at=t0),
            User(user_id="b", tenant_id="acme", email="b@acme.com", display_name="B", employee_id="E2", created_at=t0),
        ],
        relationships=[
            ManagerRelationship(tenant_id="acme", user_id="b", manager_user_id="a", effective_from=t0, effective_to=t_end),
            ManagerRelationship(tenant_id="acme", user_id="a", manager_user_id="b", effective_from=t0, effective_to=t_end),
        ],
    )
    mid = datetime(2026, 3, 1, tzinfo=timezone.utc)
    after = datetime(2026, 8, 1, tzinfo=timezone.utc)
    # Terminates cleanly without infinite loop
    assert g.all_reports("acme", "a", as_of=mid) == {"b"}
    assert g.get_manager_chain("acme", "a", as_of=mid) == ["b"]
    # Expired edge revokes subordinate visibility automatically
    assert g.all_reports("acme", "a", as_of=after) == set()
    assert g.can_access_employee("acme", "a", "E2", as_of=after) is False
