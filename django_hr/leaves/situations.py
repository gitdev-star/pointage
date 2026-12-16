# =====================================================
# PATH: pointage/django_hr/leaves/situations.py
# =====================================================
"""
Lien entre les événements RH et les indicateurs de présence.

- situations_du_jour : pour chaque employé ayant un événement ce jour-là,
  dit si son absence est justifiée (liste « Actifs sans pointage »).
- permissions_en_heure : heures autorisées, pour que l'API de présence ne
  compte pas en retard une personne arrivée avant la fin de sa permission.
"""
from collections import defaultdict

from .models import CODES_PERMISSION_HEURE, LeaveRequest, MaternityLeave

JUSTIFIE     = "JUSTIFIE"
A_VERIFIER   = "A_VERIFIER"
NON_JUSTIFIE = "NON_JUSTIFIE"
DEPART       = "DEPART"

# Tout type absent de ces listes justifie l'absence : un type créé plus tard
# par les RH (nouveau congé…) est donc pris en compte sans toucher au code.
CODES_NON_JUSTIFIES = {"ABS", "ABN", "ADP"}
CODES_DEPART = {"DEM", "LIC", "ENC", "FIN CDD", "FCD", "RETRAIT", "DCD"}

# Si plusieurs événements couvrent la même journée, le premier l'emporte
PRIORITE = {JUSTIFIE: 0, DEPART: 1, NON_JUSTIFIE: 2, A_VERIFIER: 3}


def classer(code):
    code = (code or "").strip().upper()
    if code in CODES_NON_JUSTIFIES:
        return NON_JUSTIFIE
    if code in CODES_DEPART:
        return DEPART
    if code in CODES_PERMISSION_HEURE:
        # Quelques heures autorisées ne justifient pas une journée sans pointage
        return A_VERIFIER
    return JUSTIFIE


def _hhmm(heure):
    return heure.strftime("%H:%M") if heure else "?"


def situations_du_jour(jour):
    """{employee.pk: {"statut", "motif", "debut", "fin"}} pour les événements
    qui couvrent « jour ». Un employé sans événement est absent du résultat."""
    resultat = {}

    def retenir(employe_id, statut, motif, debut, fin):
        actuel = resultat.get(employe_id)
        if actuel and PRIORITE[actuel["statut"]] <= PRIORITE[statut]:
            return
        resultat[employe_id] = {
            "statut": statut,
            "motif": motif,
            "debut": debut.isoformat(),
            "fin": fin.isoformat(),
        }

    evenements = LeaveRequest.objects.filter(
        start_date__lte=jour, end_date__gte=jour,
    ).values_list(
        "employee_id", "leave_type__code", "leave_type__name",
        "start_date", "end_date", "start_time", "end_time",
    )
    for emp, code, nom, debut, fin, h_debut, h_fin in evenements:
        statut = classer(code)
        motif = nom
        if statut == A_VERIFIER and h_debut:
            motif = f"{nom} ({_hhmm(h_debut)} – {_hhmm(h_fin)})"
        retenir(emp, statut, motif, debut, fin)

    # Les congés de maternité ont aussi leur propre table
    maternites = MaternityLeave.objects.filter(
        leave_start_date__lte=jour,
        status__in=[
            MaternityLeave.Status.DECLARED,
            MaternityLeave.Status.ON_LEAVE,
            MaternityLeave.Status.EXTENDED,
        ],
    )
    for ml in maternites:
        if ml.effective_end_date >= jour:
            retenir(ml.employee_id, JUSTIFIE, "CONGE DE MATERNITE",
                    ml.leave_start_date, ml.effective_end_date)
    return resultat


def permissions_en_heure(date_debut, date_fin):
    """{"2026-12-15": {"79": [["07:30", "11:00"]]}}

    La clé est l'ID pointeuse, ou à défaut le matricule (même règle que
    badge-map). Les sorties détectées par la pointeuse de permissions sont
    exclues : ce sont des constats, pas des autorisations données à l'avance.
    """
    resultat = defaultdict(lambda: defaultdict(list))
    lignes = LeaveRequest.objects.filter(
        leave_type__code__in=CODES_PERMISSION_HEURE,
        start_date__gte=date_debut, start_date__lte=date_fin,
        start_time__isnull=False, end_time__isnull=False,
        auto_generated=False,
    ).order_by("start_time").values_list(
        "start_date", "start_time", "end_time",
        "employee__device_user_id", "employee__employee_id",
    )
    for jour, h_debut, h_fin, pointeuse, matricule in lignes:
        cle = pointeuse
        if cle is None:
            matricule = str(matricule or "").strip()
            if not matricule.isdigit():
                continue
            cle = int(matricule)
        resultat[jour.isoformat()][str(cle)].append([_hhmm(h_debut), _hhmm(h_fin)])
    return {jour: dict(valeurs) for jour, valeurs in resultat.items()}
