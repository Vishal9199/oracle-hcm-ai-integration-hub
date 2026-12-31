"""Flagship AgentFabric End-to-End Demo: 'Prepare everything needed for Rahul's onboarding.'

Demonstrates:
1. Multi-system planning (Oracle HCM + ServiceNow)
2. Dry-run simulation (risk, policy, approvals, side effects)
3. Governed read execution (Oracle HCM)
4. Approval gate -> human approval -> write execution (ServiceNow)
5. Verification & tamper-aware SHA-256 Audit Report
"""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentfabric.api.main import run_rahul_onboarding_demo


async def main() -> None:
    report = await run_rahul_onboarding_demo()
    print(f"=== {report['demo']} ===")
    print(f"Correlation ID   : {report['correlation_id']}")
    print(f"Systems Involved : {report['plan']['systems_involved']}")
    print(f"Plan Risk        : {report['plan']['estimated_risk']}")
    print(f"Simulated Steps  : {len(report['simulation']['step_evaluations'])} (executed={report['simulation']['executed']})")
    print(f"Audit Integrity  : {'VERIFIED' if report['audit_integrity_ok'] else 'BROKEN'} ({report['audit_events_count']} chained events)")
    print("\nExecution Trace:")
    for step in report["executions"]:
        print(f"  - [{step['status']}] policy={step['policy_effect']} risk={step['risk_level']} tx={step['transaction_id']}")


if __name__ == "__main__":
    asyncio.run(main())
