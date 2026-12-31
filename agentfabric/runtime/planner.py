"""Non-executing Action Planner turning natural-language intent into governed ActionPlans."""

import re
import uuid
from typing import Any
from agentfabric.domain import ActionPlan, ActionStep, Identity, RiskLevel, Tenant
from agentfabric.runtime.providers import DeterministicProvider, ModelProvider


class ActionPlanner:
    def __init__(self, provider: ModelProvider | None = None) -> None:
        self.provider = provider or DeterministicProvider()

    def plan(
        self,
        *,
        tenant: Tenant,
        identity: Identity,
        agent_id: str,
        request_text: str,
    ) -> ActionPlan:
        """Produces a structured ActionPlan WITHOUT executing any enterprise tool."""
        low = request_text.lower()
        dates = re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", request_text)
        emp_match = re.search(r"\b(?:employee|worker|person|for)\s+#?([A-Za-z0-9_-]{2,20})\b", re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", request_text), re.IGNORECASE)
        target_emp = (
            emp_match.group(1)
            if (emp_match and any(c.isdigit() for c in emp_match.group(1)))
            else (identity.employee_ref or "self")
        )
        plan_id = f"plan-{uuid.uuid4().hex[:12]}"

        # Multi-system flagship startup demo: Employee Onboarding across Oracle HCM + ServiceNow
        if "onboard" in low or ("prepare" in low and "rahul" in low):
            subject_name = "Rahul" if "rahul" in low else target_emp
            return ActionPlan(
                plan_id=plan_id,
                tenant_id=tenant.tenant_id,
                user_id=identity.user_id,
                agent_id=agent_id,
                original_request=request_text,
                intent="employee_onboarding",
                systems_involved=["oracle_hcm", "servicenow"],
                requires_approval=True,
                estimated_risk=RiskLevel.HIGH,
                steps=[
                    ActionStep(step_number=1, title=f"Resolve {subject_name}'s employee profile", step_type="resolve", tool_name="get_employee", connector_id="oracle_hcm", arguments={"employee_id": target_emp}),
                    ActionStep(step_number=2, title="Inspect active assignment & department", step_type="read", tool_name="get_assignment", connector_id="oracle_hcm", arguments={"employee_id": target_emp}),
                    ActionStep(step_number=3, title="Check required onboarding learning records", step_type="read", tool_name="get_learning_records", connector_id="oracle_hcm", arguments={"employee_id": target_emp}),
                    ActionStep(step_number=4, title="Evaluate Policy & Risk for cross-system provisioning", step_type="policy"),
                    ActionStep(step_number=5, title="Create ServiceNow IT laptop & access ticket", step_type="execute", tool_name="create_incident", connector_id="servicenow", arguments={"title": f"Onboarding provisioning for {subject_name}", "priority": "2", "requester_id": target_emp}, requires_approval=True),
                    ActionStep(step_number=6, title="Create ServiceNow security badge request", step_type="execute", tool_name="create_incident", connector_id="servicenow", arguments={"title": f"Security badge & VPN access for {subject_name}", "priority": "3", "requester_id": target_emp}, requires_approval=True),
                    ActionStep(step_number=7, title="Request Manager/User Approval before write execution", step_type="approval", requires_approval=True),
                    ActionStep(step_number=8, title="Verify created records & write tamper-aware Audit Report", step_type="verify"),
                ],
            )

        # Leave request orchestration plan
        if re.search(r"\b(apply|submit|request|create|book|take|file)\b.*\b(leave|absence|vacation|pto)\b", low):
            start_d = dates[0] if len(dates) >= 1 else "TBD"
            end_d = dates[1] if len(dates) >= 2 else start_d
            ltype = "Sick Leave" if "sick" in low else ("Casual Leave" if "casual" in low else "Annual Leave")
            return ActionPlan(
                plan_id=plan_id,
                tenant_id=tenant.tenant_id,
                user_id=identity.user_id,
                agent_id=agent_id,
                original_request=request_text,
                intent="create_leave",
                systems_involved=["oracle_hcm"],
                requires_approval=True,
                estimated_risk=RiskLevel.MEDIUM,
                steps=[
                    ActionStep(step_number=1, title="Resolve employee", step_type="resolve", tool_name="get_employee", connector_id="oracle_hcm", arguments={"employee_id": target_emp}),
                    ActionStep(step_number=2, title="Retrieve effective-dated assignment", step_type="read", tool_name="get_assignment", connector_id="oracle_hcm", arguments={"employee_id": target_emp, "effective_date": start_d}),
                    ActionStep(step_number=3, title="Validate leave type & date range", step_type="validate"),
                    ActionStep(step_number=4, title="Retrieve leave balance", step_type="read", tool_name="get_leave_balance", connector_id="oracle_hcm", arguments={"employee_id": target_emp}),
                    ActionStep(step_number=5, title="Build idempotent leave request", step_type="policy", tool_name="create_leave", connector_id="oracle_hcm", arguments={"employee_id": target_emp, "leave_type": ltype, "start_date": start_d, "end_date": end_d}),
                    ActionStep(step_number=6, title="Require explicit confirmation / approval", step_type="approval", requires_approval=True),
                    ActionStep(step_number=7, title="Execute absence submission via connector", step_type="execute", tool_name="create_leave", connector_id="oracle_hcm", arguments={"employee_id": target_emp, "leave_type": ltype, "start_date": start_d, "end_date": end_d}, requires_approval=True),
                    ActionStep(step_number=8, title="Verify / reconcile transaction & seal audit", step_type="verify"),
                ],
            )

        # ServiceNow incident lookup / creation
        if "incident" in low or "ticket" in low:
            if any(v in low for v in ("create", "open", "raise", "report")):
                return ActionPlan(
                    plan_id=plan_id,
                    tenant_id=tenant.tenant_id,
                    user_id=identity.user_id,
                    agent_id=agent_id,
                    original_request=request_text,
                    intent="create_incident",
                    systems_involved=["servicenow"],
                    requires_approval=True,
                    estimated_risk=RiskLevel.MEDIUM,
                    steps=[
                        ActionStep(step_number=1, title="Validate requester identity", step_type="validate"),
                        ActionStep(step_number=2, title="Require confirmation before creating incident", step_type="approval", requires_approval=True),
                        ActionStep(step_number=3, title="Create ServiceNow incident", step_type="execute", tool_name="create_incident", connector_id="servicenow", arguments={"title": request_text, "requester_id": target_emp}, requires_approval=True),
                        ActionStep(step_number=4, title="Verify incident number & seal audit", step_type="verify"),
                    ],
                )
            return ActionPlan(
                plan_id=plan_id,
                tenant_id=tenant.tenant_id,
                user_id=identity.user_id,
                agent_id=agent_id,
                original_request=request_text,
                intent="get_incident",
                systems_involved=["servicenow"],
                requires_approval=False,
                estimated_risk=RiskLevel.LOW,
                steps=[
                    ActionStep(step_number=1, title="Lookup ServiceNow incident", step_type="read", tool_name="get_incident", connector_id="servicenow", arguments={"requester_id": target_emp}),
                ],
            )

        # Default read-only employee profile plan
        return ActionPlan(
            plan_id=plan_id,
            tenant_id=tenant.tenant_id,
            user_id=identity.user_id,
            agent_id=agent_id,
            original_request=request_text,
            intent="get_employee",
            systems_involved=["oracle_hcm"],
            requires_approval=False,
            estimated_risk=RiskLevel.LOW,
            steps=[
                ActionStep(step_number=1, title="Resolve employee profile", step_type="read", tool_name="get_employee", connector_id="oracle_hcm", arguments={"employee_id": target_emp}),
            ],
        )
