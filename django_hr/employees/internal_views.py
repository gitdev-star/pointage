import hmac
import os
from datetime import date, datetime, time
from decimal import Decimal

from django.db.models import CharField, Q
from django.db.models.functions import Cast
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from leaves.situations import permissions_en_heure

from .models import Classification, Employee, WorkSchedule

SERVICE_KEY = os.environ.get("SERVICE_INTERNAL_KEY", "")
MAX_DATES = 62
MAX_JOURS_PERMISSIONS = 400
FIELDS = (
    "id", "name", "standard_start", "standard_end", "early_leave_limit",
    "standard_work_hours", "overtime_threshold_hours",
    "employee_id", "section_id", "department_id",
)


def _ser(v):
    if isinstance(v, (time, date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


class InternalBase(APIView):
    """Service-to-service only: requires the X-Service-Key header."""
    authentication_classes = []
    permission_classes = []

    def initial(self, request, *args, **kwargs):
        key = request.headers.get("X-Service-Key", "")
        if not SERVICE_KEY or not hmac.compare_digest(key, SERVICE_KEY):
            raise PermissionDenied("Invalid service key")
        super().initial(request, *args, **kwargs)


class ResolveSchedulesView(InternalBase):
    """POST {"user_ids": [79], "dates": ["2026-12-01"]}
    -> {"2026-12-01": {"79": {schedule fields}}}"""

    def post(self, request):
        user_ids = [str(i) for i in request.data.get("user_ids", [])]
        try:
            days = sorted({date.fromisoformat(d) for d in request.data.get("dates", [])})
        except (TypeError, ValueError):
            return Response({"detail": "invalid dates"}, status=400)
        if len(days) > MAX_DATES:
            return Response({"detail": "too many dates"}, status=400)
        if not user_ids or not days:
            return Response({})

        employees = list(
            Employee.objects.annotate(duid=Cast("device_user_id", CharField()))
            .filter(duid__in=user_ids)
            .values("id", "duid", "section_id", "department_id")
        )
        out = {}
        for d in days:
            qs = (
                WorkSchedule.objects.filter(is_active=True)
                .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=d))
                .filter(Q(valid_until__isnull=True) | Q(valid_until__gte=d))
                .order_by("created_at")
            )
            by_emp, by_sec, by_dep = {}, {}, {}
            for ws in qs:  # oldest first, so newer rows override
                if ws.employee_id is not None:
                    by_emp[ws.employee_id] = ws
                elif ws.section_id is not None:
                    by_sec[ws.section_id] = ws
                elif ws.department_id is not None:
                    by_dep[ws.department_id] = ws
            day = {}
            for e in employees:
                ws = (
                    by_emp.get(e["id"])
                    or by_sec.get(e["section_id"])
                    or by_dep.get(e["department_id"])
                )
                if ws is None:
                    continue
                try:
                    key = int(e["duid"])
                except (TypeError, ValueError):
                    continue
                day[str(key)] = {f: _ser(getattr(ws, f)) for f in FIELDS}
            out[d.isoformat()] = day
        return Response(out)


class PermissionsEnHeureView(InternalBase):
    """GET ?date_from=2026-12-01&date_to=2026-12-31
    -> {"2026-12-15": {"79": [["07:30", "11:00"]]}}"""

    def get(self, request):
        try:
            debut = date.fromisoformat(request.query_params.get("date_from", ""))
            fin = date.fromisoformat(request.query_params.get("date_to", ""))
        except ValueError:
            return Response({"detail": "invalid dates"}, status=400)
        if fin < debut or (fin - debut).days > MAX_JOURS_PERMISSIONS:
            return Response({"detail": "invalid period"}, status=400)
        return Response(permissions_en_heure(debut, fin))


class EmployeeIdsByClassificationView(InternalBase):
    """GET ?classification=X -> {"employee_ids": [79, ...]}"""

    def get(self, request):
        classe = request.query_params.get("classification", "")
        ids = Employee.objects.filter(
            classification__classe=classe, employee_id__isnull=False
        ).values_list("employee_id", flat=True)
        return Response({"employee_ids": [int(i) for i in ids]})


class ClassificationsView(InternalBase):
    """GET -> {"classifications": ["A", "B"]}"""

    def get(self, request):
        qs = (
            Classification.objects.exclude(classe__isnull=True)
            .exclude(classe="")
            .values_list("classe", flat=True)
            .distinct()
            .order_by("classe")
        )
        return Response({"classifications": list(qs)})
