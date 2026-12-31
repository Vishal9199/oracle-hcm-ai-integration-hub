"""Customer-specific FDE profile loader (zero-code tenant customization).

Allows Forward Deployed Engineers to adapt absence type mappings, default POST
fields/DFFs, and allowed leave types per customer pod via JSON config instead of
editing Python orchestration logic.
"""

import json
from pathlib import Path
from typing import Any
from app.config import settings

DEFAULT_PROFILE: dict[str, Any] = {
    "customerName": "default-enterprise",
    "allowedAbsenceTypes": ["Annual Leave", "Sick Leave", "Casual Leave", "Unpaid Leave"],
    "absenceTypeMap": {
        "Annual Leave": "Annual Leave",
        "Vacation": "Annual Leave",
        "Sick Leave": "Sick Leave",
        "Casual Leave": "Casual Leave",
        "Unpaid Leave": "Unpaid Leave",
    },
    "oracleAbsenceDefaults": {
        "absenceEntryBasicFlag": False,
        "absenceStatusCd": "SUBMITTED",
    },
}


def load_customer_profile() -> dict[str, Any]:
    path_str = settings.customer_profile_path
    if not path_str:
        return dict(DEFAULT_PROFILE)
    path = Path(path_str)
    if not path.exists():
        return dict(DEFAULT_PROFILE)
    data = json.loads(path.read_text(encoding="utf-8"))
    merged = dict(DEFAULT_PROFILE)
    merged.update(data)
    return merged
