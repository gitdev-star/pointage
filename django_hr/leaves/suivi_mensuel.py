# =====================================================
# PATH: pointage/django_hr/leaves/suivi_mensuel.py
# =====================================================
"""
Règles de la feuille « Suivi mensuel » de l'export des événements.

Tous les jours : le code de l'événement s'il y en a un, même si la personne a
pointé. Sans événement :
- lundi – vendredi : vide si la personne a pointé, sinon « ABS » ;
- samedi – dimanche : « OK » si la personne a pointé, sinon vide.
"""
import os
from collections import defaultdict
from datetime import timedelta

import requests
from django.db.models import Q

from events.models import PublicHoliday

from .models import MaternityLeave

ATTENDANCE_SERVICE_URL = os.environ.get("ATTENDANCE_SERVICE_URL", "http://reports:8080")

CODE_ABSENCE = "ABS"
CODE_MATERNITE = "CM"


def pointages_par_jour(debut, fin):
    """{"2026-09-01": {79, 80}}. Lève requests.RequestException si l'API de
    présence ne répond pas : sans pointages, tout le monde serait « ABS »."""
    reponse = requests.get(
        f"{ATTENDANCE_SERVICE_URL}/attendance/present-days",
        params={"date_from": debut.isoformat(), "date_to": fin.isoformat()},
        timeout=60,
    )
    reponse.raise_for_status()
    return {jour: set(ids) for jour, ids in reponse.json().items()}


def id_pointeuse(employe):
    """ID pointeuse, ou à défaut le matricule (même règle que badge-map)."""
    if employe.device_user_id is not None:
        return int(employe.device_user_id)
    matricule = str(employe.employee_id or "").strip()
    return int(matricule) if matricule.isdigit() else None


def jours_feries(debut, fin):
    """Dates fériées enregistrées dans l'application (récurrentes comprises)."""
    feries = set()
    lignes = PublicHoliday.objects.filter(
        Q(date__gte=debut, date__lte=fin) | Q(is_recurring=True)
    ).values_list("date", "is_recurring")
    recurrents = {(d.month, d.day) for d, recurrent in lignes if recurrent}
    ponctuels = {d for d, _ in lignes}
    jour = debut
    while jour <= fin:
        if jour in ponctuels or (jour.month, jour.day) in recurrents:
            feries.add(jour)
        jour += timedelta(days=1)
    return feries


def jours_maternite(debut, fin):
    """{employee_id: {jours}} d'après la table des congés de maternité."""
    resultat = defaultdict(set)
    conges = MaternityLeave.objects.filter(leave_start_date__lte=fin).exclude(
        status=MaternityLeave.Status.CANCELLED
    )
    for ml in conges:
        # Retour avant la date prévue : le congé s'arrête la veille de la reprise
        dernier = ml.effective_end_date
        if ml.actual_return_date:
            dernier = min(dernier, ml.actual_return_date - timedelta(days=1))
        jour = max(ml.leave_start_date, debut)
        while jour <= min(dernier, fin):
            resultat[ml.employee_id].add(jour)
            jour += timedelta(days=1)
    return resultat


def valeur_du_jour(jour, codes, a_pointe, absence_possible):
    """Texte de la case. « absence_possible » est faux quand on ne peut pas
    conclure : jour à venir, férié, avant l'embauche, autre événement…"""
    if codes:
        return " / ".join(codes)
    if jour.weekday() >= 5:
        return "OK" if a_pointe else ""
    if a_pointe or not absence_possible:
        return ""
    return CODE_ABSENCE
