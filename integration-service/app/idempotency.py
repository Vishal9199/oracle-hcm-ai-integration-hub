"""Idempotency key helpers protecting write transactions (e.g. leave requests)."""


def build_leave_idempotency_key(
    person_number: str, start_date: str, end_date: str
) -> str:
    s = start_date.replace("-", "")
    e = end_date.replace("-", "")
    return f"LEAVE-{person_number}-{s}-{e}"
