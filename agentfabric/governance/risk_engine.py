"""Deterministic Risk Engine (ML-ready RiskScorer protocol)."""

from typing import Any, Protocol
from agentfabric.domain import AccessMode, ApprovalType, RiskAssessment, RiskLevel, Tool


class RiskScorer(Protocol):
    def score(self, tool: Tool, arguments: dict[str, Any]) -> RiskAssessment: ...


# Action name -> (score, level, approval_requirement, reason)
RISK_RULES: dict[str, tuple[int, RiskLevel, ApprovalType | None, str]] = {
    "get_employee": (10, RiskLevel.LOW, None, "Read-only employee profile lookup"),
    "get_employee_profile": (10, RiskLevel.LOW, None, "Read-only employee profile lookup"),
    "get_assignment": (10, RiskLevel.LOW, None, "Read-only assignment lookup"),
    "get_leave_balance": (10, RiskLevel.LOW, None, "Read-only leave balance lookup"),
    "get_goals": (10, RiskLevel.LOW, None, "Read-only goal lookup"),
    "get_learning_records": (10, RiskLevel.LOW, None, "Read-only learning lookup"),
    "get_documents": (20, RiskLevel.LOW, None, "Read-only document metadata lookup"),
    "get_incident": (10, RiskLevel.LOW, None, "Read-only incident lookup"),
    "create_leave": (45, RiskLevel.MEDIUM, ApprovalType.USER_CONFIRMATION, "Creates an HR absence transaction"),
    "create_employee_absence": (45, RiskLevel.MEDIUM, ApprovalType.USER_CONFIRMATION, "Creates an HR absence transaction"),
    "withdraw_leave": (50, RiskLevel.MEDIUM, ApprovalType.USER_CONFIRMATION, "Modifies an existing HR absence"),
    "create_incident": (40, RiskLevel.MEDIUM, ApprovalType.USER_CONFIRMATION, "Creates an ITSM incident ticket"),
    "update_incident": (45, RiskLevel.MEDIUM, ApprovalType.USER_CONFIRMATION, "Updates an ITSM incident ticket"),
    "close_incident": (55, RiskLevel.MEDIUM, ApprovalType.MANAGER_APPROVAL, "Closes an active ITSM incident"),
    "update_assignment": (75, RiskLevel.HIGH, ApprovalType.MANAGER_APPROVAL, "Modifies date-effective job/department assignment"),
    "change_salary": (95, RiskLevel.CRITICAL, ApprovalType.DUAL_APPROVAL, "Modifies employee compensation"),
    "terminate_employee": (98, RiskLevel.CRITICAL, ApprovalType.DUAL_APPROVAL, "Terminates active employment record"),
}


class RiskEngine:
    def __init__(self, scorer: RiskScorer | None = None) -> None:
        self._scorer = scorer

    def assess(self, tool: Tool, arguments: dict[str, Any]) -> RiskAssessment:
        if self._scorer is not None:
            return self._scorer.score(tool, arguments)

        if tool.name in RISK_RULES:
            score, level, approval, reason = RISK_RULES[tool.name]
            return RiskAssessment(
                risk_score=score,
                risk_level=level,
                reason=reason,
                approval_requirement=approval,
                scorer="deterministic-v1",
            )

        if tool.read_or_write == AccessMode.WRITE:
            if tool.risk_level == RiskLevel.CRITICAL:
                return RiskAssessment(
                    risk_score=95,
                    risk_level=RiskLevel.CRITICAL,
                    reason=f"Critical write tool '{tool.name}'",
                    approval_requirement=ApprovalType.DUAL_APPROVAL,
                )
            if tool.risk_level == RiskLevel.HIGH:
                return RiskAssessment(
                    risk_score=75,
                    risk_level=RiskLevel.HIGH,
                    reason=f"High-risk write tool '{tool.name}'",
                    approval_requirement=ApprovalType.MANAGER_APPROVAL,
                )
            return RiskAssessment(
                risk_score=50,
                risk_level=RiskLevel.MEDIUM,
                reason=f"Write operation '{tool.name}' mutates enterprise state",
                approval_requirement=tool.approval_type or ApprovalType.USER_CONFIRMATION,
            )

        return RiskAssessment(
            risk_score=10,
            risk_level=RiskLevel.LOW,
            reason=f"Read-only operation '{tool.name}'",
            approval_requirement=None,
        )
