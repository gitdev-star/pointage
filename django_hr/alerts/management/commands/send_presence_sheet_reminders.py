"""Rappel quotidien des fiches de présence à joindre, un mail par usine (crontab du serveur, 16h00).

Ne dépend pas des pointages : la fiche papier sert justement quand ils sont en
panne. --simulation affiche le nombre par usine sans rien envoyer.
"""
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.utils import timezone

from alerts.email_utils import notify_presence_sheets
from alerts.listes_par_usine import ajouter_options, envoyer_par_usine
from alerts.models import PresenceSheetAssignment
from leaves.suivi_mensuel import jours_feries
from presence_physique.services import effectifs, fiches_manquantes


class Command(BaseCommand):
    help = "Rappelle par usine les fiches de présence du jour qui ne sont pas encore jointes."

    def add_arguments(self, parser):
        ajouter_options(parser)

    def handle(self, *args, **options):
        jour = options["date"] or timezone.localdate()
        if jour.weekday() >= 5 or jours_feries(jour, jour):
            self.stdout.write(f"Le {jour:%d/%m/%Y} n'est pas un jour ouvré : aucun mail envoyé.")
            return

        ids = effectifs()
        par_usine = defaultdict(list)
        for dep in fiches_manquantes(jour):
            par_usine[dep.factory].append({"nom": dep.name, "effectif": len(ids.get(dep.pk, ()))})

        if not par_usine:
            self.stdout.write("Aucune fiche manquante : aucun mail envoyé.")
        envoyer_par_usine(
            self, par_usine, PresenceSheetAssignment, "fiche(s) manquante(s)",
            lambda usine, lignes, to, cc: notify_presence_sheets(usine, jour, lignes, to, cc),
            options["simulation"],
        )
