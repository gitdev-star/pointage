"""Work schedules come from django_hr over HTTP; reports no longer reads hr_db."""
from datetime import date, time
from types import SimpleNamespace
from typing import Dict, List

from app.services import hr_client

TIME_FIELDS = ("standard_start", "standard_end", "early_leave_limit")


def _to_ns(row: dict) -> SimpleNamespace:
    for f in TIME_FIELDS:
        v = row.get(f)
        if isinstance(v, str) and ":" in v:
            row[f] = time.fromisoformat(v)
    return SimpleNamespace(**row)


def resolve_for_users(user_ids: List[int], on_date: date) -> Dict[int, SimpleNamespace]:
    """Map device_user_id -> schedule. Raises if django_hr is unreachable
    (returning {} would silently apply the default hours)."""
    if not user_ids:
        return {}
    data = hr_client.call(
        "POST",
        "/api/internal/schedules/resolve/",
        {"user_ids": [int(u) for u in user_ids], "dates": [on_date.isoformat()]},
    )
    day = data.get(on_date.isoformat(), {})
    return {int(k): _to_ns(dict(v)) for k, v in day.items()}
