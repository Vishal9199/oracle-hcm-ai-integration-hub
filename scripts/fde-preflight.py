"""Forward Deployed Engineer (FDE) Pre-Flight Readiness Doctor.

Run before any customer demo, SIT cycle, or production rollout:
    python scripts/fde-preflight.py
    python scripts/fde-preflight.py --check-live
"""

import argparse
import asyncio
import json
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integration-service"))

from app.config import settings


def _check_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) != 0


def _report(status: str, check: str, detail: str) -> None:
    print(f"  [{status:4}] {check:<34} {detail}")


def _check_packages() -> int:
    fails = 0
    for mod in ("fastapi", "uvicorn", "pydantic", "pydantic_settings", "httpx", "jwt", "mcp", "pytest"):
        try:
            __import__(mod)
            _report("PASS", f"pkg:{mod}", "installed")
        except ImportError:
            _report("FAIL", f"pkg:{mod}", "MISSING — install requirements.txt")
            fails += 1
    return fails


def _check_env_hygiene() -> tuple[int, int]:
    fails = warns = 0
    env_path = ROOT / ".env"
    if not env_path.exists():
        _report("WARN", ".env file", "missing (copy .env.example to .env)")
        warns += 1
    else:
        _report("PASS", ".env file", "present")
        # Confirm gitignored
        res = subprocess.run(
            ["git", "check-ignore", ".env"], cwd=ROOT, capture_output=True, text=True
        )
        if res.returncode == 0:
            _report("PASS", ".env gitignore protection", "ignored by Git")
        else:
            _report("FAIL", ".env gitignore protection", "NOT IGNORED — risk of leaking secrets!")
            fails += 1

    if settings.hcm_mode == "oracle":
        if "YOUR-POD-HOSTNAME" in settings.oracle_hcm_base_url:
            _report("FAIL", "ORACLE_HCM_BASE_URL", "still using placeholder")
            fails += 1
        else:
            _report("PASS", "ORACLE_HCM_BASE_URL", settings.oracle_hcm_base_url)
        if settings.oracle_auth_mode == "basic":
            _report("WARN", "ORACLE_AUTH_MODE", "basic (dev/non-prod only; prefer oauth_jwt_assertion in prod)")
            warns += 1
        else:
            _report("PASS", "ORACLE_AUTH_MODE", settings.oracle_auth_mode)
    else:
        _report("PASS", "HCM_MODE", "mock (offline dev/SIT mode)")

    if settings.environment == "prod" and "dev-local-only" in settings.app_jwt_secret:
        _report("FAIL", "APP_JWT_SECRET (prod)", "using default dev secret in prod!")
        fails += 1
    else:
        _report("PASS", "APP_JWT_SECRET", f"configured (len={len(settings.app_jwt_secret)})")
    return fails, warns


def _check_customer_profile() -> tuple[int, int]:
    target = Path(settings.customer_profile_path) if settings.customer_profile_path else (ROOT / "config" / "customer-profile.example.json")
    if not target.exists():
        _report("WARN", "customer profile", f"not found: {target}")
        return 0, 1
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        assert "allowedAbsenceTypes" in data and "absenceTypeMap" in data
        _report("PASS", "customer profile JSON", f"valid ({data.get('customerName', 'unnamed')})")
        return 0, 0
    except Exception as exc:
        _report("FAIL", "customer profile JSON", f"invalid: {exc}")
        return 1, 0


async def _check_live_oracle() -> int:
    import httpx
    from app.oauth_client import auth_provider

    if settings.hcm_mode != "oracle":
        _report("WARN", "live oracle probe", "skipped (HCM_MODE != oracle)")
        return 0
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            auth = await auth_provider.get_auth_headers(client, "fde-preflight")
            r = await client.get(
                f"{settings.active_hcm_root}/workers/describe",
                headers={**auth, "REST-Framework-Version": settings.oracle_hcm_rest_framework_version},
            )
            if r.status_code == 200:
                _report("PASS", "live Fusion /workers/describe", "HTTP 200 OK")
                return 0
            _report("FAIL", "live Fusion /workers/describe", f"HTTP {r.status_code}")
            return 1
    except Exception as exc:
        _report("FAIL", "live Fusion /workers/describe", str(exc))
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="FDE Pre-Flight Readiness Doctor")
    parser.add_argument("--check-live", action="store_true", help="Also probe live Oracle Fusion /workers/describe")
    args = parser.parse_args()

    print("=== Oracle HCM AI Integration Hub — FDE Pre-Flight Doctor ===")
    fails = warns = 0

    py_ok = sys.version_info >= (3, 12)
    _report("PASS" if py_ok else "FAIL", "Python >= 3.12", sys.version.split()[0])
    if not py_ok:
        fails += 1

    fails += _check_packages()
    f, w = _check_env_hygiene()
    fails += f
    warns += w
    f, w = _check_customer_profile()
    fails += f
    warns += w

    for name, port in [("mock-hcm-api", 8001), ("integration-service", 8002), ("mcp-server", 8003), ("demo-ui", 8004)]:
        free = _check_port_free(port)
        _report("PASS" if free else "WARN", f"port:{port} ({name})", "free" if free else "in use (already running?)")
        if not free:
            warns += 1

    if args.check_live:
        fails += asyncio.run(_check_live_oracle())

    print(f"\nSummary: {fails} FAIL, {warns} WARN")
    if fails > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
