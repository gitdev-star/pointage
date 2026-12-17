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

from .models import CODES_PERMISSION_HEURE, JUSTIFICATIF_MANQUANT, LeaveRequest, MaternityLeave

JUSTIFIE     = "JUSTIFIE"
NON_JUSTIFIE = "NON_JUSTIFIE"
DEPART       = "DEPART"
EN_ATTENTE   = "EN_ATTENTE"  # justifierait l'absence, mais le justificatif manque

# Tout type absent de ces listes justifie l'absence : un type créé plus tard
# par les RH (nouveau congé…) est donc pris en compte sans toucher au code.
CODES_NON_JUSTIFIES = {"ABS", "ABN", "ADP"}
CODES_DEPART = {"DEM", "LIC", "ENC", "FIN CDD", "FCD", "RETRAIT", "DCD"}

# Si plusieurs événements couvrent la même journée, le premier l'emporte ; une
# permission en heure passe après tout événement à la journée.
PRIORITE = {JUSTIFIE: 0, DEPART: 1, EN_ATTENTE: 2, NON_JUSTIFIE: 3}
PRIORITE_HEURE = 4


def classer(code):
    code = (code or "").strip().upper()
    if code in CODES_NON_JUSTIFIES:
        return NON_JUSTIFIE
    if code in CODES_DEPART:
        return DEPART
    return JUSTIFIE


def statut_evenement(code, justificatif_requis, document):
    """Un événement sans son justificatif obligatoire ne justifie pas encore l'absence."""
    statut = classer(code)
    if statut == JUSTIFIE and justificatif_requis and not document:
        return EN_ATTENTE
    return statut


def _hhmm(heure):
    return heure.strftime("%H:%M") if heure else "?"


def situations_du_jour(jour):
    """{employee.pk: {"statut", "motif", "debut", "fin"}} pour les événements
    qui couvrent « jour ». Un employé sans événement est absent du résultat."""
    resultat = {}

    rangs = {}

    def retenir(employe_id, statut, motif, debut, fin, en_heure=False):
        rang = PRIORITE_HEURE if en_heure else PRIORITE[statut]
        if rangs.get(employe_id, PRIORITE_HEURE + 1) <= rang:
            return
        rangs[employe_id] = rang
        resultat[employe_id] = {
            "statut": statut,
            "motif": motif,
            "debut": debut.isoformat(),
            "fin": fin.isoformat(),
        }

    evenements = LeaveRequest.objects.filter(
        start_date__lte=jour, end_date__gte=jour,
    ).order_by("start_time", "pk").values_list(
        "employee_id", "leave_type__code", "leave_type__name",
        "start_date", "end_date", "start_time", "end_time", "justificatif_requis", "document",
    )
    for emp, code, nom, debut, fin, h_debut, h_fin, requis, document in evenements:
        en_heure = code in CODES_PERMISSION_HEURE
        motif = f"{nom} ({_hhmm(h_debut)} – {_hhmm(h_fin)})" if en_heure and h_debut else nom
        retenir(emp, statut_evenement(code, requis, document), motif, debut, fin, en_heure)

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
    Une permission dont le justificatif manque n'est pas encore validée.
    """
    resultat = defaultdict(lambda: defaultdict(list))
    lignes = LeaveRequest.objects.filter(
        leave_type__code__in=CODES_PERMISSION_HEURE,
        start_date__gte=date_debut, start_date__lte=date_fin,
        start_time__isnull=False, end_time__isnull=False,
        auto_generated=False,
    ).exclude(JUSTIFICATIF_MANQUANT).order_by("start_time").values_list(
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
