"""Deterministic seed generator for the offline Mock Oracle HCM API.

Creates 120 worker records (to demonstrate multi-page pagination), including:
- 100001 : HR Admin (global data access in demo RBAC)
- 100010 : Manager of 100100..100104
- 100100 : Primary demo employee with DATE-EFFECTIVE department transfer:
           2025-01-01 .. 2026-12-31 -> Finance (Financial Systems Analyst)
           2027-01-01 .. 4712-12-31 -> IT (Senior HCM Integration Analyst)
"""

from datetime import datetime, timezone
from app.db import get_conn, init_db

NOW_ISO = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

DEPARTMENTS = ["Finance", "IT", "Human Resources", "Operations", "Engineering", "Sales"]
JOBS = [
    "Integration Consultant",
    "HCM Functional Analyst",
    "Software Engineer",
    "Financial Analyst",
    "HR Specialist",
    "Operations Lead",
]
LOCATIONS = ["Bengaluru", "Hyderabad", "Pune", "London", "Austin"]
BUSINESS_UNITS = ["India BU", "EMEA BU", "North America BU"]


def seed_database(force: bool = False) -> int:
    """Seeds 120 workers with realistic HCM child records. Idempotent unless force=True."""
    init_db()
    with get_conn() as conn:
        existing = conn.execute("SELECT COUNT(*) FROM workers").fetchone()[0]
        if existing > 0 and not force:
            return int(existing)

        if force:
            for table in [
                "idempotency_store",
                "document_records",
                "learning_records",
                "goals",
                "absences",
                "leave_balances",
                "assignments",
                "work_relationships",
                "workers",
            ]:
                conn.execute(f"DELETE FROM {table}")

        # Core persona workers
        core_workers = [
            (30000000100001, "100001", "Meera", "Kulkarni", "Meera Kulkarni", "meera.kulkarni@enterprise.example", "1986-04-12", "IN", "2018-03-01"),
            (30000000100010, "100010", "Priya", "Nair", "Priya Nair", "priya.nair@enterprise.example", "1988-09-19", "IN", "2019-06-15"),
            (30000000100100, "100100", "Aarav", "Sharma", "Aarav Sharma", "aarav.sharma@enterprise.example", "1994-11-05", "IN", "2025-01-01"),
        ]

        first_names = ["Rohan", "Ananya", "Vikram", "Kavya", "Siddharth", "Neha", "Arjun", "Divya", "Karan", "Sneha"]
        last_names = ["Patel", "Reddy", "Iyer", "Verma", "Menon", "Gupta", "Joshi", "Rao", "Das", "Singh"]

        all_workers = list(core_workers)
        for i in range(1, 118):  # 3 core + 117 = 120 total workers
            num = 100100 + i
            pid = 30000000000000 + num
            fn = first_names[i % len(first_names)]
            ln = last_names[(i // len(first_names)) % len(last_names)]
            display = f"{fn} {ln}"
            email = f"{fn.lower()}.{ln.lower()}.{num}@enterprise.example"
            country = "IN" if i % 5 != 0 else ("GB" if i % 10 == 0 else "US")
            hire_year = 2020 + (i % 6)
            hire_date = f"{hire_year}-{(i % 12) + 1:02d}-{(i % 27) + 1:02d}"
            all_workers.append((pid, str(num), fn, ln, display, email, "1992-05-14", country, hire_date))

        conn.executemany(
            """
            INSERT INTO workers (
                person_id, person_number, first_name, last_name, display_name,
                work_email, date_of_birth, country, hire_date, last_update_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(*w, NOW_ISO) for w in all_workers],
        )

        # Work relationships
        wr_rows = []
        for idx, w in enumerate(all_workers, start=1):
            pid = w[0]
            pos_id = 40000000000000 + idx
            wr_rows.append((pos_id, pid, "Acme Global Technologies Pvt Ltd", "Employee", w[8], None, 1))
        conn.executemany(
            """
            INSERT INTO work_relationships (
                period_of_service_id, person_id, legal_employer_name, worker_type,
                start_date, termination_date, primary_flag
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            wr_rows,
        )

        # Assignments (date-effective)
        for idx, w in enumerate(all_workers, start=1):
            pid, pnum = w[0], w[1]
            pos_id = 40000000000000 + idx
            asg_id = 50000000000000 + idx
            asg_num = f"E{pnum}"

            if pnum == "100001":
                conn.execute(
                    """
                    INSERT INTO assignments (
                        assignment_id, assignment_number, person_id, period_of_service_id,
                        effective_start_date, effective_end_date, assignment_status_type,
                        department_name, job_name, location_name, business_unit_name,
                        manager_person_id, manager_person_number, manager_name,
                        primary_assignment_flag, action_code, last_update_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asg_id, asg_num, pid, pos_id,
                        "2018-03-01", "4712-12-31", "ACTIVE",
                        "Human Resources", "VP HR Systems", "Bengaluru", "India BU",
                        None, None, None, 1, "HIRE", NOW_ISO,
                    ),
                )
            elif pnum == "100010":
                conn.execute(
                    """
                    INSERT INTO assignments (
                        assignment_id, assignment_number, person_id, period_of_service_id,
                        effective_start_date, effective_end_date, assignment_status_type,
                        department_name, job_name, location_name, business_unit_name,
                        manager_person_id, manager_person_number, manager_name,
                        primary_assignment_flag, action_code, last_update_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asg_id, asg_num, pid, pos_id,
                        "2019-06-15", "4712-12-31", "ACTIVE",
                        "IT", "Director of Enterprise Integrations", "Bengaluru", "India BU",
                        30000000100001, "100001", "Meera Kulkarni", 1, "HIRE", NOW_ISO,
                    ),
                )
            elif pnum == "100100":
                # DATE-EFFECTIVE EXAMPLE:
                # 2025-01-01 to 2026-12-31 -> Finance
                conn.execute(
                    """
                    INSERT INTO assignments (
                        assignment_id, assignment_number, person_id, period_of_service_id,
                        effective_start_date, effective_end_date, assignment_status_type,
                        department_name, job_name, location_name, business_unit_name,
                        manager_person_id, manager_person_number, manager_name,
                        primary_assignment_flag, action_code, last_update_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asg_id, asg_num, pid, pos_id,
                        "2025-01-01", "2026-12-31", "ACTIVE",
                        "Finance", "Financial Systems Analyst", "Bengaluru", "India BU",
                        30000000100010, "100010", "Priya Nair", 1, "HIRE", NOW_ISO,
                    ),
                )
                # 2027-01-01 to 4712-12-31 -> IT (Transfer)
                conn.execute(
                    """
                    INSERT INTO assignments (
                        assignment_id, assignment_number, person_id, period_of_service_id,
                        effective_start_date, effective_end_date, assignment_status_type,
                        department_name, job_name, location_name, business_unit_name,
                        manager_person_id, manager_person_number, manager_name,
                        primary_assignment_flag, action_code, last_update_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asg_id, asg_num, pid, pos_id,
                        "2027-01-01", "4712-12-31", "ACTIVE",
                        "IT", "Senior HCM Integration Analyst", "Bengaluru", "India BU",
                        30000000100010, "100010", "Priya Nair", 1, "TRANSFER", NOW_ISO,
                    ),
                )
            else:
                dept = DEPARTMENTS[idx % len(DEPARTMENTS)]
                job = JOBS[idx % len(JOBS)]
                loc = LOCATIONS[idx % len(LOCATIONS)]
                bu = BUSINESS_UNITS[idx % len(BUSINESS_UNITS)]
                mgr_pid = 30000000100010 if int(pnum) <= 100104 else 30000000100001
                mgr_pnum = "100010" if int(pnum) <= 100104 else "100001"
                mgr_name = "Priya Nair" if int(pnum) <= 100104 else "Meera Kulkarni"
                conn.execute(
                    """
                    INSERT INTO assignments (
                        assignment_id, assignment_number, person_id, period_of_service_id,
                        effective_start_date, effective_end_date, assignment_status_type,
                        department_name, job_name, location_name, business_unit_name,
                        manager_person_id, manager_person_number, manager_name,
                        primary_assignment_flag, action_code, last_update_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asg_id, asg_num, pid, pos_id,
                        w[8], "4712-12-31", "ACTIVE",
                        dept, job, loc, bu,
                        mgr_pid, mgr_pnum, mgr_name, 1, "HIRE", NOW_ISO,
                    ),
                )

        # Leave balances for core + first 10 employees
        for w in all_workers[:13]:
            pid, pnum = w[0], w[1]
            balances = [
                (pid, pnum, "Annual Leave Plan", "Annual Leave", 20.0, 4.0, 16.0, "2026-12-31"),
                (pid, pnum, "Sick Leave Plan", "Sick Leave", 12.0, 2.0, 10.0, "2026-12-31"),
                (pid, pnum, "Casual Leave Plan", "Casual Leave", 8.0, 1.0, 7.0, "2026-12-31"),
            ]
            conn.executemany(
                """
                INSERT INTO leave_balances (
                    person_id, person_number, plan_name, absence_type,
                    accrued_days, used_days, remaining_days, as_of_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                balances,
            )

        # Historical absences for 100100 & 100101
        conn.executemany(
            """
            INSERT INTO absences (
                person_id, person_number, absence_type, start_date, end_date,
                duration_days, absence_status_cd, approval_status_cd, comments,
                correlation_id, idempotency_key, creation_date, last_update_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (30000000100100, "100100", "Annual Leave", "2026-08-10", "2026-08-11", 2.0, "SUBMITTED", "APPROVED", "Family trip", "seed-corr-001", "SEED-100100-20260810-20260811", NOW_ISO, NOW_ISO),
                (30000000100100, "100100", "Sick Leave", "2026-10-02", "2026-10-02", 1.0, "SUBMITTED", "APPROVED", "Medical appointment", "seed-corr-002", "SEED-100100-20261002-20261002", NOW_ISO, NOW_ISO),
                (30000000100010, "100010", "Annual Leave", "2026-09-14", "2026-09-16", 3.0, "SUBMITTED", "APPROVED", "Planned vacation", "seed-corr-003", "SEED-100010-20260914-20260916", NOW_ISO, NOW_ISO),
            ],
        )

        # Goals for core users
        conn.executemany(
            """
            INSERT INTO goals (
                person_id, person_number, goal_name, description, goal_status,
                percent_complete, target_completion_date, review_period, last_update_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (30000000100100, "100100", "Build MCP-enabled HCM Integration", "Deliver OIC-aligned REST orchestration and semantic MCP tools for employee self-service.", "IN_PROGRESS", 75, "2027-03-31", "FY2027", NOW_ISO),
                (30000000100100, "100100", "Oracle HCM REST API Certification", "Complete Fusion HCM REST security, OAuth 2.0, and HDL/REST best practices certification.", "IN_PROGRESS", 50, "2027-06-30", "FY2027", NOW_ISO),
                (30000000100100, "100100", "Zero Duplicate Leave Transactions", "Enforce Idempotency-Key and reconciliation across absence integrations.", "COMPLETED", 100, "2026-12-15", "FY2026", NOW_ISO),
                (30000000100010, "100010", "Modernize Enterprise HR Integrations", "Transition point-to-point scripts to governed OIC integrations.", "IN_PROGRESS", 65, "2027-09-30", "FY2027", NOW_ISO),
            ],
        )

        # Learner Learning Records
        conn.executemany(
            """
            INSERT INTO learning_records (
                person_id, person_number, course_number, course_title, assignment_type,
                completion_status, due_date, completed_date, last_update_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (30000000100100, "100100", "OIC-GEN3-201", "Oracle Integration 3 Advanced Orchestration", "REQUIRED", "IN_PROGRESS", "2027-02-28", None, NOW_ISO),
                (30000000100100, "100100", "HCM-REST-101", "Oracle Fusion HCM REST APIs & Security", "REQUIRED", "COMPLETED", "2026-11-30", "2026-11-18", NOW_ISO),
                (30000000100100, "100100", "SEC-OAUTH-110", "OAuth 2.0 & Data Privacy for AI Agents", "RECOMMENDED", "NOT_STARTED", "2027-04-30", None, NOW_ISO),
                (30000000100010, "100010", "LEAD-301", "Leading Enterprise Integration Teams", "REQUIRED", "COMPLETED", "2026-10-15", "2026-10-10", NOW_ISO),
            ],
        )

        # Document Records
        conn.executemany(
            """
            INSERT INTO document_records (
                person_id, person_number, document_code, document_type, document_name,
                country, issued_date, expiration_date, status, last_update_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (30000000100100, "100100", "DOC-EMP-LETTER-100100", "Employment Letter", "Offer and Employment Confirmation", "IN", "2025-01-01", None, "VERIFIED", NOW_ISO),
                (30000000100100, "100100", "DOC-TRANSFER-100100", "Transfer Letter", "Finance to IT Department Transfer Notice", "IN", "2026-12-10", None, "APPROVED", NOW_ISO),
                (30000000100100, "100100", "DOC-CERT-100100", "Certification", "Oracle Cloud Infrastructure Foundations", "IN", "2026-06-20", "2028-06-20", "VERIFIED", NOW_ISO),
                (30000000100010, "100010", "DOC-EMP-LETTER-100010", "Employment Letter", "Director Appointment Letter", "IN", "2019-06-15", None, "VERIFIED", NOW_ISO),
            ],
        )

        return len(all_workers)
