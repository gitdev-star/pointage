"""Mail quotidien « absences justifiées », un par usine (crontab du serveur, 11h15).

Liste les employés actifs sans pointage ce jour-là dont un événement RH justifie
l'absence. --simulation affiche le nombre par usine sans rien envoyer.
"""
import os
from collections import defaultdict
from datetime import date

import requests
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from alerts.email_utils import notify_justified_absences
from alerts.models import JustifiedAbsenceAssignment
from employees.models import Employee
from leaves.situations import JUSTIFIE, situations_du_jour
from leaves.suivi_mensuel import id_pointeuse

ATTENDANCE_SERVICE_URL = os.environ.get("ATTENDANCE_SERVICE_URL", "http://reports:8080")


def _periode(situation):
    debut, fin = (date.fromisoformat(situation[c]).strftime("%d/%m/%Y") for c in ("debut", "fin"))
    return f"le {debut}" if debut == fin else f"du {debut} au {fin}"


class Command(BaseCommand):
    help = "Envoie par usine la liste des absents justifiés avec leur motif."

    def add_arguments(self, parser):
        parser.add_argument("--date", type=date.fromisoformat, default=None, help="AAAA-MM-JJ (défaut : aujourd'hui)")
        parser.add_argument("--simulation", action="store_true", help="Affiche les nombres, n'envoie rien")

    def handle(self, *args, **options):
        jour = options["date"] or timezone.localdate()
        try:
            reponse = requests.get(
                f"{ATTENDANCE_SERVICE_URL}/attendance/present-today",
                params={"target_date": jour.isoformat()}, timeout=30,
            )
            reponse.raise_for_status()
            presents = {ligne["user_id"] for ligne in reponse.json()}
        except requests.RequestException as exc:
            raise CommandError(f"Pointages indisponibles, aucun mail envoyé : {exc}")
        if not presents:
            # Jour chômé ou pointeuses hors service : la liste serait fausse
            self.stdout.write(f"Aucun pointage le {jour:%d/%m/%Y} : aucun mail envoyé.")
            return

        situations = {pk: s for pk, s in situations_du_jour(jour).items() if s["statut"] == JUSTIFIE}
        par_usine = defaultdict(list)
        usines = {}
        employes = (
            Employee.objects.filter(pk__in=situations, status=Employee.Status.ACTIVE, factory__isnull=False)
            .select_related("factory", "department", "job_title")
            .order_by("department__name", "last_name", "first_name")
        )
        for emp in employes:
            if id_pointeuse(emp) in presents:
                continue
            situation = situations[emp.pk]
            usines[emp.factory_id] = emp.factory
            par_usine[emp.factory_id].append({
                "full_name":   emp.full_name,
                "employee_id": emp.employee_id,
                "department":  emp.department.name if emp.department_id else "—",
                "job_title":   str(emp.job_title) if emp.job_title else "—",
                "motif":       situation["motif"],
                "periode":     _periode(situation),
            })

        destinataires = defaultdict(lambda: {"to": [], "cc": []})
        for a in JustifiedAbsenceAssignment.objects.filter(is_active=True):
            destinataires[a.factory_id][a.recipient_type].append(a.email)

        if not par_usine:
            self.stdout.write("Aucune absence justifiée : aucun mail envoyé.")
        for usine_id, absents in par_usine.items():
            usine, dest = usines[usine_id], destinataires[usine_id]
            resume = f"{usine.name} : {len(absents)} absence(s) justifiée(s)"
            if options["simulation"]:
                nb = len(dest["to"]) + len(dest["cc"])
                self.stdout.write(f"[SIMULATION] {resume}, {nb} destinataire(s)")
            elif not dest["to"]:
                self.stdout.write(self.style.WARNING(f"{resume}, aucun destinataire « À » : mail non envoyé"))
            elif notify_justified_absences(usine, jour, absents, recipients=dest["to"], cc=dest["cc"]):
                self.stdout.write(self.style.SUCCESS(f"{resume}, mail envoyé"))
            else:
                self.stderr.write(self.style.ERROR(f"{resume}, échec de l'envoi"))
