# =====================================================
# PATH: pointage/app/services/analysis_service.py
# =====================================================
import asyncio
from datetime import date, time, datetime, timedelta
from zoneinfo import ZoneInfo

from typing import List, Optional
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_

from app.models.attendance import Attendance
from app.services.hr_event_repo import (
    TOLERANCE_RETARD,
    limite_depart,
    permissions_en_heure,
    seuil_retard,
)

import logging
logger = logging.getLogger(__name__)

MADAGASCAR_TZ = ZoneInfo("Indian/Antananarivo")

# --------------------------------------------------
# GLOBAL WORK RULES — fallback when no custom schedule found
# --------------------------------------------------
WORK_START              = time(7, 40)
EARLY_LEAVE_LIMIT       = time(16, 27)
STANDARD_START          = time(7, 30)
STANDARD_END            = time(16, 30)
LUNCH_START             = time(12, 0)
LUNCH_END               = time(13, 0)
STANDARD_WORK_HOURS     = 9.0          # 07:30-16:30 = 9h
OVERTIME_THRESHOLD      = time(17, 0)
OVERTIME_MIN_MINUTES    = 29           # minimum minutes past standard_end to count as overtime
OVERTIME_THRESHOLD_HOURS = 9.0        # kept for schedule compat but not used in core calc
LATE_THRESHOLD          = time(7, 37)  # UI late flag: arrival strictly after this time (07:30 start + 7min grace)


# --------------------------------------------------
# SCHEDULE RESOLVER  (schedules come from django_hr over HTTP)
# --------------------------------------------------
@dataclass
class ScheduleRules:
    """Resolved work rules for one employee on one day."""
    work_start:               time
    early_leave_limit:        time
    standard_start:           time
    standard_end:             time
    lunch_start:              time
    lunch_end:                time
    standard_work_hours:      float
    overtime_threshold_hours: float
    schedule_name:            str   # for display / debugging


def _default_rules() -> ScheduleRules:
    return ScheduleRules(
        work_start               = WORK_START,
        early_leave_limit        = EARLY_LEAVE_LIMIT,
        standard_start           = STANDARD_START,
        standard_end             = STANDARD_END,
        lunch_start              = LUNCH_START,
        lunch_end                = LUNCH_END,
        standard_work_hours      = STANDARD_WORK_HOURS,
        overtime_threshold_hours = OVERTIME_THRESHOLD_HOURS,
        schedule_name            = "default",
    )


def _rules_from_schedule(ws) -> ScheduleRules:
    """Convert a work schedule row to ScheduleRules."""
    return ScheduleRules(
        work_start               = ws.standard_start,   # pas de champ séparé sur le model réel
        early_leave_limit        = ws.early_leave_limit,
        standard_start            = ws.standard_start,
        standard_end              = ws.standard_end,
        lunch_start              = LUNCH_START,          # non utilisé dans le calcul, gardé pour compat dataclass
        lunch_end                = LUNCH_END,            # idem
        standard_work_hours      = ws.standard_work_hours,
        overtime_threshold_hours = ws.overtime_threshold_hours,
        schedule_name            = ws.name,
    )


import time as _time_mod

from app.services import hr_schedule_repo

# After a failed lookup, skip the HR database for a short while so that a slow
# or unreachable database does not delay every request.
_SCHEDULE_RETRY_SECONDS = 60.0
_schedule_retry_at = 0.0


def get_schedules_bulk(user_ids: list[int], on_date: date) -> dict[int, ScheduleRules]:
    """
    Resolve the work rules for a list of employees in one query.

    `user_ids` are device_user_id values (Attendance.user_id), not primary keys.
    Returns {device_user_id: ScheduleRules}; employees without a custom
    schedule are absent and fall back to the default rules.
    """
    global _schedule_retry_at
    if not user_ids or _time_mod.monotonic() < _schedule_retry_at:
        return {}
    try:
        found = hr_schedule_repo.resolve_for_users(list(user_ids), on_date)
    except Exception as exc:
        _schedule_retry_at = _time_mod.monotonic() + _SCHEDULE_RETRY_SECONDS
        logger.error(
            "HR schedule lookup failed, using default rules for %ss: %s",
            int(_SCHEDULE_RETRY_SECONDS), exc,
        )
        return {}
    return {uid: _rules_from_schedule(ws) for uid, ws in found.items()}


def get_schedule_for_employee(employee_id: int, on_date: date) -> ScheduleRules:
    """Rules for one employee (device_user_id), or the defaults."""
    return get_schedules_bulk([employee_id], on_date).get(employee_id, _default_rules())


@dataclass
class DayRecord:
    date: date
    day_name: str
    is_weekend: bool
    first_punch: Optional[datetime]
    last_punch: Optional[datetime]
    arrival: Optional[datetime]
    departure: Optional[datetime]
    hours_worked: Optional[float]
    overtime_hours: float
    is_late: bool
    is_early_leave: bool
    is_overtime: bool
    punch_count: int
    schedule_name: str          # which schedule was used for this day


@dataclass
class UserAnalysis:
    user_id: int
    date_from: date
    date_to: date
    total_days_present: int
    total_days_late: int
    total_days_early_leave: int
    total_days_overtime: int
    total_weekend_days: int
    total_hours_worked: float
    total_overtime_hours: float
    average_hours_per_day: float
    days: List[DayRecord]


# --------------------------------------------------
# HELPERS
# --------------------------------------------------
def _overlap_seconds(a_start: datetime, a_end: datetime,
                     b_start: datetime, b_end: datetime) -> int:
    """kept for potential future use but no longer used in core calc"""
    latest_start  = max(a_start, b_start)
    earliest_end  = min(a_end,   b_end)
    diff = (earliest_end - latest_start).total_seconds()
    return int(diff) if diff > 0 else 0


# --------------------------------------------------
# CORE ANALYSIS
# --------------------------------------------------
def _analyze_day(row, rules: ScheduleRules, permissions=()) -> DayRecord:
    day:        date                = row.date
    first:      Optional[datetime]  = getattr(row, "first_punch", None)
    last:       Optional[datetime]  = getattr(row, "last_punch",  None)
    punch_count: int                = int(getattr(row, "punch_count", 0) or 0)

    # DB timestamp column is timestamptz (asyncpg returns it labeled UTC).
    # Convert to Madagascar local time BEFORE stripping tzinfo, so the naive
    # value's wall-clock numbers match the local schedule thresholds below.
    if first and first.tzinfo:
        first = first.astimezone(MADAGASCAR_TZ).replace(tzinfo=None)
    if last and last.tzinfo:
        last = last.astimezone(MADAGASCAR_TZ).replace(tzinfo=None)

    day_name   = day.strftime("%A")
    is_weekend = day.weekday() >= 5

    effective_count = 1 if (first and last and first == last) else punch_count

    arrival:   Optional[datetime] = None
    departure: Optional[datetime] = None

    if effective_count == 1:
        single_time = first or last
        if single_time and single_time.time().hour < 12:
            arrival   = single_time
            departure = None
        else:
            arrival   = None
            departure = single_time
    else:
        arrival   = first
        departure = last

    # ── Key reference datetimes ───────────────────────────────────────────
    standard_start_dt = datetime.combine(day, rules.standard_start)   # e.g. 07:30
    standard_end_dt   = datetime.combine(day, rules.standard_end)     # e.g. 16:30

    # « permissions » : permissions en heure du jour. Elles changent le retard et
    # le départ anticipé, pas les heures travaillées ni les heures sup.
    late_threshold_dt = seuil_retard(day, rules.standard_start, permissions)
    is_late = bool(arrival and arrival >= late_threshold_dt)

    # ── Effective work start (for hours_worked calculation) ───────────────
    #
    #   • Early / on-time (arrival ≤ 07:30):
    #       Clock starts at 07:30 regardless of how early they arrived.
    #       hours_worked = departure − 07:30
    #
    #   • Late (arrival > 07:30):
    #       Clock starts at actual arrival.
    #       hours_worked = departure − arrival
    #
    if arrival:
        effective_work_start = max(arrival, standard_start_dt)
    else:
        effective_work_start = standard_start_dt

    # ── Effective standard end (for early-leave & overtime reference) ─────
    #
    #   • Early / on-time (arrival ≤ 07:30): standard_end fixed at 16:30.
    #   • Late (arrival > 07:30):            standard_end = arrival + 9h
    #     (arrival is always ≥ 07:35 when late, so arrival+9h always > 16:30)
    #
    if arrival and arrival > standard_start_dt:
        standard_end_dt = arrival + timedelta(hours=rules.standard_work_hours)

    # ── hours_worked ──────────────────────────────────────────────────────
    # = departure − effective_work_start, capped at standard_work_hours (9h)
    # No lunch deduction — employee is physically inside the premises.
    hours_worked: Optional[float] = None
    if arrival and departure and departure > effective_work_start:
        raw_seconds  = (departure - effective_work_start).total_seconds()
        raw_hours    = round(raw_seconds / 3600.0, 2)
        hours_worked = min(raw_hours, rules.standard_work_hours)

    # ── Overtime ──────────────────────────────────────────────────────────
    #
    # Overtime threshold = standard_end_dt + 29 min
    #   (standard_end_dt is already shifted forward for late employees)
    #
    # Overtime = departure − standard_end_dt  (when departure ≥ threshold)
    #
    # Examples (default schedule 07:30 / 16:30 / 9h):
    #
    #   Arrives 07:06 (early), leaves 17:31
    #     effective_work_start = 07:30  (clamped)
    #     standard_end         = 16:30  (fixed, not late)
    #     threshold            = 16:59
    #     hours_worked         = 17:31 − 07:30 = 10h01 → capped at 9h
    #     overtime             = 17:31 − 16:30 = 1h01  ✓
    #
    #   Arrives 07:30 (on-time), leaves 17:31
    #     effective_work_start = 07:30
    #     standard_end         = 16:30
    #     threshold            = 16:59
    #     hours_worked         = 17:31 − 07:30 = 10h01 → capped at 9h
    #     overtime             = 17:31 − 16:30 = 1h01  ✓
    #
    #   Arrives 07:45 (late), leaves 17:31
    #     effective_work_start = 07:45
    #     standard_end         = 07:45 + 9h = 16:45
    #     threshold            = 17:14
    #     hours_worked         = 17:31 − 07:45 = 9h46 → capped at 9h
    #     overtime             = 17:31 − 16:45 = 0h46  ✓
    #
    #   Arrives 08:00 (late), leaves 17:31
    #     effective_work_start = 08:00
    #     standard_end         = 08:00 + 9h = 17:00
    #     threshold            = 17:29
    #     hours_worked         = 17:31 − 08:00 = 9h31 → capped at 9h
    #     overtime             = 17:31 − 17:00 = 0h31  ✓
    #
    #   Arrives 07:30, leaves 16:50
    #     standard_end         = 16:30
    #     threshold            = 16:59
    #     16:50 < 16:59 → no overtime  ✓
    #
    overtime_hours = 0.0
    if arrival and departure and is_weekend:
        # Samedi et dimanche : toute la présence compte en heures sup,
        # de l'arrivée réelle à la sortie, pause 12h-13h retirée.
        overtime_hours = heures_weekend(arrival, departure, rules)
    elif arrival and departure:
        overtime_threshold_dt = standard_end_dt + timedelta(minutes=OVERTIME_MIN_MINUTES)
        if departure >= overtime_threshold_dt:
            overtime_seconds = (departure - standard_end_dt).total_seconds()
            overtime_hours   = round(max(0.0, overtime_seconds / 3600.0), 2)

    # ── Early-leave flag ──────────────────────────────────────────────────
    # Flagged when departure is before the employee's effective standard_end.
    # Weekend days are excluded (no expected departure time).
    early_leave_limit_dt = datetime.combine(day, rules.early_leave_limit)

    # Si l'employé est arrivé en retard, on décale la référence du même
    # décalage que standard_end_dt ci-dessus, pour rester cohérent avec
    # un début de journée retardé.
    # Une arrivée autorisée par une permission ne décale rien.
    debut_autorise_dt = late_threshold_dt - TOLERANCE_RETARD
    if arrival and arrival > debut_autorise_dt:
        early_leave_limit_dt += arrival - debut_autorise_dt

    # Permission couvrant la fin de journée : départ autorisé dès son début
    depart_autorise_dt = limite_depart(day, rules.standard_end, rules.early_leave_limit, permissions)
    if depart_autorise_dt:
        early_leave_limit_dt = depart_autorise_dt

    is_early_leave = bool(
        departure and not is_weekend
        and departure < early_leave_limit_dt
    )

    is_overtime = bool(overtime_hours > 0)

    return DayRecord(
        date           = day,
        day_name       = day_name,
        is_weekend     = is_weekend,
        first_punch    = first,
        last_punch     = last,
        arrival        = arrival,
        departure      = departure,
        hours_worked   = hours_worked,
        overtime_hours = overtime_hours,
        is_late        = is_late,
        is_early_leave = is_early_leave,
        is_overtime    = is_overtime,
        punch_count    = punch_count,
        schedule_name  = rules.schedule_name,
    )



def heures_weekend(arrival: datetime, departure: datetime, rules: ScheduleRules) -> float:
    """
    Samedi / dimanche : tout le temps de présence est en heures sup.
    = sortie − arrivée réelle, moins la partie de la pause déjeuner
    (12:00-13:00 par défaut) pendant laquelle la personne était présente.
    Ex. 07:30 → 12:00 = 4h30 ; 07:30 → 16:30 = 9h − 1h = 8h.
    """
    if departure <= arrival:
        return 0.0
    jour = arrival.date()
    pause = _overlap_seconds(
        arrival, departure,
        datetime.combine(jour, rules.lunch_start),
        datetime.combine(jour, rules.lunch_end),
    )
    secondes = (departure - arrival).total_seconds() - pause
    return round(max(0.0, secondes / 3600.0), 2)


def heures_effectuees(arrival: Optional[datetime], departure: Optional[datetime],
                      rules: ScheduleRules) -> Optional[float]:
    """
    Heures effectuées = sortie − arrivée, le décompte partant au plus tôt du
    début d'horaire (07:30 par défaut) même si l'employé arrive avant.
    Sans plafond ni déduction de pause — utilisé par les rapports HS et retards.
    """
    if not arrival or not departure:
        return None
    if arrival.weekday() >= 5:
        # Week-end : mêmes heures que les heures sup (arrivée réelle, pause retirée)
        return heures_weekend(arrival, departure, rules)
    debut = max(arrival, datetime.combine(arrival.date(), rules.standard_start))
    if departure <= debut:
        return 0.0
    return round((departure - debut).total_seconds() / 3600.0, 2)

async def compute_user_analysis(
    db: AsyncSession,
    user_id: int,
    date_from: date,
    date_to: date,
    schedule_rules: Optional[ScheduleRules] = None,  # NEW: pass in pre-resolved rules
    permissions: Optional[dict] = None,  # {(user_id, date): [(début, fin)]}, lu si absent
) -> Optional[UserAnalysis]:

    result = await db.execute(
        select(
            Attendance.date.label("date"),
            func.min(Attendance.timestamp).label("first_punch"),
            func.max(Attendance.timestamp).label("last_punch"),
            func.count(Attendance.id).label("punch_count"),
        )
        .where(
            and_(
                Attendance.user_id == user_id,
                Attendance.date    >= date_from,
                Attendance.date    <= date_to,
                Attendance.timestamp.isnot(None),
            )
        )
        .group_by(Attendance.date)
        .order_by(Attendance.date)
    )
    rows = result.all()
    if not rows:
        return None

    # Use the rules resolved once for this employee, instead of
    # re-resolving (and re-triggering the failed Django import) per day.
    rules = schedule_rules or _default_rules()
    if permissions is None:
        permissions = await asyncio.to_thread(permissions_en_heure, date_from, date_to)
    days = [_analyze_day(row, rules, permissions.get((user_id, row.date), ())) for row in rows]

    total_hours         = sum(d.hours_worked   for d in days if d.hours_worked)
    total_overtime      = sum(d.overtime_hours  for d in days)
    total_present       = len(days)
    total_late          = sum(1 for d in days if d.is_late)
    total_early_leave   = sum(1 for d in days if d.is_early_leave)
    total_overtime_days = sum(1 for d in days if d.is_overtime)
    total_weekend       = sum(1 for d in days if d.is_weekend)
    avg_hours           = round(total_hours / total_present, 2) if total_present else 0.0

    return UserAnalysis(
        user_id                = user_id,
        date_from              = date_from,
        date_to                = date_to,
        total_days_present     = total_present,
        total_days_late        = total_late,
        total_days_early_leave = total_early_leave,
        total_days_overtime    = total_overtime_days,
        total_weekend_days     = total_weekend,
        total_hours_worked     = round(total_hours,    2),
        total_overtime_hours   = round(total_overtime, 2),
        average_hours_per_day  = avg_hours,
        days                   = days,
    )


async def compute_analysis_bulk(
    db: AsyncSession,
    user_ids: list[int],
    date_from: date,
    date_to: date,
) -> dict[int, UserAnalysis]:
    """
    Batch entry point for 'all employees this month'. Resolves every
    employee's schedule in ONE pass (get_schedules_bulk), then runs
    compute_user_analysis per employee without touching Django again.
    """
    # single bulk schedule resolution for the whole batch —
    # reference date can be date_to, or split by month if the range
    # spans a schedule validity boundary
    schedules = get_schedules_bulk(user_ids, date_to)
    permissions = await asyncio.to_thread(permissions_en_heure, date_from, date_to)

    results: dict[int, UserAnalysis] = {}
    for uid in user_ids:
        analysis = await compute_user_analysis(
            db, uid, date_from, date_to,
            schedule_rules=schedules.get(uid),  # falls back to defaults if not found
            permissions=permissions,
        )
        if analysis:
            results[uid] = analysis

    return results
