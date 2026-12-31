"""Strict Pydantic schemas for MCP tool inputs and structured outputs."""

from pydantic import BaseModel, Field


class EmployeeQueryInput(BaseModel):
    employee_id: str = Field(
        ...,
        min_length=1,
        max_length=30,
        description="Employee PersonNumber (e.g. '100100'). Authorized server-side against caller context.",
    )
    effective_date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="Optional ISO date (YYYY-MM-DD) for date-effective HCM lookup.",
    )


class CreateAbsenceInput(BaseModel):
    employee_id: str = Field(..., min_length=1, max_length=30, description="Employee PersonNumber")
    leave_type: str = Field(
        ...,
        description="Absence type: 'Annual Leave', 'Sick Leave', 'Casual Leave', or 'Unpaid Leave'.",
    )
    start_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="Start date (YYYY-MM-DD)")
    end_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="End date (YYYY-MM-DD)")
    comments: str | None = Field(default=None, max_length=500, description="Optional leave comments")
    confirmed: bool = Field(
        default=False,
        description=(
            "Set to false first to preview and request explicit user confirmation. "
            "Set to true ONLY after the user confirms submission."
        ),
    )
    idempotency_key: str | None = Field(
        default=None,
        max_length=120,
        description="Optional idempotency key to guarantee duplicate-safe submission.",
    )
