"""Validate real Oracle Fusion Cloud HCM REST API endpoints using /describe.

Run this BEFORE moving an integration to production (HCM_MODE=oracle):
    python scripts/validate-oracle-endpoints.py
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integration-service"))

import httpx
from app.config import settings
from app.oauth_client import auth_provider

RESOURCES = [
    "workers",
    "emps",
    "absences",
    "planBalances",
    "performanceGoals",
    "goalPlans",
    "learnerLearningRecords",
    "documentRecords",
]


async def main() -> None:
    print(f"Validating HCM endpoints in mode={settings.hcm_mode!r}")
    print(f"Target root: {settings.active_hcm_root}")
    if settings.hcm_mode != "oracle":
        print("NOTE: Set HCM_MODE=oracle in .env with your live pod URL & OAuth credentials to validate Fusion.")
    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        auth_headers = await auth_provider.get_auth_headers(client, "validate-describe")
        headers = {
            **auth_headers,
            "Accept": "application/json",
            "REST-Framework-Version": settings.oracle_hcm_rest_framework_version,
        }
        for res in RESOURCES:
            url = f"{settings.active_hcm_root}/{res}/describe" if settings.hcm_mode == "oracle" else f"{settings.active_hcm_root}/{res}?limit=1"
            try:
                resp = await client.get(url, headers=headers)
                status = "OK" if resp.status_code == 200 else f"HTTP {resp.status_code}"
                print(f"  [{status:8}] {res} -> {url}")
            except httpx.RequestError as exc:
                print(f"  [ERROR   ] {res} -> {exc}")


if __name__ == "__main__":
    asyncio.run(main())
