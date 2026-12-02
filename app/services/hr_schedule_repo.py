"""Read-only access to HR work schedules (hr_db) using plain SQL.

Replaces the former Django ORM import so that the reports service no longer
depends on the django_hr code. Connection settings come from the HR_DB_*
environment variables.
"""
import logging
import os
from contextlib import closing
from datetime import date
from types import SimpleNamespace
from typing import Dict, Iterable, List

import psycopg2
import psycopg2.extras

logger = logging.getLogger(__name__)


def _connect():
    return psycopg2.connect(
        host=os.environ.get("HR_DB_HOST", "localhost"),
        port=int(os.environ.get("HR_DB_PORT", "5432")),
        dbname=os.environ.get("HR_DB_NAME", "hr_db"),
        user=os.environ.get("HR_DB_USER", "user"),
        password=os.environ.get("HR_DB_PASSWORD", ""),
        connect_timeout=5,
        sslmode=os.environ.get("HR_DB_SSLMODE", "prefer"),
    )


def fetch_active_schedules(on_date: date) -> List[SimpleNamespace]:
    """Active work schedules valid on `on_date`, oldest first."""
    sql = (
        "SELECT id, name, standard_start, standard_end, early_leave_limit, "
        "standard_work_hours, overtime_threshold_hours, "
        "employee_id, section_id, department_id, created_at "
        "FROM employees_workschedule "
        "WHERE is_active "
        "AND (valid_from IS NULL OR valid_from <= %(d)s) "
        "AND (valid_until IS NULL OR valid_until >= %(d)s) "
        "ORDER BY created_at"
    )
    with closing(_connect()) as conn, conn.cursor(
        cursor_factory=psycopg2.extras.RealDictCursor
    ) as cur:
        cur.execute(sql, {"d": on_date})
        return [SimpleNamespace(**row) for row in cur.fetchall()]


def fetch_employees(device_user_ids: Iterable) -> List[SimpleNamespace]:
    """Employees matching the given device_user_id values."""
    ids = [str(i) for i in device_user_ids]
    if not ids:
        return []
    sql = (
        "SELECT id, device_user_id, section_id, department_id "
        "FROM employees_employee WHERE device_user_id::text = ANY(%s)"
    )
    with closing(_connect()) as conn, conn.cursor(
        cursor_factory=psycopg2.extras.RealDictCursor
    ) as cur:
        cur.execute(sql, (ids,))
        return [SimpleNamespace(**row) for row in cur.fetchall()]


def resolve_for_users(user_ids: List[int], on_date: date) -> Dict[int, SimpleNamespace]:
    """Map device_user_id -> schedule row.

    Priority: schedule of the employee, then of the section, then of the
    department. When several match, the most recently created one wins.
    """
    schedules = fetch_active_schedules(on_date)
    if not schedules:
        return {}

    by_employee, by_section, by_department = {}, {}, {}
    for ws in schedules:  # oldest first, so later rows override earlier ones
        if ws.employee_id is not None:
            by_employee[ws.employee_id] = ws
        elif ws.section_id is not None:
            by_section[ws.section_id] = ws
        elif ws.department_id is not None:
            by_department[ws.department_id] = ws

    result: Dict[int, SimpleNamespace] = {}
    for emp in fetch_employees(user_ids):
        ws = (
            by_employee.get(emp.id)
            or by_section.get(emp.section_id)
            or by_department.get(emp.department_id)
        )
        if ws is None:
            continue
        try:
            key = int(emp.device_user_id)
        except (TypeError, ValueError):
            continue
        result[key] = ws
    return result
