"""État des fiches d'une journée, comparé aux pointages."""
import logging
from collections import Counter

import requests

from employees.models import Department, Employee
from leaves.suivi_mensuel import id_pointeuse, pointages_par_jour

from .models import FichePresence

logger = logging.getLogger(__name__)


def effectifs():
    """{département: [ids pointeuse des actifs]} ; None pour une personne sans ID."""
    resultat = {}
    employes = Employee.objects.filter(status=Employee.Status.ACTIVE, department__isnull=False)
    for emp in employes.only("pk", "department_id", "device_user_id", "employee_id"):
        resultat.setdefault(emp.department_id, []).append(id_pointeuse(emp))
    return resultat


def fiches_manquantes(jour):
    """Départements à contrôler sans aucune page jointe ce jour-là."""
    rendus = FichePresence.objects.filter(date=jour, pages__isnull=False).values("department_id")
    return (
        Department.objects.filter(controle_presence__isnull=False, is_active=True)
        .exclude(pk__in=rendus).select_related("factory").order_by("name")
    )


def pointes_par_departement(jour, ids_par_departement):
    """{département: nombre de pointages}, ou None si l'API de présence ne répond
    pas : la fiche doit rester utilisable quand les pointages sont en panne."""
    try:
        presents = pointages_par_jour(jour, jour).get(jour.isoformat(), set())
    except requests.RequestException as exc:
        logger.error("Pointages indisponibles pour le contrôle de présence : %s", exc)
        return None
    return Counter({dep: sum(uid in presents for uid in ids) for dep, ids in ids_par_departement.items()})


def etat_du_jour(jour):
    ids = effectifs()
    pointes = pointes_par_departement(jour, ids)
    fiches = {f.department_id: f for f in FichePresence.objects.filter(date=jour).prefetch_related("pages")}
    # Une fiche déjà rendue reste visible même si le département n'est plus contrôlé
    departements = (
        Department.objects.filter(controle_presence__isnull=False, is_active=True)
        | Department.objects.filter(pk__in=fiches)
    ).distinct().select_related("factory").order_by("factory__name", "name")

    lignes = []
    for dep in departements:
        fiche = fiches.get(dep.pk)
        nb_pointes = None if pointes is None else pointes[dep.pk]
        lignes.append({
            "departement": dep.pk,
            "nom": dep.name,
            "usine": dep.factory_id,
            "usine_nom": dep.factory.name,
            "effectif": len(ids.get(dep.pk, ())),
            "pointes": nb_pointes,
            "ecart": None if fiche is None or nb_pointes is None else fiche.nb_presents - nb_pointes,
            "fiche": fiche and {
                "id": fiche.pk,
                "nb_presents": fiche.nb_presents,
                "commentaire": fiche.commentaire,
                "saisi_par": fiche.saisi_par,
                "modifie_le": fiche.updated_at,
                "pages": [{"id": p.pk, "nom": p.nom} for p in fiche.pages.all()],
            },
        })
    return {"date": jour, "pointages_disponibles": pointes is not None, "departements": lignes}
