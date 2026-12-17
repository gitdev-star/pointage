"""Comparaison des HS autorisées avec les HS pointées.

Les heures pointées viennent de l'API de présence, avec ses règles habituelles :
rien n'est recalculé ici. Les cadres ne sont pas concernés.
"""
import os
from collections import defaultdict
from datetime import date, time

import requests
from django.utils import timezone

from employees.models import Employee
from leaves.situations import permissions_en_heure
from leaves.suivi_mensuel import id_pointeuse

from .controle import est_cadre, nom_complet
from .models import LigneAutorisation, ReglageHS

ATTENDANCE_SERVICE_URL = os.environ.get("ATTENDANCE_SERVICE_URL", "http://reports:8080")

CONFORME      = "CONFORME"
SANS_POINTAGE = "SANS_POINTAGE"
NON_AUTORISE  = "NON_AUTORISE"
ECART         = "ECART"
PERMISSION    = "PERMISSION"  # HS manquantes un jour de permission en heure : pas une anomalie
A_VENIR       = "A_VENIR"  # aujourd'hui ou plus tard : les sorties ne sont pas complètes

LIBELLES = {
    CONFORME: "Conforme",
    SANS_POINTAGE: "Autorisé sans pointage",
    NON_AUTORISE: "HS sans autorisation",
    ECART: "Écart d'heures",
    PERMISSION: "Permission, à vérifier",
    A_VENIR: "En cours ou à venir",
}
ANOMALIES = (SANS_POINTAGE, ECART, NON_AUTORISE)
A_COMPTER = (*ANOMALIES, PERMISSION)

PAUSE = (time(12, 0), time(13, 0))


def _minutes(heure):
    return heure.hour * 60 + heure.minute


def duree_autorisee(jour, debut, fin):
    """En minutes. Le week-end, la pause de midi est retirée, comme pour les HS pointées."""
    duree = _minutes(fin) - _minutes(debut)
    if jour.weekday() >= 5:
        pause = min(_minutes(fin), _minutes(PAUSE[1])) - max(_minutes(debut), _minutes(PAUSE[0]))
        duree -= max(0, pause)
    return duree


def lire_hs(debut, fin):
    """{id pointeuse: {date: {arrival, departure, overtime_hours}}}, jours sans HS compris.
    Lève requests.RequestException si l'API ne répond pas."""
    reponse = requests.get(
        f"{ATTENDANCE_SERVICE_URL}/attendance/overtime-report",
        params={
            "date_from": debut.isoformat(), "date_to": fin.isoformat(),
            "classification": "ALL", "include_all": "true",
        },
        timeout=110,
    )
    reponse.raise_for_status()
    return {
        e["user_id"]: {date.fromisoformat(j["date"]): j for j in e["days"]} for e in reponse.json()["employees"]
    }


def _statut(jour, aujourd_hui, pointage, autorise, pointe, marge, permission):
    if jour >= aujourd_hui:
        return A_VENIR
    if pointage is not None and abs(pointe - autorise) < marge:
        return CONFORME
    # Une permission explique des HS en moins, jamais des HS en plus
    if permission and pointe < autorise:
        return PERMISSION
    return SANS_POINTAGE if pointage is None else ECART


def rapprocher(debut, fin):
    """(lignes, nombre de pointeurs inconnus de l'application RH) pour la période."""
    aujourd_hui = timezone.localdate()
    pointages = lire_hs(debut, fin) if debut < aujourd_hui else {}
    permissions = permissions_en_heure(debut, fin)
    marge = ReglageHS.lire().marge

    employes = {}
    base = Employee.objects.select_related("factory", "department", "section", "classification")
    # L'ID pointeuse l'emporte sur un matricule identique d'une autre personne
    for emp in sorted(base, key=lambda e: e.device_user_id is not None):
        uid = id_pointeuse(emp)
        if uid is not None:
            employes[uid] = emp
    uid_par_employe = {emp.pk: uid for uid, emp in employes.items()}

    lignes, autorises = [], set()
    groupes = defaultdict(list)
    for ligne in LigneAutorisation.objects.filter(
        autorisation__date__range=(debut, fin)
    ).select_related("autorisation__factory").order_by("heure_debut"):
        groupes[ligne.autorisation.date, ligne.employee_id or ligne.matricule].append(ligne)

    for (jour, _), groupe in groupes.items():
        ligne = groupe[0]
        uid = uid_par_employe.get(ligne.employee_id)
        autorises.add((uid, jour))
        pointage = pointages.get(uid, {}).get(jour)
        autorise = sum(duree_autorisee(jour, g.heure_debut, g.heure_fin) for g in groupe)
        pointe = round(pointage["overtime_hours"] * 60) if pointage else 0
        permission = ", ".join(
            f"{p_debut} – {p_fin}" for p_debut, p_fin in permissions.get(jour.isoformat(), {}).get(str(uid), ())
        )
        statut = _statut(jour, aujourd_hui, pointage, autorise, pointe, marge, permission)
        lignes.append({
            "date": jour, "matricule": ligne.matricule, "nom": ligne.nom,
            "usine_id": ligne.autorisation.factory_id, "usine": ligne.autorisation.factory.name,
            "departement": ligne.departement, "section": ligne.section,
            "horaire": ", ".join(f"{g.heure_debut:%H:%M} – {g.heure_fin:%H:%M}" for g in groupe),
            "autorise": autorise, "pointe": pointe,
            "arrivee": pointage and pointage["arrival"], "sortie": pointage and pointage["departure"],
            "statut": statut, "ecart": None if statut == A_VENIR else pointe - autorise,
            "permission": permission,
            "autorisations": [g.autorisation_id for g in groupe],
        })

    inconnus = set()
    for uid, jours in pointages.items():
        emp = employes.get(uid)
        for jour, pointage in jours.items():
            if pointage["overtime_hours"] <= 0 or jour >= aujourd_hui or (uid, jour) in autorises:
                continue
            if emp is None:
                inconnus.add(uid)
            elif not est_cadre(emp):
                pointe = round(pointage["overtime_hours"] * 60)
                lignes.append({
                    "date": jour, "matricule": emp.employee_id, "nom": nom_complet(emp),
                    "usine_id": emp.factory_id, "usine": emp.factory.name if emp.factory_id else "",
                    "departement": emp.department.name if emp.department_id else "",
                    "section": emp.section.name if emp.section_id else "",
                    "horaire": "", "autorise": 0, "pointe": pointe,
                    "arrivee": pointage["arrival"], "sortie": pointage["departure"],
                    "statut": NON_AUTORISE, "ecart": pointe, "permission": "",
                    "autorisations": [],
                })
    lignes.sort(key=lambda x: (x["date"], x["usine"], x["departement"], x["section"], x["nom"]))
    return lignes, len(inconnus)


def par_salarie(lignes):
    """Totaux par salarié, pour le suivi mensuel."""
    totaux = {}
    for x in lignes:
        t = totaux.setdefault(x["matricule"], {
            **{c: x[c] for c in ("matricule", "nom", "usine_id", "usine", "departement", "section")},
            "jours_autorises": 0, "autorise": 0, "pointe": 0, **{a: 0 for a in A_COMPTER},
        })
        t["jours_autorises"] += bool(x["horaire"])
        t["autorise"] += x["autorise"]
        t["pointe"] += x["pointe"]
        if x["statut"] in A_COMPTER:
            t[x["statut"]] += 1
    return sorted(totaux.values(), key=lambda t: (t["usine"], t["departement"], t["section"], t["nom"]))
