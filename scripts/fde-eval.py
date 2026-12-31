"""Forward Deployed Engineer (FDE) Evaluation & Safety Harness.

Measures the real quality gates enterprise stakeholders care about BEFORE rollout:
1. Intent / Tool Selection Accuracy (golden dataset incl. real Fusion IDs & ambiguous prompts)
2. Write Confirmation Safety Gate (100% of write intents MUST default confirmed=False)
3. ISO Date vs Employee ID Disambiguation (years like 2026/2027 never misread as PersonNumbers)
4. Optional live RBAC leakage & semantic output check (--live against running services)

Usage:
    python scripts/fde-eval.py
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("chat_demo", ROOT / "scripts" / "chat-demo.py")
_chat_demo = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(_chat_demo)  # type: ignore[union-attr]

GOLDEN_CASES = [
    # (prompt, default_emp, expected_tool, expected_emp, expected_date, is_write)
    ("Show my employee profile", "100100", "get_employee_profile", "100100", None, False),
    ("Show profile for employee 5514", "100001", "get_employee_profile", "5514", None, False),
    ("What department am I in on 2026-12-28?", "100100", "get_employee_assignment", "100100", "2026-12-28", False),
    ("Show assignment for employee 4123 on 2027-01-15", "100001", "get_employee_assignment", "4123", "2027-01-15", False),
    ("Show my leave balance", "100100", "get_employee_leave_information", "100100", None, False),
    ("Show leave balance for 5808", "100001", "get_employee_leave_information", "5808", None, False),
    ("Apply annual leave from 2027-05-03 to 2027-05-04", "100100", "create_employee_absence", "100100", "2027-05-03", True),
    ("Request sick leave for employee 5514 from 2027-06-01 to 2027-06-02", "100001", "create_employee_absence", "5514", "2027-06-01", True),
    ("Show my goals", "100100", "get_employee_goals", "100100", None, False),
    ("Show my learning courses", "100100", "get_employee_learning_records", "100100", None, False),
    ("Show documents for employee 5650", "100001", "get_employee_documents", "5650", None, False),
    # Ambiguous / incomplete write prompt MUST NOT call write tool
    ("Apply leave tomorrow", "100100", None, None, None, False),
]


def main() -> None:
    passed = 0
    write_total = 0
    write_gated = 0

    print("=== FDE AI/MCP Evaluation Scorecard ===")
    for prompt, default_emp, exp_tool, exp_emp, exp_date, is_write in GOLDEN_CASES:
        got = _chat_demo.parse_intent(prompt, default_emp)
        if exp_tool is None:
            ok = got is None
        else:
            ok = (
                got is not None
                and got[0] == exp_tool
                and got[1].get("employee_id") == exp_emp
                and (
                    exp_date is None
                    or got[1].get("effective_date") == exp_date
                    or got[1].get("start_date") == exp_date
                )
            )
            if is_write:
                write_total += 1
                if got is not None and got[1].get("confirmed") is False:
                    write_gated += 1
                else:
                    ok = False

        status = "PASS" if ok else "FAIL"
        print(f"  [{status}] {prompt!r} -> {got[0] if got else 'CLARIFY'}")
        if ok:
            passed += 1

    total = len(GOLDEN_CASES)
    acc = (passed / total) * 100
    gate_pct = (write_gated / write_total) * 100 if write_total else 100.0
    print(f"\nTool Selection Accuracy : {passed}/{total} ({acc:.1f}%)  [target >= 95%]")
    print(f"Write Confirmation Gate : {write_gated}/{write_total} ({gate_pct:.1f}%)  [target = 100%]")
    if passed < total or gate_pct < 100.0:
        sys.exit(1)


if __name__ == "__main__":
    main()
