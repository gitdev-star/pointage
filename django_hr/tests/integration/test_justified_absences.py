"""Mail « absences justifiées » de 11h15 : qui figure dans la liste, et à qui elle part."""
from datetime import date, time
from unittest.mock import Mock, patch

import pytest
import requests
from django.core import mail
from django.core.management import CommandError, call_command

from alerts.models import JustifiedAbsenceAssignment
from leaves.models import LeaveRequest, LeaveType

pytestmark = pytest.mark.django_db

JOUR = date(2026, 12, 15)
API = "alerts.management.commands.send_justified_absences.requests.get"


def _type(code, nom):
    return LeaveType.objects.get_or_create(code=code, defaults={"name": nom, "days_per_year": 0})[0]


def _evenement(employe, code, nom, **extra):
    return LeaveRequest.objects.create(
        employee=employe, leave_type=_type(code, nom), start_date=JOUR, end_date=JOUR, days_requested=1, **extra
    )


def _lancer(presents=(999,), **options):
    reponse = Mock(json=lambda: [{"user_id": uid} for uid in presents])
    with patch(API, return_value=reponse):
        call_command("send_justified_absences", date=JOUR, **options)


@pytest.fixture
def employe(test_employee):
    type(test_employee).objects.filter(pk=test_employee.pk).update(device_user_id=79, status="ACTIVE")
    test_employee.refresh_from_db()
    return test_employee


@pytest.fixture(autouse=True)
def destinataire(test_factory):
    JustifiedAbsenceAssignment.objects.create(factory=test_factory, email="rh@example.com")
    JustifiedAbsenceAssignment.objects.create(factory=test_factory, email="copie@example.com", recipient_type="cc")
    JustifiedAbsenceAssignment.objects.create(factory=test_factory, email="ancien@example.com", is_active=False)


def test_conge_liste_avec_motif(employe):
    _evenement(employe, "C", "CONGE")
    _lancer()
    assert len(mail.outbox) == 1
    assert (mail.outbox[0].to, mail.outbox[0].cc) == (["rh@example.com"], ["copie@example.com"])
    assert "CONGE, le 15/12/2026" in mail.outbox[0].body


def test_permission_en_heure_est_justifiee(employe):
    _evenement(employe, "PH", "PERMISSION EN HEURE", start_time=time(7, 30), end_time=time(11, 0))
    _lancer()
    assert "PERMISSION EN HEURE (07:30 – 11:00)" in mail.outbox[0].body


@pytest.mark.parametrize("code, presents", [
    ("C", (79,)),      # a pointé
    ("ABS", (999,)),   # absence non justifiée
    ("DEM", (999,)),   # départ
    ("C", ()),         # aucun pointage : jour chômé ou pointeuses hors service
])
def test_pas_de_mail(employe, code, presents):
    _evenement(employe, code, code)
    _lancer(presents)
    assert mail.outbox == []


def test_simulation_n_envoie_rien(employe, capsys):
    _evenement(employe, "C", "CONGE")
    _lancer(simulation=True)
    assert mail.outbox == []
    assert "1 absence(s) justifiée(s), 2 destinataire(s)" in capsys.readouterr().out


def test_pointages_indisponibles(employe):
    _evenement(employe, "C", "CONGE")
    with patch(API, side_effect=requests.ConnectionError), pytest.raises(CommandError):
        call_command("send_justified_absences", date=JOUR)
    assert mail.outbox == []


def test_api_destinataires(authenticated_client, hr_profile):
    resp = authenticated_client.get("/api/alerts/justified-absence-notifications/")
    assert resp.status_code == 200


def test_modifier_heure_de_retour(authenticated_client, hr_profile, employe):
    from audit_log.models import AuditLog

    permission = _evenement(
        employe, "PH", "PERMISSION EN HEURE", start_time=time(7, 30), end_time=time(11, 0)
    )
    resp = authenticated_client.patch(
        f"/api/leaves/requests/{permission.pk}/", {"start_time": "07:30", "end_time": "11:40"}
    )
    assert resp.status_code == 200
    permission.refresh_from_db()
    assert (permission.end_time, str(permission.duration_hours)) == (time(11, 40), "4.17")
    trace = AuditLog.objects.get(model_name="leaverequest", object_id=str(permission.pk), action="UPDATE")
    assert "11:00" in str(trace.changes)  # l'heure accordée au départ reste consultable
