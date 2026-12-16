#==================================
#django_hr/employees/views.py
#==================================

import csv
import io
import os
import re
import requests
from rest_framework import viewsets, filters, status
from rest_framework.decorators import action as badge_action
from rest_framework.response import Response as BadgeResponse
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from accounts.permissions import require_perm
from django_filters.rest_framework import DjangoFilterBackend
from datetime import date
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError

from django.core.cache import cache

from audit_log.utils import diff_dict, log_action, snapshot
from leaves.situations import situations_du_jour
from django.conf import settings
from .models import (
    CantineList, CantineListItem, Classification, Poste, Factory, Department, Employee, Section, TransportList, WorkSchedule,
)
from django.db.models import IntegerField, OuterRef, Subquery, CharField
from django.db.models.functions import Cast
from audit_log.models import AuditLog
from .serializers import (
    CantineListSerializer,
    CantineListItemSerializer,
    EmployeeTransportSerializer,
    SectionSerializer,
    FactorySerializer,
    DepartmentSerializer,
    EmployeeListSerializer,
    EmployeeDetailSerializer,
    TransportListCreateSerializer,
    TransportListSerializer,
    WorkScheduleAssignSerializer,
    WorkScheduleSerializer,
    ClassificationSerializer,
    PosteSerializer,
)
from alerts.email_utils import (
    notify_resiliation,
    notify_employee_created,
    notify_bulk_resiliation,
)
from accounts.permissions import get_hr_profile

ATTENDANCE_SERVICE_URL = getattr(settings, "ATTENDANCE_SERVICE_URL", "http://localhost:8000")
COLLECTOR_SERVICE_URL = getattr(settings, "COLLECTOR_SERVICE_URL", ATTENDANCE_SERVICE_URL)

REQUIRED_COLUMNS = [
    "employee_id", "first_name", "last_name",
    "factory_name",
    "department_name",
    "job_title", "contract_type", "hire_date",
]

EXCEL_COLUMN_MAP = {
    "Matricule":                    "employee_id",
    "Prénoms":                      "first_name",
    "Nom":                          "last_name",
    "Emploi occupé":                "job_title",
    "N° TEL":                       "phone",
    "Date d'entrée poste":          "hire_date",
    "Date de départ société":       "termination_date",
    "Intitulé établissement":       "factory_name",
    "SECTION":                      "section_name",
    "CIN":                          "cin",
    "Date CIN":                     "cin_date",
    "Lieu CIN":                     "cin_place",
    "CNAPS":                        "cnaps",
    "SEXE":                         "sexe",
    "Adresse":                      "address",
    "Date de naissance":            "birth_date",
    "Lieu de naissance":            "birth_place",
    "NBRE ENFANTS":                 "nbre_enfants",
    "Période de Paie embauche":     "matricule_paie",
    "Période de Paie":              "matricule_paie",
    "Site":                         "factory_name",
    "Type de Contrat":              "contract_type",
    "Salaire":                      "salaire",
    "Classification":               "classification",
    "Prénom":                       "first_name",
    "DATE DEBUT CONTRAT":           "hire_date",
    "DATE FIN CONTRA":              "termination_date",
    "CATEGORIE":                    "contract_type",
    "Fonction":                     "job_title",
    "Date_emb":                     "hire_date",
    "Anc.matr":                     "matricule_paie",
    "Affectation":                  "affectation",
    "HK ou PBI":                    "hk_ou_pbi",
    "N° RH : '0320535316 ":         "n_rh",
    "N° RH : '0320535316":          "n_rh",
    "Intitulé du motif de départ":  "motif_depart",
    "user_id":                      "device_user_id",
    "Période":                      "matricule_paie",
    "Etablissement":                "factory_name",
    "Département":               "department_name",
}

VALID_CONTRACT_TYPES = {"CDI", "CDD", "INTERN", "PART", "SEASONAL"}
VALID_STATUSES       = {"ACTIVE", "INACTIVE", "ON_LEAVE", "TERMINATED"}


def _normalize_row(row):
    normalized = {}
    for key, value in row.items():
        mapped_key = EXCEL_COLUMN_MAP.get(key, key)
        normalized[mapped_key] = value
    return normalized


def _slugify_code(name):
    code = re.sub(r"[^A-Za-z0-9 ]", "", name).strip().upper()
    code = re.sub(r"\s+", "_", code)
    return code[:20] if code else "UNKNOWN"


def _safe_date(value):
    from datetime import datetime, date as date_type
    if not value:
        return None
    if isinstance(value, (datetime, date_type)):
        try:
            return value.strftime("%Y-%m-%d")
        except Exception:
            return None
    v = str(value).strip()
    if not v or v.lower() in ("none", "nat", "nan", "null", ""):
        return None
    if " " in v:
        v = v.split(" ")[0]
    if "T" in v:
        v = v.split("T")[0]
    if not re.match(r"^\d{2,4}[-/]\d{2}[-/]\d{2,4}$", v):
        return None
    if re.match(r"^\d{2}/\d{2}/\d{4}$", v):
        parts = v.split("/")
        v = f"{parts[2]}-{parts[1]}-{parts[0]}"
    try:
        datetime.strptime(v, "%Y-%m-%d")
    except ValueError:
        return None
    return v




def _safe_int(value):
    if not value:
        return None
    v = str(value).strip()
    if not v or v.lower() in ("none", "nan", "null", ""):
        return None
    try:
        return int(float(v))
    except (ValueError, TypeError):
        return None

def _get_factory(name):
    return Factory.objects.filter(name=name).first()


def _get_section(name, department):
    if not name:
        return None
    return Section.objects.filter(name=name, department=department).first()


def _get_department(name, factory):
    return Department.objects.filter(name=name, factory=factory).first()


def _parse_row(row, row_num):
    row = _normalize_row(row)
    errors = []

    employee_id   = row.get("employee_id", "").strip()
    first_name    = row.get("first_name", "").strip()
    last_name     = row.get("last_name", "").strip()
    job_title     = row.get("job_title", "").strip()
    hire_date     = _safe_date(row.get("hire_date", ""))
    status_val    = row.get("status", "ACTIVE").strip().upper() or "ACTIVE"

    factory_name  = row.get("factory_name", "").strip()
    dept_name     = row.get("department_name", "").strip() or None
    section_name  = row.get("section_name", "").strip()

    contract_type = row.get("contract_type", "").strip().upper()
    if not contract_type:
        contract_type = "CDI"

    if not employee_id:
        errors.append("employee_id is required")
    if not first_name:
        first_name = last_name
    if not last_name:
        last_name = first_name
    if not factory_name:
        factory_name = None
    if not dept_name:
        errors.append("'Département' column is missing or empty (should be placed after 'Etablissement' in your Excel file)")
    if not job_title:
        job_title = ""
    if contract_type not in VALID_CONTRACT_TYPES:
        contract_type = "CDI"
    if not hire_date:
        hire_date = None
    if status_val not in VALID_STATUSES:
        status_val = "ACTIVE"

    if errors:
        return None, "; ".join(errors)

    nbre_enfants_raw = str(row.get("nbre_enfants", "")).strip()
    nbre_enfants = int(nbre_enfants_raw) if nbre_enfants_raw.isdigit() else None

    motif = row.get("motif_depart", "").strip().lower()
    termination_date_val = _safe_date(row.get("termination_date"))
    if motif or termination_date_val:
        status_val = "TERMINATED"

    salaire_raw = str(row.get("salaire", "")).strip()
    salaire_val = salaire_raw if salaire_raw and salaire_raw.lower() not in ("none", "nan", "") else None

    classification_val = row.get("classification", "").strip() or None

    return {
        "employee_id":      employee_id,
        "first_name":       first_name,
        "last_name":        last_name,
        "factory_name":     factory_name,
        "factory_location": row.get("factory_location", "").strip(),
        "department_name":  dept_name,
        "job_title":        job_title,
        "contract_type":    contract_type,
        "hire_date":        hire_date,
        "status":           status_val,
        "email":            row.get("email", "").strip() or None,
        "phone":            row.get("phone", "").strip(),
        "device_user_id":   _safe_int(row.get("device_user_id")),
        "auth_user_id":     _safe_int(row.get("auth_user_id")),
        "cin":              row.get("cin", "").strip() or None,
        "cin_date":         _safe_date(row.get("cin_date")),
        "cin_place":        row.get("cin_place", "").strip() or None,
        "cnaps":            row.get("cnaps", "").strip() or None,
        "sexe":             row.get("sexe", "").strip() or None,
        "address":          row.get("address", "").strip() or None,
        "birth_date":       _safe_date(row.get("birth_date")),
        "birth_place":      row.get("birth_place", "").strip() or None,
        "nbre_enfants":     nbre_enfants,
        "matricule_paie":   row.get("matricule_paie", "").strip() or None,
        "affectation":      row.get("affectation", "").strip() or None,
        "hk_ou_pbi":        row.get("hk_ou_pbi", "").strip() or None,
        "n_rh":             row.get("n_rh", "").strip() or None,
        "motif_depart":     row.get("motif_depart", "").strip() or None,
        "termination_date": _safe_date(row.get("termination_date")),
        "section_name":     section_name,
        "salaire":          salaire_val,
        "classification_name":   classification_val,
    }, None

def _device_only_fallback(raw):
    """ID absent de RH : on supprime quand meme des pointeuses (prestataires)."""
    stripped = (raw or "").strip().lstrip("0")
    if not stripped.isdigit():
        return None
    dev_id = int(stripped)
    blocking = (
        Employee.objects.filter(device_user_id=dev_id)
        .exclude(status=Employee.Status.TERMINATED)
        .first()
    )
    if blocking:
        return Response(
            {
                "employee_id": raw,
                "found": True,
                "detail": f"Refuse : cet ID pointeuse appartient a l'employe RH "
                          f"{blocking.employee_id} (statut {blocking.status}). "
                          f"Saisissez son matricule.",
            },
            status=status.HTTP_409_CONFLICT,
        )
    summary = _summarize_device_result(_delete_on_devices(dev_id))
    return Response({
        "employee_id": raw,
        "found": True,
        "hors_rh": True,
        "already_terminated": False,
        "status_updated": False,
        "device_deleted": summary["deleted"],
        "device_partial": summary["partial"],
        "device_ok_count": summary["ok_count"],
        "device_failed": summary["failed"],
        "device_detail": summary["detail"],
    })


def _find_employee(raw):
    """Exact match first, then padded/unpadded variants of the matricule."""
    raw = (raw or "").strip()
    if not raw:
        return None
    emp = Employee.objects.filter(employee_id=raw).first()
    if emp:
        return emp
    stripped = raw.lstrip("0")
    if not stripped:
        return None
    candidates = [c for c in (stripped, stripped.zfill(6)) if c != raw]
    return Employee.objects.filter(employee_id__in=candidates).first()


def _delete_on_devices(device_user_id):
    """Same call the signal makes, for employees that are already TERMINATED."""
    try:
        resp = requests.delete(
            f"{COLLECTOR_SERVICE_URL}/devices/users/{device_user_id}",
            headers={"X-Service-Key": os.getenv("SERVICE_INTERNAL_KEY")},
            timeout=60,
        )
        return {"ok": resp.status_code == 200, "detail": resp.json()}
    except Exception as e:
        return {"ok": False, "detail": str(e)}


def _summarize_device_result(device_result):
    """Compute the real outcome from the per-device results."""
    empty = {"deleted": False, "partial": False, "ok_count": 0, "failed": {}, "detail": None}
    if not device_result:
        return empty
    detail = device_result.get("detail")
    results = detail.get("results") if isinstance(detail, dict) else None
    if not isinstance(results, dict):
        return {**empty, "detail": detail}
    failed = {ip: v for ip, v in results.items() if v != "deleted"}
    ok_count = len(results) - len(failed)
    return {
        "deleted": bool(device_result.get("ok")) and ok_count > 0,
        "partial": bool(failed) and ok_count > 0,
        "ok_count": ok_count,
        "failed": failed,
        "detail": detail,
    }


class AuditedModelViewSet(viewsets.ModelViewSet):
    """ModelViewSet qui journalise automatiquement CREATE / UPDATE / DELETE
    dans AuditLog, sur le même principe que EmployeeViewSet."""

    def perform_create(self, serializer):
        instance = serializer.save()
        log_action(self.request, instance, "CREATE")

    def perform_update(self, serializer):
        old_data = snapshot(serializer.instance)
        super().perform_update(serializer)
        new_data = snapshot(serializer.instance)
        changes = diff_dict(old_data, new_data)
        if changes:
            log_action(self.request, serializer.instance, "UPDATE", changes)

    def perform_destroy(self, instance):
        log_action(self.request, instance, "DELETE")
        super().perform_destroy(instance)

def with_last_action(queryset, model_name):
    latest_log = AuditLog.objects.filter(
        model_name=model_name,
        object_id=Cast(OuterRef("pk"), output_field=CharField()),
    ).order_by("-timestamp")
    return queryset.annotate(
        last_action=Subquery(latest_log.values("action")[:1]),
        last_action_at=Subquery(latest_log.values("timestamp")[:1]),
        last_action_by=Subquery(latest_log.values("username")[:1]),
    )


# ── ViewSets ───────────────────────────────────────────────────────────────

class FactoryViewSet(AuditedModelViewSet):
    queryset = Factory.objects.only(
        "id", "name", "location", "is_active", "created_at"
    )
    serializer_class = FactorySerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "location"]

    def get_queryset(self):
        return with_last_action(super().get_queryset(), "factory")

    @action(detail=True, methods=["get"])
    def departments(self, request, pk=None):
        factory = self.get_object()
        depts = factory.departments.filter(is_active=True).only("id", "name", "is_active")
        return Response(DepartmentSerializer(depts, many=True).data)

    @action(detail=True, methods=["get"])
    def employees(self, request, pk=None):
        factory = self.get_object()
        emps = (
            factory.employees.filter(status="ACTIVE")
            .select_related("department")
            .only(
                "id", "employee_id", "first_name", "last_name",
                "photo", "job_title__id", "job_title__name", "status", "device_user_id",
                "factory_id", "department__id", "department__name",
            )
        )
        return Response(EmployeeListSerializer(emps, many=True).data)


class DepartmentViewSet(AuditedModelViewSet):
    queryset = Department.objects.select_related("factory", "manager").only(
        "id", "name", "is_active", "created_at",
        "factory__id", "factory__name",
        "manager__id", "manager__first_name", "manager__last_name",
    )
    serializer_class = DepartmentSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ["factory", "is_active"]
    search_fields = ["name"]

    def get_queryset(self):
        return with_last_action(super().get_queryset(), "department")

    @action(detail=True, methods=["get"])
    def employees(self, request, pk=None):
        dept = self.get_object()
        emps = (
            dept.employees.filter(status="ACTIVE")
            .select_related("factory")
            .only(
                "id", "employee_id", "first_name", "last_name",
                "photo", "job_title__id", "job_title__name", "status", "device_user_id",
                "factory_id", "factory__name", "department_id",
            )
        )
        return Response(EmployeeListSerializer(emps, many=True).data)


# ── Embauches sur une période (filtre, récapitulatif par site, export) ────────
# Les personnes parties (TERMINATED) s'affichent « Inactif »
STATUTS_FR = {"ACTIVE": "Actif", "INACTIVE": "Inactif", "ON_LEAVE": "En congé", "TERMINATED": "Inactif"}
CONTRATS_FR = {"CDI": "CDI", "CDD": "CDD", "INTERN": "Stage", "PART": "Temps partiel", "SEASONAL": "Saisonnier"}


def _lire_periode_embauche(request):
    """Dates « embauche_du » / « embauche_au » (AAAA-MM-JJ), chacune facultative."""
    from rest_framework.exceptions import ValidationError as DRFValidationError

    periode = {}
    for cle in ("embauche_du", "embauche_au"):
        valeur = (request.query_params.get(cle) or "").strip()
        if valeur:
            try:
                periode[cle] = date.fromisoformat(valeur)
            except ValueError:
                raise DRFValidationError({cle: "Date invalide (format attendu : AAAA-MM-JJ)."})
    if len(periode) == 2 and periode["embauche_du"] > periode["embauche_au"]:
        raise DRFValidationError({"embauche_au": "La date de fin doit être après la date de début."})
    return periode.get("embauche_du"), periode.get("embauche_au")


def _embauches_par_site(employes):
    """Regroupe les employés par site, sites triés par nom, personnes par date d'embauche."""
    sites = {}
    for emp in employes:
        nom_site = emp.factory.name if emp.factory else "Sans site"
        site = sites.setdefault(nom_site, {"site": nom_site, "nombre": 0, "employes": []})
        site["nombre"] += 1
        site["employes"].append({
            "id": emp.id,
            "matricule": emp.employee_id,
            "nom": emp.last_name or "",
            "prenom": emp.first_name or "",
            "poste": emp.job_title.name if emp.job_title else "",
            "departement": emp.department.name if emp.department else "",
            "date_embauche": emp.hire_date.isoformat() if emp.hire_date else None,
            "contrat": CONTRATS_FR.get(emp.contract_type, emp.contract_type or ""),
            "statut": STATUTS_FR.get(emp.status, emp.status or ""),
            "date_depart": emp.termination_date.isoformat() if emp.termination_date else None,
        })
    resultat = sorted(sites.values(), key=lambda s: (s["site"] == "Sans site", s["site"].lower()))
    for site in resultat:
        site["employes"].sort(key=lambda e: (e["date_embauche"] or "", e["nom"].lower()))
    return resultat


def _exiger_perm_compte_bancaire(request):
    """Seules les personnes autorisées modifient le compte bancaire d'un employé existant."""
    profile = get_hr_profile(request)
    if not (profile and profile.has_perm("employees_bank_write")):
        raise PermissionDenied("Vous n'avez pas le droit de modifier le compte bancaire.")

    
class EmployeeViewSet(viewsets.ModelViewSet):
    queryset = (
        Employee.objects
        .select_related("factory", "department", "job_title", "classification")
        .only(
            "id", "employee_id", "first_name", "last_name", "photo",
            "email", "phone", "job_title__id", "job_title__name", "contract_type",
            "hire_date", "termination_date", "status",
            "device_user_id", "auth_user_id",
            "created_at", "updated_at",
            "factory__id", "factory__name",
            "department__id", "department__name",
            "classification__id_classification", "classification__classe",
            "compte_bancaire",

        )
    )
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    @badge_action(detail=False, methods=["get"], url_path="badge-map")
    def badge_map(self, request):
        """Read-only. Splits punch IDs into ACTIVE / ACTIVE matched by matricule / not active."""
        active, active_fallback, inactive = set(), set(), set()
        active_total = 0
        rows = Employee.objects.values_list("employee_id", "device_user_id", "status")
        for emp_id, dev_id, st in rows.iterator():
            is_active = (st == "ACTIVE")
            if is_active:
                active_total += 1
            if dev_id is not None:
                (active if is_active else inactive).add(dev_id)
            elif is_active:
                s = str(emp_id or "").strip()
                if s.isdigit():
                    active_fallback.add(int(s))
        active_fallback -= active
        inactive -= (active | active_fallback)
        situations = situations_du_jour(timezone.localdate())
        people = [
            {
                "employee_id": emp_id,
                "badge": dev_id,
                "name": f"{(last or '').strip()} {(first or '').strip()}".strip(),
                "factory": fac,
                "department": dep,
                "section": sec,
                # Événement RH couvrant la journée (congé, repos médical…), ou None
                "situation": situations.get(pk),
            }
            for pk, emp_id, dev_id, last, first, fac, dep, sec in Employee.objects.filter(status="ACTIVE")
            .values_list("pk", "employee_id", "device_user_id", "last_name", "first_name",
                         "factory__name", "department__name", "section__name").iterator()
        ]
        return BadgeResponse({
            "active_total": active_total,
            "active": sorted(active),
            "active_fallback": sorted(active_fallback),
            "inactive": sorted(inactive),
            "active_people": people,
        })

    filterset_fields = ["factory", "department", "status", "contract_type", "compte_bancaire"]    
    search_fields = ["first_name", "last_name", "employee_id", "email", "job_title__name", "cin", "cnaps", "matricule_paie"]
    ordering_fields = ["last_name", "hire_date", "employee_id"]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    @action(detail=False, methods=["post"], url_path="debauche-one",
            permission_classes=[IsAuthenticated])
    def debauche_one(self, request):
        """
        Body : { "employee_id": "1210" }  (matricule, padded or not)
        Passe l'employe a TERMINATED - le signal existant se charge
        de la suppression sur les pointeuses et de l'email si motif_depart.
        Si l'employe est deja TERMINATED, le signal ne se declenche pas :
        on balaie alors les pointeuses directement.
        """
        emp_id = str(request.data.get("employee_id", "")).strip()
        if not emp_id:
            return Response({"detail": "employee_id requis."}, status=status.HTTP_400_BAD_REQUEST)

        employee = _find_employee(emp_id)
        if not employee:
            fallback = _device_only_fallback(emp_id)
            if fallback is not None:
                return fallback
        if not employee:
            return Response(
                {"employee_id": emp_id, "found": False, "detail": "Employe introuvable."},
                status=status.HTTP_404_NOT_FOUND,
            )

        already_terminated = employee.status == Employee.Status.TERMINATED

        before = snapshot(employee)

        if already_terminated:
            if employee.device_user_id:
                device_result = _delete_on_devices(employee.device_user_id)
            else:
                device_result = {"ok": False, "detail": "no device_user_id on record"}
        else:
            employee.status = Employee.Status.TERMINATED
            if not employee.termination_date:
                employee.termination_date = timezone.now().date()
            employee.save()  # declenche le signal (suppression pointeuses)
            device_result = getattr(employee, "_device_delete_result", None)

        summary = _summarize_device_result(device_result)

        if not already_terminated:
            try:
                log_action(
                    request=request, obj=employee, action="BULK_DEBAUCHE",
                    changes=diff_dict(before, snapshot(employee)),
                )
            except Exception:
                pass

        return Response({
            "employee_id": emp_id,
            "matched_employee_id": employee.employee_id,
            "found": True,
            "already_terminated": already_terminated,
            "status_updated": True,
            "device_deleted": summary["deleted"],
            "device_partial": summary["partial"],
            "device_ok_count": summary["ok_count"],
            "device_failed": summary["failed"],
            "device_detail": summary["detail"],
        })

    @action(detail=False, methods=["post"], url_path="debauche-device-only",
            permission_classes=[IsAuthenticated])
    def debauche_device_only(self, request):
        """
        Prestataires / IDs presents sur les pointeuses mais absents de RH.
        Body : { "device_user_id": "4757" }  (zeros de tete ignores)
        Refuse si l'ID correspond a un employe RH non TERMINATED.
        """
        from django.db.models import Q

        raw = str(request.data.get("device_user_id") or request.data.get("employee_id") or "").strip()
        stripped = raw.lstrip("0")
        if not stripped.isdigit():
            return Response(
                {"employee_id": raw, "found": False, "detail": "ID pointeuse invalide (chiffres uniquement)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        dev_id = int(stripped)

        blocking = (
            Employee.objects
            .filter(Q(device_user_id=dev_id) | Q(employee_id__in=[stripped, stripped.zfill(6)]))
            .exclude(status=Employee.Status.TERMINATED)
            .first()
        )
        if blocking:
            return Response(
                {
                    "employee_id": raw,
                    "found": True,
                    "detail": f"Refuse : cet ID correspond a l'employe RH {blocking.employee_id} "
                              f"(statut {blocking.status}). Utilisez la debauche normale.",
                },
                status=status.HTTP_409_CONFLICT,
            )

        device_result = _delete_on_devices(dev_id)
        summary = _summarize_device_result(device_result)
        return Response({
            "employee_id": raw,
            "found": True,
            "hors_rh": True,
            "already_terminated": False,
            "status_updated": False,
            "device_deleted": summary["deleted"],
            "device_partial": summary["partial"],
            "device_ok_count": summary["ok_count"],
            "device_failed": summary["failed"],
            "device_detail": summary["detail"],
        })

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed(
            "DELETE",
            detail="Un employé ne peut pas être supprimé. Utilisez le statut (Terminated/Inactive) à la place."
        )

    def get_queryset(self):
        qs = super().get_queryset()

        sexe = self.request.query_params.get("sexe")
        if sexe:
            if sexe.upper() == "F":
                qs = qs.filter(sexe__iregex=r"^f[eé]minin$")
            else:
                qs = qs.filter(sexe__icontains="masc")

        ref_month = self.request.query_params.get("ref_month")
        anciennete_months = self.request.query_params.get("anciennete_months")

        if ref_month and anciennete_months:
            try:
                ref_year, ref_m = map(int, ref_month.split("-"))
                months = int(anciennete_months)
            except (ValueError, TypeError):
                raise DjangoValidationError({"anciennete_months": "Doit être un entier (3, 6, 12 ou 18)."})

            total = ref_year * 12 + (ref_m - 1) - months
            target_year = total // 12
            target_month = total % 12 + 1

            qs = qs.filter(
                hire_date__year=target_year,
                hire_date__month=target_month,
            )

        # Période d'embauche (page Employés)
        embauche_du, embauche_au = _lire_periode_embauche(self.request)
        if embauche_du:
            qs = qs.filter(hire_date__gte=embauche_du)
        if embauche_au:
            qs = qs.filter(hire_date__lte=embauche_au)

        # Filtre facultatif « Personnes parties : exclues »
        if self.request.query_params.get("exclure_partis") in ("1", "true"):
            qs = qs.exclude(status=Employee.Status.TERMINATED)

        # ── Annotation audit log : toujours appliquée, indépendamment des filtres ci-dessus ──
        latest_log = AuditLog.objects.filter(
            model_name="employee",
            object_id=Cast(OuterRef("pk"), output_field=CharField()),
        ).order_by("-timestamp")
        qs = qs.annotate(
            last_action=Subquery(latest_log.values("action")[:1]),
            last_action_at=Subquery(latest_log.values("timestamp")[:1]),
            last_action_by=Subquery(latest_log.values("username")[:1]),
        )

        return qs

    def _embauches_de_la_periode(self):
        """Employés embauchés sur la période demandée (les deux dates sont
        obligatoires), avec les autres filtres de la liste. Les personnes
        parties depuis sont comprises, sauf avec « exclure_partis » ou si un
        statut est choisi."""
        from rest_framework.exceptions import ValidationError as DRFValidationError

        embauche_du, embauche_au = _lire_periode_embauche(self.request)
        if not (embauche_du and embauche_au):
            raise DRFValidationError({"detail": "Choisissez une date de début et une date de fin."})
        employes = self.filter_queryset(self.get_queryset()).select_related(
            "factory", "department", "job_title"
        )
        return embauche_du, embauche_au, _embauches_par_site(employes)

    @action(detail=False, methods=["get"], url_path="embauches-periode")
    def embauches_periode(self, request):
        embauche_du, embauche_au, sites = self._embauches_de_la_periode()
        return Response({
            "embauche_du": embauche_du.isoformat(),
            "embauche_au": embauche_au.isoformat(),
            "total": sum(site["nombre"] for site in sites),
            "partis": sum(1 for site in sites for e in site["employes"] if e["statut"] == STATUTS_FR["TERMINATED"]),
            "sites": sites,
        })

    @action(detail=False, methods=["get"], url_path="embauches-periode-excel")
    def embauches_periode_excel(self, request):
        from django.http import HttpResponse
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        embauche_du, embauche_au, sites = self._embauches_de_la_periode()
        periode = f"du {embauche_du:%d/%m/%Y} au {embauche_au:%d/%m/%Y}"
        gras = Font(bold=True)
        entete = PatternFill("solid", fgColor="DDEBF7")

        classeur = Workbook()
        recap = classeur.active
        recap.title = "Récapitulatif"
        recap.append([f"Embauches {periode}"])
        recap["A1"].font = Font(bold=True, size=13)
        recap.append([])
        recap.append(["Site", "Nombre d'embauches"])
        for cellule in recap[3]:
            cellule.font, cellule.fill = gras, entete
        for site in sites:
            recap.append([site["site"], site["nombre"]])
        recap.append(["Total", sum(site["nombre"] for site in sites)])
        for cellule in recap[recap.max_row]:
            cellule.font = gras
        recap.column_dimensions["A"].width = 35
        recap.column_dimensions["B"].width = 22

        colonnes = [
            ("Matricule", "matricule", 14), ("Nom", "nom", 22), ("Prénom", "prenom", 22),
            ("Poste", "poste", 30), ("Département", "departement", 24),
            ("Date d'embauche", "date_embauche", 16), ("Contrat", "contrat", 14),
            ("Statut", "statut", 12), ("Date de départ", "date_depart", 16),
        ]
        noms_utilises = set()
        for site in sites:
            # Nom d'onglet Excel : 31 caractères maximum, sans / \ ? * [ ] :
            nom = re.sub(r"[\\/?*\[\]:]", "-", site["site"])[:31] or "Site"
            base, numero = nom, 2
            while nom.lower() in noms_utilises:
                nom = f"{base[:28]} ({numero})"
                numero += 1
            noms_utilises.add(nom.lower())

            feuille = classeur.create_sheet(nom)
            feuille.append([f"{site['site']} : {site['nombre']} embauche(s) {periode}"])
            feuille["A1"].font = Font(bold=True, size=12)
            feuille.append([])
            feuille.append([titre for titre, _, _ in colonnes])
            for cellule in feuille[3]:
                cellule.font, cellule.fill = gras, entete
                cellule.alignment = Alignment(horizontal="center")
            for employe in site["employes"]:
                ligne = []
                for _, cle, _ in colonnes:
                    valeur = employe[cle]
                    if cle in ("date_embauche", "date_depart") and valeur:
                        valeur = date.fromisoformat(valeur).strftime("%d/%m/%Y")
                    ligne.append(valeur or "")
                feuille.append(ligne)
            for index, (_, _, largeur) in enumerate(colonnes, start=1):
                feuille.column_dimensions[feuille.cell(row=3, column=index).column_letter].width = largeur
            feuille.freeze_panes = "A4"

        contenu = io.BytesIO()
        classeur.save(contenu)
        reponse = HttpResponse(
            contenu.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        nom_fichier = f"embauches_{embauche_du:%Y%m%d}_{embauche_au:%Y%m%d}.xlsx"
        reponse["Content-Disposition"] = f'attachment; filename="{nom_fichier}"'
        return reponse

    def get_serializer_class(self):
        if self.action == "list":
            return EmployeeListSerializer
        return EmployeeDetailSerializer

    def perform_create(self, serializer):
        employee = serializer.save()
        employee.refresh_from_db(fields=["employee_id"])  # récupère le matricule généré par le trigger

        profile = get_hr_profile(self.request)
        triggered_by = profile.username if profile else "Système"
        notify_employee_created(employee, triggered_by=triggered_by)

        log_action(self.request, serializer.instance, "CREATE")

    def perform_update(self, serializer):
        new_compte = serializer.validated_data.get("compte_bancaire", serializer.instance.compte_bancaire)
        if new_compte != serializer.instance.compte_bancaire:
            _exiger_perm_compte_bancaire(self.request)
        old_status = serializer.instance.status
        old_data = snapshot(serializer.instance)

        employee = serializer.save()

        new_data = snapshot(employee)
        changes = diff_dict(old_data, new_data)
        if changes:
            log_action(self.request, employee, "UPDATE", changes)

        if old_status != "TERMINATED" and employee.status == "TERMINATED":
            try:
                profile = get_hr_profile(self.request)
                triggered_by = profile.username if profile else "Inconnu"
                hr_manager_email = profile.email if profile else ""
                notify_resiliation(
                    employee,
                    motif=employee.motif_depart or "",
                    triggered_by=triggered_by,
                    hr_manager_email=hr_manager_email,
                )
            except Exception as exc:
                import traceback
                print(f"[NOTIFY ERROR] {exc}")
                traceback.print_exc()

    def perform_destroy(self, instance):
        log_action(self.request, instance, "DELETE")
        super().perform_destroy(instance)

        

    @action(detail=True, methods=["patch"], url_path="compte-bancaire")
    def compte_bancaire(self, request, pk=None):
        """
        Body : { "compte_bancaire": "RIB" | "OUVERTURE" }
        Modification depuis la colonne « Compte bancaire » de la liste.
        """
        _exiger_perm_compte_bancaire(request)
        valeur = request.data.get("compte_bancaire")
        if valeur not in Employee.CompteBancaire.values:
            return Response(
                {"compte_bancaire": "Valeur attendue : RIB ou OUVERTURE."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        employee = Employee.objects.get(pk=self.get_object().pk)
        if employee.compte_bancaire != valeur:
            ancien = employee.compte_bancaire
            employee.compte_bancaire = valeur
            employee.save(update_fields=["compte_bancaire", "updated_at"])
            log_action(request, employee, "UPDATE",
                       {"compte_bancaire": {"old": ancien, "new": valeur}})
        return Response({"id": employee.id, "compte_bancaire": employee.compte_bancaire})



    @action(detail=False, methods=["get"], url_path="by-device/(?P<device_user_id>[0-9]+)")
    def by_device(self, request, device_user_id=None):
        try:
            emp = Employee.objects.select_related("factory", "department").get(device_user_id=device_user_id)
            return Response(EmployeeDetailSerializer(emp).data)
        except Employee.DoesNotExist:
            return Response(
                {"detail": f"No employee linked to device_user_id {device_user_id}."},
                status=404,
            )

    @action(detail=False, methods=["get"])
    def active(self, request):
        emps = self.filter_queryset(
            Employee.objects.filter(status="ACTIVE")
            .select_related("factory", "department")
            .only(
                "id", "employee_id", "first_name", "last_name",
                "photo", "job_title__id", "job_title__name", "status", "device_user_id",
                "factory__id", "factory__name",
                "department__id", "department__name",
            )
        )
        page = self.paginate_queryset(emps)
        if page is not None:
            return self.get_paginated_response(EmployeeListSerializer(page, many=True).data)
        return Response(EmployeeListSerializer(emps, many=True).data)

    @action(detail=False, methods=["post"], url_path="import", parser_classes=[MultiPartParser])
    def import_csv(self, request):
        import traceback as _tb
        try:
            return self._import_csv_inner(request)
        except Exception as _e:
            _tb.print_exc()
            from rest_framework.response import Response as _R
            from rest_framework import status as _s
            return _R({"detail": f"Unhandled exception: {_e}", "trace": _tb.format_exc()}, status=_s.HTTP_500_INTERNAL_SERVER_ERROR)

    def _import_csv_inner(self, request):
        csv_file = request.FILES.get("file")
        if not csv_file:
            return Response(
                {"detail": "No file provided. Send a CSV or XLSX as form field 'file'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        filename = csv_file.name.lower()
        if not filename.endswith(".csv") and not filename.endswith(".xlsx"):
            return Response(
                {"detail": "Only .csv or .xlsx files are accepted."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if filename.endswith(".xlsx"):
            try:
                import openpyxl
                wb = openpyxl.load_workbook(csv_file, read_only=True, data_only=True)
                ws = wb.active
                rows = list(ws.iter_rows(values_only=True))
                if not rows:
                    return Response({"detail": "The Excel file is empty."}, status=status.HTTP_400_BAD_REQUEST)
                headers = [str(h).strip() if h is not None else "" for h in rows[0]]
                output = io.StringIO()
                writer = csv.writer(output)
                writer.writerow(headers)
                for row in rows[1:]:
                    writer.writerow([str(cell).strip() if cell is not None else "" for cell in row])
                output.seek(0)
                reader = csv.DictReader(output)
            except Exception as e:
                return Response({"detail": f"Could not read Excel file: {e}"}, status=status.HTTP_400_BAD_REQUEST)
        else:
            try:
                decoded = csv_file.read().decode("utf-8-sig")
            except UnicodeDecodeError:
                return Response({"detail": "Could not decode file. Please use UTF-8 encoding."}, status=status.HTTP_400_BAD_REQUEST)
            reader = csv.DictReader(io.StringIO(decoded))

        fieldnames = reader.fieldnames or []
        is_excel_format = "Matricule" in fieldnames or "Prénoms" in fieldnames

        if not is_excel_format:
            missing_cols = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
            if missing_cols:
                return Response({"detail": f"CSV is missing required columns: {missing_cols}"}, status=status.HTTP_400_BAD_REQUEST)

        existing_ids = set(Employee.objects.values_list("employee_id", flat=True))
        existing_cins = {
            cin: eid for cin, eid in
            Employee.objects.exclude(cin=None).exclude(cin="").values_list("cin", "employee_id")
        }
        existing_device_ids = set(
            Employee.objects.exclude(device_user_id=None).values_list("device_user_id", flat=True)
        )

        results = []
        to_create = []
        skipped = 0
        errors = 0
        factory_cache = {}
        department_cache = {}
        seen_device_ids = set()

        for row_num, row in enumerate(reader, start=2):
            normalized = _normalize_row(row)
            employee_id = normalized.get("employee_id", "").strip()

            payload, error = _parse_row(row, row_num)
            if error:
                results.append({"row": row_num, "employee_id": employee_id, "status": "error", "detail": error})
                errors += 1
                continue

            # Default the badge number to the employee_id when it is numeric and free
            if payload["device_user_id"] is None:
                raw_emp = str(payload["employee_id"]).strip()
                if raw_emp.isdigit() and len(raw_emp) <= 9:
                    cand = int(raw_emp)
                    if cand not in existing_device_ids and cand not in seen_device_ids:
                        payload["device_user_id"] = cand

            if payload["employee_id"] in existing_ids:
                results.append({"row": row_num, "employee_id": employee_id, "status": "skipped", "detail": "Employee with this ID already exists."})
                skipped += 1
                continue

            if payload["device_user_id"] and payload["device_user_id"] in existing_device_ids:
                results.append({"row": row_num, "employee_id": employee_id, "status": "skipped", "detail": f"device_user_id {payload['device_user_id']} already assigned."})
                skipped += 1
                continue

            cin_val = payload.get("cin")
            if cin_val and cin_val in existing_cins:
                results.append({"row": row_num, "employee_id": employee_id, "status": "skipped", "detail": f"CIN '{cin_val}' déjà utilisé par l'employé {existing_cins[cin_val]}."})
                skipped += 1
                continue

            if payload["device_user_id"] and payload["device_user_id"] in seen_device_ids:
                results.append({"row": row_num, "employee_id": employee_id, "status": "skipped", "detail": f"device_user_id {payload['device_user_id']} duplicated in this file."})
                skipped += 1
                continue

            fac_name = payload["factory_name"] or ""
            if fac_name not in factory_cache:
                factory = _get_factory(payload["factory_name"])
                if not factory:
                    results.append({"row": row_num, "employee_id": employee_id, "status": "error", "detail": f"Factory '{payload['factory_name']}' not found. Please create it in the DB first."})
                    errors += 1
                    continue
                factory_cache[fac_name] = factory
            factory = factory_cache[fac_name]

            dept_key = f"{payload['department_name']}_{fac_name}"
            if dept_key not in department_cache:
                department = _get_department(payload["department_name"], factory)
                if not department:
                    results.append({"row": row_num, "employee_id": employee_id, "status": "error", "detail": f"Department '{payload['department_name']}' not found in factory '{payload['factory_name']}'. Please create it in the DB first."})
                    errors += 1
                    continue
                department_cache[dept_key] = department
            department = department_cache[dept_key]

            section = None
            if payload["section_name"]:
                sect_key = f"{payload['section_name']}_{dept_key}"
                if sect_key not in department_cache:
                    section = _get_section(payload["section_name"], department)
                    if not section:
                        results.append({"row": row_num, "employee_id": employee_id, "status": "error", "detail": f"Section '{payload['section_name']}' not found in department '{payload['department_name']}'. Please create it in the DB first."})
                        errors += 1
                        continue
                    department_cache[sect_key] = section
                else:
                    section = department_cache[sect_key]

            classification_obj = None
            if payload["classification_name"]:
                classification_obj = Classification.objects.filter(
                    classe__iexact=payload["classification_name"]
                ).first()

            poste_obj = None
            if payload["job_title"]:
                poste_obj = Poste.objects.filter(name__iexact=payload["job_title"]).first()

            to_create.append(Employee(
                employee_id=payload["employee_id"],
                first_name=payload["first_name"],
                last_name=payload["last_name"],
                email=payload["email"],
                phone=payload["phone"],
                factory=factory,
                department=department,
                job_title=poste_obj,
                contract_type=payload["contract_type"],
                hire_date=payload["hire_date"],
                status=payload["status"],
                device_user_id=payload["device_user_id"],
                auth_user_id=payload["auth_user_id"],
                termination_date=payload["termination_date"],
                cin=payload["cin"],
                cin_date=payload["cin_date"],
                cin_place=payload["cin_place"],
                cnaps=payload["cnaps"],
                sexe=payload["sexe"],
                address=payload["address"],
                birth_date=payload["birth_date"],
                birth_place=payload["birth_place"],
                nbre_enfants=payload["nbre_enfants"],
                matricule_paie=payload["matricule_paie"],
                affectation=payload["affectation"],
                hk_ou_pbi=payload["hk_ou_pbi"],
                n_rh=payload["n_rh"],
                motif_depart=payload["motif_depart"],
                section=section,
                salaire=payload["salaire"],
                classification=classification_obj,
            ))
            existing_ids.add(payload["employee_id"])
            if payload["device_user_id"]:
                existing_device_ids.add(payload["device_user_id"])
                seen_device_ids.add(payload["device_user_id"])
            results.append({"row": row_num, "employee_id": employee_id, "status": "queued", "detail": "Queued for bulk insert."})

        created = 0
        if to_create:
            try:
                Employee.objects.bulk_create(to_create, batch_size=500, ignore_conflicts=True)
                created = len(to_create)
                for r in results:
                    if r["status"] == "queued":
                        r["status"] = "created"
                        r["detail"] = "Created successfully."
            except Exception as e:
                errors += len(to_create)
                for r in results:
                    if r["status"] == "queued":
                        r["status"] = "error"
                        r["detail"] = f"Bulk insert failed: {e}"

        terminated_in_import = [
            {
                "full_name":        e.first_name + " " + e.last_name,
                "employee_id":      e.employee_id,
                "factory":          e.factory.name,
                "department":       e.department.name,
                "motif":            e.motif_depart,
                "termination_date": str(e.termination_date) if e.termination_date else None,
            }
            for e in to_create if e.status == "TERMINATED"
        ]
        if terminated_in_import:
            notify_bulk_resiliation(terminated_in_import, triggered_by="Import CSV")

        return Response({
            "summary": {
                "total_rows":              created + skipped + errors,
                "created":                 created,
                "skipped":                 skipped,
                "errors":                  errors,

            },
            "rows": results,
        }, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=["get"], url_path="transport-search")
    
    def transport_search(self, request):
        """Recherche légère pour la sélection transport : ne renvoie rien tant
        que l'utilisateur n'a pas tapé au moins 2 caractères, et limite à 20 résultats."""
        search = (request.query_params.get("search") or "").strip()
        if len(search) < 2:
            return Response([])

        from django.db.models import Q
        qs = (
            Employee.objects
            .filter(status="ACTIVE")
            .select_related("job_title")
            .filter(
                Q(employee_id__icontains=search) |
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search)
            )
            .only("id", "employee_id", "first_name", "last_name", "address", "job_title__name")[:20]
        )
        return Response(EmployeeTransportSerializer(qs, many=True).data)


class SectionViewSet(AuditedModelViewSet):
    queryset = Section.objects.select_related("department", "department__factory").only(
        "id", "name", "is_active", "created_at",
        "department__id", "department__name",
        "department__factory__id", "department__factory__name",
    )
    serializer_class = SectionSerializer
    filter_backends  = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ["department", "is_active"]
    search_fields    = ["name"]

    def get_queryset(self):
        return with_last_action(super().get_queryset(), "section")


class WorkScheduleViewSet(viewsets.ModelViewSet):
    queryset = WorkSchedule.objects.select_related("employee", "department", "section").all()
    serializer_class = WorkScheduleSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        if employee_id := params.get("employee"):
            qs = qs.filter(employee_id=employee_id)
        if department_id := params.get("department"):
            qs = qs.filter(department_id=department_id)
        if section_id := params.get("section"):
            qs = qs.filter(section_id=section_id)
        if (is_active := params.get("is_active")) is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")
        return qs

    @action(detail=False, methods=["post"])
    def assign(self, request):
        serializer = WorkScheduleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        created = serializer.save()
        return Response(
            WorkScheduleSerializer(created, many=True).data,
            status=status.HTTP_201_CREATED,
        )


class PosteViewSet(AuditedModelViewSet):
    queryset = Poste.objects.all().order_by("name")
    serializer_class = PosteSerializer
    filter_backends = [filters.SearchFilter, DjangoFilterBackend]
    filterset_fields = ["is_active"]
    search_fields = ["name"]

    def get_queryset(self):
        return with_last_action(super().get_queryset(), "poste")

# ── Function-based views ───────────────────────────────────────────────────

@api_view(["GET"])
def cached_factories(request):
    data = cache.get("factories_list")
    if not data:
        qs   = Factory.objects.filter(is_active=True).only("id", "name", "location")
        data = FactorySerializer(qs, many=True).data
        cache.set("factories_list", data, 60 * 30)
    return Response(data)


@api_view(["GET"])
def cached_departments(request):
    data = cache.get("departments_list")
    if not data:
        qs   = Department.objects.filter(is_active=True).select_related("factory").only(
            "id", "name", "factory__id", "factory__name"
        )
        data = DepartmentSerializer(qs, many=True).data
        cache.set("departments_list", data, 60 * 30)
    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_export(request):
    qs = Employee.objects.select_related("factory", "department", "section").all()
    status_param  = request.query_params.get("status")
    factory       = request.query_params.get("factory")
    department    = request.query_params.get("department")
    contract_type = request.query_params.get("contract_type")
    search        = request.query_params.get("search")
    sexe          = request.query_params.get("sexe")

    if status_param:
        qs = qs.filter(status=status_param)
    if factory:
        qs = qs.filter(factory_id=factory)
    if department:
        qs = qs.filter(department_id=department)
    if contract_type:
        qs = qs.filter(contract_type=contract_type)
    if sexe:
        qs = qs.filter(sexe__iregex=r"^f[eé]minin$") if sexe.upper() == "F" else qs.filter(sexe__icontains="masc")
    if search:
        # Même recherche que la liste des employés (EmployeeViewSet) :
        # mots séparés, poste, email, CNAPS et matricule paie inclus.
        qs = filters.SearchFilter().filter_queryset(request, qs, EmployeeViewSet)


    data = EmployeeDetailSerializer(qs, many=True).data
    return Response({"count": len(data), "results": data})


class ClassificationViewSet(AuditedModelViewSet):
    queryset = Classification.objects.all().order_by("classe")
    serializer_class = ClassificationSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ["classe"]

    def get_queryset(self):
        return with_last_action(super().get_queryset(), "classification")

    def get_permissions(self):
        perm = ("classification_read"
                if self.request.method in ("GET", "HEAD", "OPTIONS")
                else "classification_write")
        return [require_perm(perm)()]


@api_view(["GET"])
@permission_classes([require_perm("classification_read")])
def cached_classifications(request):
    data = cache.get("classifications_list")
    if not data:
        qs   = Classification.objects.all().order_by("classe")
        data = ClassificationSerializer(qs, many=True).data
        cache.set("classifications_list", data, 60 * 30)
    return Response(data)

class TransportListViewSet(viewsets.ModelViewSet):
    queryset = TransportList.objects.prefetch_related("items").all()
    serializer_class = TransportListSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        date_param = self.request.query_params.get("date")
        if date_param:
            qs = qs.filter(transport_date=date_param)
        return qs

    def create(self, request, *args, **kwargs):
        serializer = TransportListCreateSerializer(
            data=request.data,
            context={"created_by": getattr(request.user, "username", None)},
        )
        serializer.is_valid(raise_exception=True)
        transport_list = serializer.save()
        return Response(TransportListSerializer(transport_list).data, status=status.HTTP_201_CREATED)
    


import logging

logger = logging.getLogger(__name__)


class CantineListViewSet(viewsets.ModelViewSet):
    queryset = CantineList.objects.prefetch_related("items", "items__employee").all()
    serializer_class = CantineListSerializer
    # TODO: no permission_classes set — add require_perm("<your_cantine_permission_code>")
    # once you confirm the actual permission code name used elsewhere in HRProfile.

    @action(detail=False, methods=["get"], url_path="today")
    def today(self, request):
        today = date.today()
        cantine_list, created = CantineList.objects.get_or_create(
            cantine_date=today,
            defaults={"created_by": getattr(request.user, "username", None)},
        )
        # Retry population if it was never successfully populated,
        # not just on first creation — fixes "stuck empty forever" bug.
        if created or not cantine_list.items.exists():
            self._auto_populate(cantine_list, today)
        return Response(CantineListSerializer(cantine_list).data)

    def get_queryset(self):
        qs = super().get_queryset()
        date_param = self.request.query_params.get("date")
        if date_param:
            qs = qs.filter(cantine_date=date_param)
        return qs

    def _auto_populate(self, cantine_list, target_date):
        try:
            resp = requests.get(
                f"{ATTENDANCE_SERVICE_URL}/attendance/grouped",
                params={
                    "date_from": target_date.isoformat(),
                    "date_to": target_date.isoformat(),
                    "limit": 50000,
                },
                timeout=15,  # was 5s — too tight for a 50k-row query
            )
            resp.raise_for_status()
            present_rows = resp.json()

            arrival_by_user = {row["user_id"]: row.get("arrival") for row in present_rows}
            device_ids = list(arrival_by_user.keys())

            employees = (
                Employee.objects
                .filter(employee_id__regex=r'^\d+$')  # excludes non-numeric matricules like "MEXP19" before Cast runs
                .annotate(employee_id_int=Cast("employee_id", output_field=IntegerField()))
                .filter(employee_id_int__in=device_ids, status="ACTIVE")
                .exclude(classification__classe="HC")
                .select_related("classification", "factory")
            )
            items = [
                CantineListItem(
                    cantine_list=cantine_list,
                    employee=emp,
                    matricule=emp.employee_id,
                    nom=emp.last_name or "",
                    prenom=emp.first_name or "",
                    arrival=arrival_by_user.get(emp.employee_id_int),
                )
                for emp in employees
            ]
            CantineListItem.objects.bulk_create(items, ignore_conflicts=True)

        except Exception:
            # logger.exception captures the full traceback; if Sentry's Django
            # logging integration is active, this will also surface in GlitchTip.
            logger.exception(f"[CANTINE] Échec de la génération de la liste pour {target_date}")

    @action(detail=True, methods=["post"], url_path="add-item")
    def add_item(self, request, pk=None):
        cantine_list = self.get_object()
        employee_id = request.data.get("employee_id")
        try:
            emp = Employee.objects.get(id=employee_id)
        except Employee.DoesNotExist:
            return Response({"detail": "Employé introuvable."}, status=404)
        item, created = CantineListItem.objects.get_or_create(
            cantine_list=cantine_list,
            employee=emp,
            defaults={
                "matricule": emp.employee_id,
                "nom": emp.last_name or "",
                "prenom": emp.first_name or "",
            },
        )
        if not created:
            return Response({"detail": "Employé déjà dans la liste."}, status=400)
        return Response(CantineListItemSerializer(item).data, status=201)

    @action(detail=True, methods=["delete"], url_path=r"items/(?P<item_id>[0-9]+)")
    def remove_item(self, request, pk=None, item_id=None):
        cantine_list = self.get_object()
        deleted, _ = cantine_list.items.filter(id=item_id).delete()
        if not deleted:
            return Response({"detail": "Item introuvable."}, status=404)
        return Response(status=204)