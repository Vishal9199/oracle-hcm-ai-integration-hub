"""Tenant-scoped Manager Hierarchy Graph (cycle-safe, effective-date aware).

Supports:
- self-access
- direct-report access (MANAGER)
- indirect-report access with optional max_depth (DIRECTOR / CEO)
- strict peer denial
- strict cross-tenant isolation
"""

from collections import defaultdict, deque
from datetime import datetime
from typing import Any
from agentfabric.domain import ManagerRelationship, User, utc_now


class ManagerGraph:
    def __init__(
        self,
        users: list[User] | None = None,
        relationships: list[ManagerRelationship] | None = None,
    ) -> None:
        # tenant_id -> user_id -> User
        self._users: dict[str, dict[str, User]] = defaultdict(dict)
        # tenant_id -> manager_user_id -> list[ManagerRelationship]
        self._children: dict[str, dict[str, list[ManagerRelationship]]] = defaultdict(lambda: defaultdict(list))
        # tenant_id -> user_id -> list[ManagerRelationship]
        self._parents: dict[str, dict[str, list[ManagerRelationship]]] = defaultdict(lambda: defaultdict(list))

        for u in users or []:
            self.add_user(u)
        for rel in relationships or []:
            self.add_relationship(rel)

    def add_user(self, user: User) -> None:
        self._users[user.tenant_id][user.user_id] = user
        if user.manager_id:
            # Avoid duplicate implicit edge if already explicitly registered
            existing = self._children[user.tenant_id][user.manager_id]
            if not any(r.user_id == user.user_id for r in existing):
                self.add_relationship(
                    ManagerRelationship(
                        tenant_id=user.tenant_id,
                        user_id=user.user_id,
                        manager_user_id=user.manager_id,
                        effective_from=user.created_at,
                    )
                )

    def add_relationship(self, rel: ManagerRelationship) -> None:
        self._children[rel.tenant_id][rel.manager_user_id].append(rel)
        self._parents[rel.tenant_id][rel.user_id].append(rel)

    def direct_reports(
        self, tenant_id: str, manager_user_id: str, *, as_of: datetime | None = None
    ) -> set[str]:
        ref = as_of or utc_now()
        edges = self._children.get(tenant_id, {}).get(manager_user_id, [])
        return {e.user_id for e in edges if e.is_effective(ref)}

    def all_reports(
        self,
        tenant_id: str,
        manager_user_id: str,
        *,
        max_depth: int | None = None,
        as_of: datetime | None = None,
    ) -> set[str]:
        """Cycle-safe BFS returning all direct + indirect report user_ids within tenant_id."""
        ref = as_of or utc_now()
        visited: set[str] = {manager_user_id}
        reports: set[str] = set()
        queue: deque[tuple[str, int]] = deque([(manager_user_id, 0)])

        while queue:
            current, depth = queue.popleft()
            if max_depth is not None and depth >= max_depth:
                continue
            for child_id in self.direct_reports(tenant_id, current, as_of=ref):
                if child_id not in visited:
                    visited.add(child_id)
                    reports.add(child_id)
                    queue.append((child_id, depth + 1))
        return reports

    def managed_employee_ids(
        self,
        tenant_id: str,
        manager_user_id: str,
        *,
        include_indirect: bool = False,
        max_depth: int | None = None,
        as_of: datetime | None = None,
    ) -> frozenset[str]:
        """Resolves permitted subordinate user_ids to their verified employee_ids in this tenant."""
        report_uids = (
            self.all_reports(tenant_id, manager_user_id, max_depth=max_depth, as_of=as_of)
            if include_indirect
            else self.direct_reports(tenant_id, manager_user_id, as_of=as_of)
        )
        tenant_users = self._users.get(tenant_id, {})
        return frozenset(
            tenant_users[uid].employee_id
            for uid in report_uids
            if uid in tenant_users and tenant_users[uid].employee_id
        )

    def can_access_user(
        self,
        tenant_id: str,
        actor_user_id: str,
        target_user_id: str,
        *,
        allow_indirect: bool = False,
        max_depth: int | None = None,
        as_of: datetime | None = None,
    ) -> bool:
        tenant_users = self._users.get(tenant_id, {})
        if actor_user_id not in tenant_users or target_user_id not in tenant_users:
            return False
        if actor_user_id == target_user_id:
            return True
        if allow_indirect:
            return target_user_id in self.all_reports(tenant_id, actor_user_id, max_depth=max_depth, as_of=as_of)
        return target_user_id in self.direct_reports(tenant_id, actor_user_id, as_of=as_of)

    def can_access_employee(
        self,
        tenant_id: str,
        actor_user_id: str,
        target_employee_id: str,
        *,
        allow_indirect: bool = False,
        max_depth: int | None = None,
        as_of: datetime | None = None,
    ) -> bool:
        tenant_users = self._users.get(tenant_id, {})
        actor = tenant_users.get(actor_user_id)
        if not actor:
            return False
        if actor.employee_id == target_employee_id:
            return True
        managed = self.managed_employee_ids(
            tenant_id,
            actor_user_id,
            include_indirect=allow_indirect,
            max_depth=max_depth,
            as_of=as_of,
        )
        return target_employee_id in managed

    def get_manager_chain(
        self, tenant_id: str, user_id: str, *, as_of: datetime | None = None
    ) -> list[str]:
        """Returns bottom-up manager user_ids (immediate manager first), cycle-safe."""
        ref = as_of or utc_now()
        chain: list[str] = []
        visited: set[str] = {user_id}
        current = user_id
        while True:
            edges = [
                e for e in self._parents.get(tenant_id, {}).get(current, [])
                if e.is_effective(ref)
            ]
            if not edges:
                break
            mgr_id = edges[0].manager_user_id
            if mgr_id in visited:
                break
            visited.add(mgr_id)
            chain.append(mgr_id)
            current = mgr_id
        return chain

    def org_tree(
        self, tenant_id: str, *, root_user_id: str | None = None, as_of: datetime | None = None
    ) -> list[dict[str, Any]]:
        """Builds a JSON-serializable org tree scoped to tenant_id for Console UI."""
        ref = as_of or utc_now()
        tenant_users = self._users.get(tenant_id, {})

        def _build(uid: str, seen: set[str]) -> dict[str, Any]:
            u = tenant_users.get(uid)
            node: dict[str, Any] = {
                "user_id": uid,
                "display_name": u.display_name if u else uid,
                "email": u.email if u else None,
                "employee_id": u.employee_id if u else None,
                "roles": sorted(u.roles) if u else [],
                "reports": [],
            }
            for child_id in sorted(self.direct_reports(tenant_id, uid, as_of=ref)):
                if child_id not in seen:
                    node["reports"].append(_build(child_id, seen | {child_id}))
            return node

        if root_user_id:
            return [_build(root_user_id, {root_user_id})] if root_user_id in tenant_users else []

        roots = [
            uid for uid in sorted(tenant_users)
            if not any(e.is_effective(ref) for e in self._parents.get(tenant_id, {}).get(uid, []))
        ]
        return [_build(r, {r}) for r in roots]
