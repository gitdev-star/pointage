"""Mail quotidien « absences justifiées », un par usine (crontab du serveur, 11h15).

Liste les employés actifs sans pointage ce jour-là dont un événement RH justifie
l'absence. --simulation affiche le nombre par usine sans rien envoyer.
"""
from collections import defaultdict
from datetime import date

from django.core.management.base import BaseCommand
from django.utils import timezone

from alerts.email_utils import notify_justified_absences
from alerts.listes_par_usine import ajouter_options, envoyer_par_usine, ligne_employe, lire_pointages
from alerts.models import JustifiedAbsenceAssignment
from employees.models import Employee
from leaves.situations import JUSTIFIE, situations_du_jour
from leaves.suivi_mensuel import id_pointeuse


def _periode(situation):
    debut, fin = (date.fromisoformat(situation[c]).strftime("%d/%m/%Y") for c in ("debut", "fin"))
    return f"le {debut}" if debut == fin else f"du {debut} au {fin}"


class Command(BaseCommand):
    help = "Envoie par usine la liste des absents justifiés avec leur motif."

    def add_arguments(self, parser):
        ajouter_options(parser)

    def handle(self, *args, **options):
        jour = options["date"] or timezone.localdate()
        presents = {ligne["user_id"] for ligne in lire_pointages("present-today", target_date=jour.isoformat())}
        if not presents:
            # Jour chômé ou pointeuses hors service : la liste serait fausse
            self.stdout.write(f"Aucun pointage le {jour:%d/%m/%Y} : aucun mail envoyé.")
            return

        situations = {pk: s for pk, s in situations_du_jour(jour).items() if s["statut"] == JUSTIFIE}
        par_usine = defaultdict(list)
        employes = (
            Employee.objects.filter(pk__in=situations, status=Employee.Status.ACTIVE, factory__isnull=False)
            .select_related("factory", "department", "job_title")
            .order_by("department__name", "last_name", "first_name")
        )
        for emp in employes:
            if id_pointeuse(emp) not in presents:
                situation = situations[emp.pk]
                par_usine[emp.factory].append(
                    ligne_employe(emp, motif=situation["motif"], periode=_periode(situation))
                )

        if not par_usine:
            self.stdout.write("Aucune absence justifiée : aucun mail envoyé.")
        envoyer_par_usine(
            self, par_usine, JustifiedAbsenceAssignment, "absence(s) justifiée(s)",
            lambda usine, lignes, to, cc: notify_justified_absences(usine, jour, lignes, to, cc),
            options["simulation"],
        )
