"""Outils communs aux mails quotidiens envoyés par usine (absences justifiées, non-pointage)."""
import os
from collections import defaultdict
from datetime import date

import requests
from django.core.management.base import CommandError

ATTENDANCE_SERVICE_URL = os.environ.get("ATTENDANCE_SERVICE_URL", "http://reports:8080")


def ajouter_options(parser):
    parser.add_argument("--date", type=date.fromisoformat, default=None, help="AAAA-MM-JJ (défaut : aujourd'hui)")
    parser.add_argument("--simulation", action="store_true", help="Affiche les nombres, n'envoie rien")


def lire_pointages(chemin, **params):
    """Réponse de l'API de présence ; sans elle, les listes seraient fausses."""
    try:
        reponse = requests.get(f"{ATTENDANCE_SERVICE_URL}/attendance/{chemin}", params=params, timeout=60)
        reponse.raise_for_status()
        return reponse.json()
    except requests.RequestException as exc:
        raise CommandError(f"Pointages indisponibles, aucun mail envoyé : {exc}")


def ligne_employe(emp, **extra):
    return {
        "full_name":   emp.full_name,
        "employee_id": emp.employee_id,
        "department":  emp.department.name if emp.department_id else "—",
        "job_title":   str(emp.job_title) if emp.job_title else "—",
        **extra,
    }


def envoyer_par_usine(commande, par_usine, modele, libelle, envoi, simulation):
    """par_usine : {usine: [lignes]} ; envoi(usine, lignes, recipients, cc) -> bool."""
    destinataires = defaultdict(lambda: {"to": [], "cc": []})
    for a in modele.objects.filter(is_active=True):
        destinataires[a.factory_id][a.recipient_type].append(a.email)

    for usine, lignes in par_usine.items():
        dest = destinataires[usine.pk]
        resume = f"{usine.name} : {len(lignes)} {libelle}"
        if simulation:
            commande.stdout.write(f"[SIMULATION] {resume}, {len(dest['to']) + len(dest['cc'])} destinataire(s)")
        elif not dest["to"]:
            commande.stdout.write(commande.style.WARNING(f"{resume}, aucun destinataire « À » : mail non envoyé"))
        elif envoi(usine, lignes, dest["to"], dest["cc"]):
            commande.stdout.write(commande.style.SUCCESS(f"{resume}, mail envoyé"))
        else:
            commande.stderr.write(commande.style.ERROR(f"{resume}, échec de l'envoi"))
