"""OIC-style Mapper: Oracle Fusion HCM REST fields -> Canonical Enterprise Integration fields."""

from typing import Any


def _pick(item: dict[str, Any], *keys: str) -> Any:
    """Returns the first present non-None value (handles real Fusion vs mock key casing)."""
    for k in keys:
        if k in item and item[k] is not None:
            return item[k]
    return None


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
        "country": _pick(worker, "Country", "CountryOfBirth") or primary_wr.get("LegislationCode"),
        "hireDate": _pick(worker, "HireDate") or primary_wr.get("StartDate"),
        "legalEmployerName": primary_wr.get("LegalEmployerName"),
        "workerType": primary_wr.get("WorkerType"),
        "assignmentNumber": primary_asg.get("AssignmentNumber"),
        "assignmentStatus": _pick(primary_asg, "AssignmentStatusType", "AssignmentStatusTypeCode"),
        "departmentName": primary_asg.get("DepartmentName"),
        "jobName": _pick(primary_asg, "JobName", "JobCode", "AssignmentName"),
        "locationName": _pick(primary_asg, "LocationName", "LocationCode"),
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
        "assignmentStatus": _pick(assignment, "AssignmentStatusType", "AssignmentStatusTypeCode"),
        "departmentName": assignment.get("DepartmentName"),
        "jobName": _pick(assignment, "JobName", "JobCode", "AssignmentName"),
        "locationName": _pick(assignment, "LocationName", "LocationCode"),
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
        "absenceEntryId": _pick(item, "PersonAbsenceEntryId", "personAbsenceEntryId", "absenceCaseId"),
        "employeeNumber": _pick(item, "PersonNumber", "personNumber"),
        "absenceType": _pick(item, "AbsenceType", "absenceType", "absenceTypeId"),
        "startDate": _pick(item, "StartDate", "startDate"),
        "endDate": _pick(item, "EndDate", "endDate"),
        "durationDays": _pick(item, "DurationDays", "duration"),
        "absenceStatus": _pick(item, "AbsenceStatusCd", "absenceStatusCd"),
        "approvalStatus": _pick(item, "ApprovalStatusCd", "approvalStatusCd"),
        "comments": _pick(item, "Comments", "comments"),
        "idempotencyKey": _pick(item, "IdempotencyKey", "idempotencyKey"),
    }


def map_balance(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "planName": _pick(item, "PlanName", "planName", "assignmentName", "planTypeCode"),
        "absenceType": _pick(item, "AbsenceType", "planTypeCode"),
        "accruedDays": _pick(item, "AccruedDays", "ceilingAmount"),
        "usedDays": item.get("UsedDays"),
        "remainingDays": _pick(item, "RemainingDays", "balanceAsOfBalanceCalculationDate"),
        "asOfDate": _pick(item, "AsOfDate", "balanceCalculationDate"),
        "unit": item.get("planUnitOfMeasure"),
    }


def map_goal(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "goalId": item.get("GoalId"),
        "goalName": item.get("GoalName"),
        "description": item.get("Description"),
        "goalStatus": _pick(item, "GoalStatus", "StatusMeaning", "Status"),
        "percentComplete": item.get("PercentComplete"),
        "targetCompletionDate": item.get("TargetCompletionDate"),
        "reviewPeriod": _pick(item, "ReviewPeriod", "ReviewPeriodId"),
    }


def map_learning(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "learningRecordId": _pick(item, "LearnerLearningRecordId", "assignmentRecordId"),
        "courseNumber": _pick(item, "CourseNumber", "assignmentRecordNumber"),
        "courseTitle": _pick(item, "CourseTitle", "assignmentTypeMeaning"),
        "assignmentType": _pick(item, "AssignmentType", "assignmentTypeMeaning", "assignmentType"),
        "completionStatus": _pick(item, "CompletionStatus", "assignmentStatusMeaning", "assignmentStatus"),
        "dueDate": _pick(item, "DueDate", "assignmentDueDate"),
        "completedDate": _pick(item, "CompletedDate", "assignmentLastModifiedDate"),
    }


def map_document(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "documentRecordId": item.get("DocumentsOfRecordId"),
        "documentCode": item.get("DocumentCode"),
        "documentType": item.get("DocumentType"),
        "documentName": item.get("DocumentName"),
        "country": _pick(item, "Country", "LegislationCode"),
        "issuedDate": _pick(item, "IssuedDate", "DateFrom"),
        "expirationDate": _pick(item, "ExpirationDate", "DateTo"),
        "status": _pick(item, "Status", "Publish"),
    }
