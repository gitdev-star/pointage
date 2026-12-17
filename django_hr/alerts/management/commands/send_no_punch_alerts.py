"""Alerte quotidienne « 3 jours sans pointage », un mail par usine (crontab du serveur, 11h30).

Règles de calcul : leaves/non_pointage.py. --simulation affiche le nombre par
usine sans rien envoyer.
"""
from collections import defaultdict
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from alerts.email_utils import notify_no_punch
from alerts.listes_par_usine import ajouter_options, envoyer_par_usine, ligne_employe, lire_pointages
from alerts.models import NoPunchAssignment
from leaves.non_pointage import FENETRE, sans_pointage

JOURS_MINIMUM = 3


def _duree(nombre, incomplet):
    if incomplet:
        return f"plus de {nombre}"
    return f"{nombre} (nouveau)" if nombre == JOURS_MINIMUM else str(nombre)


class Command(BaseCommand):
    help = "Envoie par usine la liste des personnes sans pointage depuis 3 jours ouvrés ou plus."

    def add_arguments(self, parser):
        ajouter_options(parser)

    def handle(self, *args, **options):
        jour = options["date"] or timezone.localdate()
        pointages = {
            date.fromisoformat(j): set(ids)
            for j, ids in lire_pointages(
                "present-days", date_from=(jour - timedelta(days=FENETRE)).isoformat(), date_to=jour.isoformat(),
            ).items()
        }
        if not pointages.get(jour):
            self.stdout.write(f"Aucun pointage le {jour:%d/%m/%Y} : aucun mail envoyé.")
            return
        derniers = {
            int(uid): date.fromisoformat(j)
            for uid, j in lire_pointages("last-days", date_to=(jour - timedelta(days=1)).isoformat()).items()
        }

        absents = sans_pointage(jour, pointages, derniers, JOURS_MINIMUM)
        # Les plus récents d'abord : ce sont les nouveaux cas
        absents.sort(key=lambda a: (a[2], a[0].last_name or "", a[0].first_name or ""))
        par_usine = defaultdict(list)
        for emp, dernier, nombre, incomplet in absents:
            par_usine[emp.factory].append(
                ligne_employe(emp, dernier=f"{dernier:%d/%m/%Y}", duree=_duree(nombre, incomplet))
            )

        if not par_usine:
            self.stdout.write("Personne sans pointage depuis 3 jours : aucun mail envoyé.")
        envoyer_par_usine(
            self, par_usine, NoPunchAssignment, "personne(s) sans pointage depuis 3 jours ou plus",
            lambda usine, lignes, to, cc: notify_no_punch(usine, jour, lignes, to, cc),
            options["simulation"],
        )
