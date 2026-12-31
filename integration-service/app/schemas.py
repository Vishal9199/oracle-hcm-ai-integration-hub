"""Pydantic request/response contracts for Integration Service (also exportable as OpenAPI for OIC)."""

from pydantic import BaseModel, Field


class EmployeeLookupRequest(BaseModel):
    personNumber: str = Field(..., min_length=1, max_length=30, examples=["100100"])
    effectiveDate: str | None = Field(
        default=None, pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2027-01-15"]
    )


class LeaveRequestInput(BaseModel):
    personNumber: str = Field(..., min_length=1, max_length=30, examples=["100100"])
    absenceType: str = Field(..., examples=["Annual Leave"])
    startDate: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2027-01-05"])
    endDate: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2027-01-06"])
    comments: str | None = Field(default=None, max_length=500)
    confirmed: bool = Field(
        default=False,
        description="Explicit human confirmation required before submitting write transaction to HCM.",
    )
    idempotencyKey: str | None = Field(default=None, max_length=120)


class WithdrawAbsenceRequest(BaseModel):
    personNumber: str = Field(..., min_length=1, max_length=30, examples=["100100"])
    comments: str | None = Field(default=None, max_length=500)
