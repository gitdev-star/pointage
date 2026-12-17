# =====================================================
# PATH: pointage/django_hr/leaves/non_pointage.py
# =====================================================
"""
Employés actifs sans pointage depuis plusieurs jours ouvrés de suite.

On remonte depuis la veille jusqu'au dernier pointage. Ne comptent pas : les
week-ends, les jours fériés et les jours où l'usine était fermée. Un jour
justifié par un événement RH arrête le compte. Un événement « ABS », ou un
événement dont le justificatif manque, ne le justifie pas.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median

from employees.models import Employee

from .models import LeaveRequest
from .situations import DEPART, JUSTIFIE, statut_evenement
from .suivi_mensuel import id_pointeuse, jours_feries, jours_maternite

FENETRE = 60  # jours examinés ; au-delà, la durée est indiquée « plus de … »


def jours_fermes(jours_ouvres, pointages, usine_de):
    """{usine: {jours}} où l'usine a eu moins de la moitié de ses pointages
    habituels : fermeture non enregistrée ou pointeuses en panne."""
    par_jour = {
        jour: Counter(usine_de[uid] for uid in pointages.get(jour, ()) if uid in usine_de)
        for jour in jours_ouvres
    }
    fermes = {}
    for usine in set(usine_de.values()):
        habituel = median(par_jour[j][usine] for j in jours_ouvres)
        fermes[usine] = {j for j in jours_ouvres if par_jour[j][usine] < habituel / 2}
    return fermes


def sans_pointage(jour, pointages, derniers, minimum=3):
    """[(employé, dernier jour pointé, nombre de jours ouvrés, durée incomplète)]

    pointages : {date: {id pointeuse}} du premier jour de la fenêtre à « jour ».
    derniers  : {id pointeuse: dernier jour pointé avant « jour »}.
    """
    veille = jour - timedelta(days=1)
    debut = jour - timedelta(days=FENETRE)
    feries = jours_feries(debut, veille)
    ouvres = [
        j for j in (debut + timedelta(days=n) for n in range(FENETRE))
        if j.weekday() < 5 and j not in feries
    ]

    employes = [
        (emp, id_pointeuse(emp))
        for emp in Employee.objects.filter(status=Employee.Status.ACTIVE, factory__isnull=False)
        .select_related("factory", "department", "job_title")
    ]
    fermes = jours_fermes(ouvres, pointages, {uid: emp.factory_id for emp, uid in employes if uid is not None})

    justifies = defaultdict(set, jours_maternite(debut, jour))
    departs = {}
    evenements = LeaveRequest.objects.filter(
        start_date__lte=jour, end_date__gte=debut,
    ).values_list("employee_id", "leave_type__code", "start_date", "end_date", "justificatif_requis", "document")
    for emp_id, code, du, au, requis, document in evenements:
        statut = statut_evenement(code, requis, document)
        if statut == DEPART:
            departs[emp_id] = max(du, departs.get(emp_id, du))
        elif statut == JUSTIFIE:
            premier = max(du, debut)
            justifies[emp_id].update(
                premier + timedelta(days=n) for n in range((min(au, jour) - premier).days + 1)
            )

    resultat = []
    for emp, uid in employes:
        dernier = derniers.get(uid)
        # Jamais pointé : plutôt un problème d'enregistrement sur la pointeuse
        if dernier is None or uid in pointages.get(jour, ()) or jour in justifies[emp.pk]:
            continue
        if emp.pk in departs and departs[emp.pk] >= dernier:
            continue
        nombre = 0
        depuis = max(dernier, emp.hire_date - timedelta(days=1)) if emp.hire_date else dernier
        incomplet = depuis < debut
        for j in reversed(ouvres):
            if j <= depuis:
                break
            if j in justifies[emp.pk]:
                incomplet = False
                break
            if j not in fermes[emp.factory_id]:
                nombre += 1
        if nombre >= minimum:
            resultat.append((emp, dernier, nombre, incomplet))
    return resultat
