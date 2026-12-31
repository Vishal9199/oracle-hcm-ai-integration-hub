"""SQLite database helper and schema definition for the offline Mock HCM API.

Models core Oracle Fusion HCM relationships:
  Person/Worker -> Work Relationship -> Assignment (date-effective)
  Plus: Absences, Leave Balances, Goals, Learning Records, Document Records, Idempotency Keys
"""

import sqlite3
from contextlib import contextmanager
from typing import Iterator
from app.config import settings

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS workers (
    person_id INTEGER PRIMARY KEY,
    person_number TEXT UNIQUE NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    display_name TEXT NOT NULL,
    work_email TEXT NOT NULL,
    date_of_birth TEXT NOT NULL,
    country TEXT NOT NULL,
    hire_date TEXT NOT NULL,
    last_update_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS work_relationships (
    period_of_service_id INTEGER PRIMARY KEY,
    person_id INTEGER NOT NULL,
    legal_employer_name TEXT NOT NULL,
    worker_type TEXT NOT NULL,
    start_date TEXT NOT NULL,
    termination_date TEXT,
    primary_flag INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (person_id) REFERENCES workers(person_id)
);

-- Date-effective table: every row has [effective_start_date, effective_end_date]
-- End-of-time convention matches Oracle Fusion HCM: 4712-12-31
CREATE TABLE IF NOT EXISTS assignments (
    assignment_row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_id INTEGER NOT NULL,
    assignment_number TEXT NOT NULL,
    person_id INTEGER NOT NULL,
    period_of_service_id INTEGER NOT NULL,
    effective_start_date TEXT NOT NULL,
    effective_end_date TEXT NOT NULL,
    assignment_status_type TEXT NOT NULL,
    department_name TEXT NOT NULL,
    job_name TEXT NOT NULL,
    location_name TEXT NOT NULL,
    business_unit_name TEXT NOT NULL,
    manager_person_id INTEGER,
    manager_person_number TEXT,
    manager_name TEXT,
    primary_assignment_flag INTEGER NOT NULL DEFAULT 1,
    action_code TEXT NOT NULL,
    last_update_date TEXT NOT NULL,
    FOREIGN KEY (person_id) REFERENCES workers(person_id),
    FOREIGN KEY (period_of_service_id) REFERENCES work_relationships(period_of_service_id)
);

CREATE INDEX IF NOT EXISTS idx_assignments_person_dates
    ON assignments(person_id, effective_start_date, effective_end_date);

CREATE TABLE IF NOT EXISTS leave_balances (
    balance_id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    person_number TEXT NOT NULL,
    plan_name TEXT NOT NULL,
    absence_type TEXT NOT NULL,
    accrued_days REAL NOT NULL,
    used_days REAL NOT NULL,
    remaining_days REAL NOT NULL,
    as_of_date TEXT NOT NULL,
    UNIQUE(person_id, absence_type),
    FOREIGN KEY (person_id) REFERENCES workers(person_id)
);

CREATE TABLE IF NOT EXISTS absences (
    person_absence_entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    person_number TEXT NOT NULL,
    absence_type TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    duration_days REAL NOT NULL,
    absence_status_cd TEXT NOT NULL,
    approval_status_cd TEXT NOT NULL,
    comments TEXT,
    correlation_id TEXT,
    idempotency_key TEXT UNIQUE,
    creation_date TEXT NOT NULL,
    last_update_date TEXT NOT NULL,
    FOREIGN KEY (person_id) REFERENCES workers(person_id)
);

CREATE TABLE IF NOT EXISTS goals (
    goal_id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    person_number TEXT NOT NULL,
    goal_name TEXT NOT NULL,
    description TEXT NOT NULL,
    goal_status TEXT NOT NULL,
    percent_complete INTEGER NOT NULL,
    target_completion_date TEXT NOT NULL,
    review_period TEXT NOT NULL,
    last_update_date TEXT NOT NULL,
    FOREIGN KEY (person_id) REFERENCES workers(person_id)
);

CREATE TABLE IF NOT EXISTS learning_records (
    learner_learning_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    person_number TEXT NOT NULL,
    course_number TEXT NOT NULL,
    course_title TEXT NOT NULL,
    assignment_type TEXT NOT NULL,
    completion_status TEXT NOT NULL,
    due_date TEXT,
    completed_date TEXT,
    last_update_date TEXT NOT NULL,
    FOREIGN KEY (person_id) REFERENCES workers(person_id)
);

CREATE TABLE IF NOT EXISTS document_records (
    documents_of_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    person_number TEXT NOT NULL,
    document_code TEXT NOT NULL,
    document_type TEXT NOT NULL,
    document_name TEXT NOT NULL,
    country TEXT NOT NULL,
    issued_date TEXT NOT NULL,
    expiration_date TEXT,
    status TEXT NOT NULL,
    last_update_date TEXT NOT NULL,
    FOREIGN KEY (person_id) REFERENCES workers(person_id)
);

CREATE TABLE IF NOT EXISTS idempotency_store (
    idempotency_key TEXT PRIMARY KEY,
    request_fingerprint TEXT NOT NULL,
    response_status INTEGER NOT NULL,
    response_body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def init_db() -> None:
    db_file = settings.db_file
    with sqlite3.connect(db_file) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(settings.db_file, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
