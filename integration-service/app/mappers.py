"""OIC-style Mapper: Oracle Fusion HCM REST fields -> Canonical Enterprise Integration fields."""

from typing import Any


def map_employee_profile(
    worker: dict[str, Any],
    work_relationships: list[dict[str, Any]],
    assignments: list[dict[str, Any]],
    *,
    effective_date: str | None = None,
    correlation_id: str,
    hcm_mode: str,
) -> dict[str, Any]:
    primary_wr = work_relationships[0] if work_relationships else {}
    primary_asg = assignments[0] if assignments else {}
    return {
        "employeeNumber": worker.get("PersonNumber"),
        "personId": worker.get("PersonId"),
        "displayName": worker.get("DisplayName"),
        "firstName": worker.get("FirstName"),
        "lastName": worker.get("LastName"),
        "workEmail": worker.get("WorkEmail"),
        "country": worker.get("Country"),
        "hireDate": worker.get("HireDate"),
        "legalEmployerName": primary_wr.get("LegalEmployerName"),
        "workerType": primary_wr.get("WorkerType"),
        "assignmentNumber": primary_asg.get("AssignmentNumber"),
        "assignmentStatus": primary_asg.get("AssignmentStatusType"),
        "departmentName": primary_asg.get("DepartmentName"),
        "jobName": primary_asg.get("JobName"),
        "locationName": primary_asg.get("LocationName"),
        "businessUnitName": primary_asg.get("BusinessUnitName"),
        "managerName": primary_asg.get("ManagerName"),
        "managerPersonNumber": primary_asg.get("ManagerPersonNumber"),
        "effectiveStartDate": primary_asg.get("EffectiveStartDate"),
        "effectiveEndDate": primary_asg.get("EffectiveEndDate"),
        "queriedEffectiveDate": effective_date,
        "sourceMode": hcm_mode,
        "correlationId": correlation_id,
    }


def map_assignment(
    worker: dict[str, Any],
    assignment: dict[str, Any],
    *,
    effective_date: str | None = None,
    correlation_id: str,
) -> dict[str, Any]:
    return {
        "employeeNumber": worker.get("PersonNumber"),
        "displayName": worker.get("DisplayName"),
        "assignmentId": assignment.get("AssignmentId"),
        "assignmentNumber": assignment.get("AssignmentNumber"),
        "assignmentStatus": assignment.get("AssignmentStatusType"),
        "departmentName": assignment.get("DepartmentName"),
        "jobName": assignment.get("JobName"),
        "locationName": assignment.get("LocationName"),
        "businessUnitName": assignment.get("BusinessUnitName"),
        "managerName": assignment.get("ManagerName"),
        "managerPersonNumber": assignment.get("ManagerPersonNumber"),
        "effectiveStartDate": assignment.get("EffectiveStartDate"),
        "effectiveEndDate": assignment.get("EffectiveEndDate"),
        "actionCode": assignment.get("ActionCode"),
        "queriedEffectiveDate": effective_date,
        "correlationId": correlation_id,
    }


def map_absence(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "absenceEntryId": item.get("PersonAbsenceEntryId"),
        "employeeNumber": item.get("PersonNumber"),
        "absenceType": item.get("AbsenceType"),
        "startDate": item.get("StartDate"),
        "endDate": item.get("EndDate"),
        "durationDays": item.get("DurationDays"),
        "absenceStatus": item.get("AbsenceStatusCd"),
        "approvalStatus": item.get("ApprovalStatusCd"),
        "comments": item.get("Comments"),
        "idempotencyKey": item.get("IdempotencyKey"),
    }


def map_balance(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "planName": item.get("PlanName"),
        "absenceType": item.get("AbsenceType"),
        "accruedDays": item.get("AccruedDays"),
        "usedDays": item.get("UsedDays"),
        "remainingDays": item.get("RemainingDays"),
        "asOfDate": item.get("AsOfDate"),
    }


def map_goal(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "goalId": item.get("GoalId"),
        "goalName": item.get("GoalName"),
        "description": item.get("Description"),
        "goalStatus": item.get("GoalStatus"),
        "percentComplete": item.get("PercentComplete"),
        "targetCompletionDate": item.get("TargetCompletionDate"),
        "reviewPeriod": item.get("ReviewPeriod"),
    }


def map_learning(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "learningRecordId": item.get("LearnerLearningRecordId"),
        "courseNumber": item.get("CourseNumber"),
        "courseTitle": item.get("CourseTitle"),
        "assignmentType": item.get("AssignmentType"),
        "completionStatus": item.get("CompletionStatus"),
        "dueDate": item.get("DueDate"),
        "completedDate": item.get("CompletedDate"),
    }


def map_document(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "documentRecordId": item.get("DocumentsOfRecordId"),
        "documentCode": item.get("DocumentCode"),
        "documentType": item.get("DocumentType"),
        "documentName": item.get("DocumentName"),
        "country": item.get("Country"),
        "issuedDate": item.get("IssuedDate"),
        "expirationDate": item.get("ExpirationDate"),
        "status": item.get("Status"),
    }
