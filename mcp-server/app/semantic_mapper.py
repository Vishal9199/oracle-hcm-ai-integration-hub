"""Semantic mapping layer: Canonical Integration fields -> AI-friendly MCP semantic fields.

Oracle HCM Field         -> Integration Field     -> MCP Semantic Field
-------------------------------------------------------------------------
PersonNumber             -> employeeNumber        -> employee_id
DisplayName              -> displayName           -> full_name
DepartmentName           -> departmentName        -> department
JobName                  -> jobName               -> job_title
AssignmentStatusType     -> assignmentStatus      -> employment_status
LocationName             -> locationName          -> work_location
ManagerName              -> managerName           -> manager
EffectiveStartDate       -> effectiveStartDate    -> effective_from
EffectiveEndDate         -> effectiveEndDate      -> effective_to
"""

from typing import Any


def to_semantic_profile(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "employee_id": data.get("employeeNumber"),
        "full_name": data.get("displayName"),
        "email": data.get("workEmail"),
        "department": data.get("departmentName"),
        "job_title": data.get("jobName"),
        "employment_status": data.get("assignmentStatus"),
        "work_location": data.get("locationName"),
        "business_unit": data.get("businessUnitName"),
        "legal_employer": data.get("legalEmployerName"),
        "worker_type": data.get("workerType"),
        "manager": data.get("managerName"),
        "manager_employee_id": data.get("managerPersonNumber"),
        "country": data.get("country"),
        "hire_date": data.get("hireDate"),
        "effective_from": data.get("effectiveStartDate"),
        "effective_to": data.get("effectiveEndDate"),
        "queried_effective_date": data.get("queriedEffectiveDate"),
        "source_mode": data.get("sourceMode"),
        "correlation_id": data.get("correlationId"),
    }


def to_semantic_assignment(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "employee_id": data.get("employeeNumber"),
        "full_name": data.get("displayName"),
        "assignment_number": data.get("assignmentNumber"),
        "department": data.get("departmentName"),
        "job_title": data.get("jobName"),
        "employment_status": data.get("assignmentStatus"),
        "work_location": data.get("locationName"),
        "business_unit": data.get("businessUnitName"),
        "manager": data.get("managerName"),
        "effective_from": data.get("effectiveStartDate"),
        "effective_to": data.get("effectiveEndDate"),
        "action_code": data.get("actionCode"),
        "correlation_id": data.get("correlationId"),
    }


def to_semantic_leave_info(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "employee_id": data.get("employeeNumber"),
        "full_name": data.get("displayName"),
        "leave_balances": [
            {
                "leave_type": b.get("absenceType"),
                "plan_name": b.get("planName"),
                "accrued_days": b.get("accruedDays"),
                "used_days": b.get("usedDays"),
                "remaining_days": b.get("remainingDays"),
                "as_of_date": b.get("asOfDate"),
            }
            for b in data.get("balances", [])
        ],
        "leave_history": [
            {
                "absence_id": a.get("absenceEntryId"),
                "leave_type": a.get("absenceType"),
                "start_date": a.get("startDate"),
                "end_date": a.get("endDate"),
                "duration_days": a.get("durationDays"),
                "status": a.get("absenceStatus"),
                "approval_status": a.get("approvalStatus"),
                "comments": a.get("comments"),
            }
            for a in data.get("absences", [])
        ],
        "correlation_id": data.get("correlationId"),
    }


def to_semantic_leave_result(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("status") == "CONFIRMATION_REQUIRED":
        preview = data.get("preview", {})
        return {
            "status": "confirmation_required",
            "message": data.get("message"),
            "preview": {
                "employee_id": preview.get("employeeNumber"),
                "full_name": preview.get("displayName"),
                "department": preview.get("departmentName"),
                "leave_type": preview.get("absenceType"),
                "start_date": preview.get("startDate"),
                "end_date": preview.get("endDate"),
                "duration_days": preview.get("durationDays"),
                "remaining_balance_before": preview.get("remainingBalanceBefore"),
                "idempotency_key": preview.get("idempotencyKey"),
            },
            "correlation_id": data.get("correlationId"),
        }

    tx = data.get("transaction", {})
    return {
        "status": data.get("status", "SUBMITTED").lower(),
        "absence_id": tx.get("absenceEntryId"),
        "employee_id": tx.get("employeeNumber"),
        "leave_type": tx.get("absenceType"),
        "start_date": tx.get("startDate"),
        "end_date": tx.get("endDate"),
        "duration_days": tx.get("durationDays"),
        "approval_status": tx.get("approvalStatus"),
        "department_at_leave_date": data.get("departmentAtLeaveDate"),
        "idempotency_key": data.get("idempotencyKey"),
        "retry_count": data.get("retryCount", 0),
        "correlation_id": data.get("correlationId"),
    }


def to_semantic_goals(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "employee_id": data.get("employeeNumber"),
        "full_name": data.get("displayName"),
        "total_goals": data.get("totalGoals", 0),
        "goals": [
            {
                "goal_id": g.get("goalId"),
                "title": g.get("goalName"),
                "description": g.get("description"),
                "status": g.get("goalStatus"),
                "percent_complete": g.get("percentComplete"),
                "target_date": g.get("targetCompletionDate"),
                "review_period": g.get("reviewPeriod"),
            }
            for g in data.get("goals", [])
        ],
        "correlation_id": data.get("correlationId"),
    }


def to_semantic_learning(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "employee_id": data.get("employeeNumber"),
        "full_name": data.get("displayName"),
        "total_courses": data.get("totalRecords", 0),
        "learning_records": [
            {
                "record_id": r.get("learningRecordId"),
                "course_code": r.get("courseNumber"),
                "course_title": r.get("courseTitle"),
                "assignment_type": r.get("assignmentType"),
                "completion_status": r.get("completionStatus"),
                "due_date": r.get("dueDate"),
                "completed_date": r.get("completedDate"),
            }
            for r in data.get("learningRecords", [])
        ],
        "correlation_id": data.get("correlationId"),
    }


def to_semantic_documents(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "employee_id": data.get("employeeNumber"),
        "full_name": data.get("displayName"),
        "total_documents": data.get("totalDocuments", 0),
        "documents": [
            {
                "document_id": d.get("documentRecordId"),
                "document_code": d.get("documentCode"),
                "document_type": d.get("documentType"),
                "title": d.get("documentName"),
                "country": d.get("country"),
                "issued_date": d.get("issuedDate"),
                "expiration_date": d.get("expirationDate"),
                "status": d.get("status"),
            }
            for d in data.get("documents", [])
        ],
        "correlation_id": data.get("correlationId"),
    }
