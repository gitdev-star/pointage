"""Contrôle des HS autorisées et pointées, un mail par usine (crontab du serveur, 10h00).

Porte sur les jours écoulés depuis le dernier jour de semaine : la veille, ou
vendredi, samedi et dimanche quand on est lundi. Mêmes destinataires que
l'alerte de non-pointage. --simulation n'envoie rien.
"""
from collections import Counter, defaultdict
from datetime import timedelta

import requests
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from alerts.email_utils import notify_overtime_check
from alerts.listes_par_usine import ajouter_options, envoyer_par_usine
from alerts.models import NoPunchAssignment
from employees.models import Factory
from heures_sup.models import AutorisationHS
from heures_sup.rapprochement import ANOMALIES, LIBELLES, NON_AUTORISE, rapprocher


def duree(minutes):
    return f"{minutes // 60} h {minutes % 60:02d}"


class Command(BaseCommand):
    help = "Envoie par usine les écarts entre les HS autorisées et les HS pointées."

    def add_arguments(self, parser):
        ajouter_options(parser)

    def handle(self, *args, **options):
        jour = options["date"] or timezone.localdate()
        fin = jour - timedelta(days=1)
        debut = fin
        while debut.weekday() >= 5:
            debut -= timedelta(days=1)
        try:
            lignes, _ = rapprocher(debut, fin)
        except requests.RequestException as exc:
            raise CommandError(f"Pointages indisponibles, aucun mail envoyé : {exc}")

        usines = {u.pk: u for u in Factory.objects.all()}
        listes = set(AutorisationHS.objects.filter(date__range=(debut, fin)).values_list("factory_id", "date"))
        par_usine, sans_liste = defaultdict(list), defaultdict(Counter)
        for x in lignes:
            usine = usines.get(x["usine_id"])
            if usine is None or x["statut"] not in ANOMALIES:
                continue
            if x["statut"] == NON_AUTORISE and (usine.pk, x["date"]) not in listes:
                # Aucune liste ce jour-là : une phrase suffit, pas des centaines de lignes
                sans_liste[usine][x["date"]] += 1
                par_usine[usine]
            else:
                par_usine[usine].append({
                    "date": f"{x['date']:%d/%m/%Y}", "nom": x["nom"], "matricule": x["matricule"],
                    "section": x["section"] or "—", "horaire": x["horaire"] or "—",
                    "pointees": duree(x["pointe"]), "situation": LIBELLES[x["statut"]],
                    "ordre": ANOMALIES.index(x["statut"]),
                })
        for anomalies in par_usine.values():
            anomalies.sort(key=lambda a: a["ordre"])

        if not par_usine:
            self.stdout.write("Aucune anomalie : aucun mail envoyé.")
        periode = f"{debut:%d/%m/%Y}" if debut == fin else f"du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}"
        envoyer_par_usine(
            self, par_usine, NoPunchAssignment, "anomalie(s) HS",
            lambda usine, anomalies, to, cc: notify_overtime_check(
                usine, periode, anomalies, sorted(sans_liste[usine].items()), to, cc,
            ),
            options["simulation"],
        )
