"""Pydantic models mirroring Oracle Fusion HCM REST API field naming conventions.

NOTE: Behaviorally representative subset — NOT a complete Oracle Fusion schema.
"""

from typing import Any
from pydantic import BaseModel, Field


class CollectionResponse(BaseModel):
    items: list[dict[str, Any]]
    count: int
    hasMore: bool
    limit: int
    offset: int
    links: list[dict[str, str]] = Field(default_factory=list)


class WorkerPatchRequest(BaseModel):
    DisplayName: str | None = None
    WorkEmail: str | None = None
    Country: str | None = None


class AssignmentPatchRequest(BaseModel):
    DepartmentName: str | None = None
    JobName: str | None = None
    LocationName: str | None = None
    AssignmentStatusType: str | None = None
    EffectiveStartDate: str | None = None


class AbsenceCreateRequest(BaseModel):
    PersonId: int | None = None
    PersonNumber: str | None = None
    AbsenceType: str
    StartDate: str
    EndDate: str
    Comments: str | None = None


class AbsencePatchRequest(BaseModel):
    AbsenceStatusCd: str | None = None
    Comments: str | None = None


class FailureModeRequest(BaseModel):
    mode: str
    count: int | None = Field(default=None, ge=1)
    delaySeconds: float | None = Field(default=None, gt=0, le=60)


class DemoTokenRequest(BaseModel):
    personNumber: str = "100100"
    ttlSeconds: int | None = Field(default=None, ge=1, le=86400)
