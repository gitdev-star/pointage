"""Alerte « 3 jours sans pointage » : comptage des jours et envoi par usine."""
from datetime import date, timedelta
from unittest.mock import Mock, patch

import pytest
from django.core import mail
from django.core.management import call_command

from alerts.models import NoPunchAssignment
from events.models import PublicHoliday
from leaves.models import LeaveRequest, LeaveType

pytestmark = pytest.mark.django_db

JEUDI = date(2026, 12, 17)
VENDREDI_AVANT = date(2026, 12, 11)  # dernier pointage : lundi, mardi et mercredi manqués
COLLEGUES = range(1, 11)


@pytest.fixture
def usine(test_employee):
    """Un employé suivi (79) et dix collègues qui pointent normalement."""
    modele = type(test_employee)
    modele.objects.filter(pk=test_employee.pk).update(device_user_id=79, status="ACTIVE")
    for n in COLLEGUES:
        modele.objects.create(
            employee_id=f"COL{n}", first_name="Collègue", last_name=str(n), device_user_id=n, status="ACTIVE",
            factory=test_employee.factory, department=test_employee.department, section=test_employee.section,
            job_title=test_employee.job_title, hire_date=date(2020, 1, 1),
        )
    NoPunchAssignment.objects.create(factory=test_employee.factory, email="rh@example.com")
    test_employee.refresh_from_db()
    return test_employee


def _evenement(employe, code, debut, fin=None):
    type_ = LeaveType.objects.get_or_create(code=code, defaults={"name": code, "days_per_year": 0})[0]
    LeaveRequest.objects.create(
        employee=employe, leave_type=type_, start_date=debut, end_date=fin or debut, days_requested=1
    )


def _lancer(dernier=VENDREDI_AVANT, presents_aujourdhui=(), fermes=(), collegues=True, jamais=False, **options):
    jours = {}
    for n in range(61):
        jour = JEUDI - timedelta(days=n)
        if collegues and jour.weekday() < 5 and jour not in fermes:
            jours[jour.isoformat()] = list(COLLEGUES)
    jours.setdefault(JEUDI.isoformat(), []).extend(presents_aujourdhui)
    derniers = {} if jamais else {"79": dernier.isoformat()}
    derniers.update({str(n): (JEUDI - timedelta(days=1)).isoformat() for n in COLLEGUES})

    def api(url, **_):
        return Mock(json=lambda: derniers if url.endswith("last-days") else jours)

    with patch("alerts.listes_par_usine.requests.get", side_effect=api):
        call_command("send_no_punch_alerts", date=JEUDI, **options)


def test_trois_jours_signale_comme_nouveau(usine):
    _lancer()
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["rh@example.com"]
    assert "Nombre : 1" in mail.outbox[0].body
    assert "11/12/2026 | 3 (nouveau)" in mail.outbox[0].body


def test_deux_jours_non_signale(usine):
    _lancer(dernier=date(2026, 12, 14))
    assert mail.outbox == []


def test_week_end_non_compte(usine):
    _lancer(dernier=date(2026, 12, 10))
    assert "| 4" in mail.outbox[0].body


def test_absence_tres_longue(usine):
    _lancer(dernier=date(2026, 6, 1))
    assert "01/06/2026 | plus de 4" in mail.outbox[0].body


@pytest.mark.parametrize("options", [
    {"presents_aujourdhui": (79,)},            # revenu ce matin
    {"jamais": True},                          # jamais pointé
    {"fermes": (date(2026, 12, 15),)},         # usine fermée : deux jours seulement
    {"collegues": False},                      # aucun pointage aujourd'hui
])
def test_non_signale(usine, options):
    _lancer(**options)
    assert mail.outbox == []


@pytest.mark.parametrize("code, debut, signale", [
    ("C", date(2026, 12, 14), False),    # congé lundi : restent deux jours
    ("C", JEUDI, False),                 # en congé aujourd'hui
    ("ABS", date(2026, 12, 14), True),   # absence non justifiée
    ("DEM", date(2026, 12, 14), False),  # départ
])
def test_evenements(usine, code, debut, signale):
    _evenement(usine, code, debut)
    _lancer()
    assert bool(mail.outbox) is signale


def test_jours_depuis_la_fin_du_conge(usine):
    _evenement(usine, "C", date(2026, 12, 1), date(2026, 12, 11))
    _lancer(dernier=date(2026, 11, 30))
    assert "30/11/2026 | 3 (nouveau)" in mail.outbox[0].body


def test_jour_ferie_non_compte(usine):
    PublicHoliday.objects.create(name="Férié", date=date(2026, 12, 15), year=2026)
    _lancer()
    assert mail.outbox == []


def test_api_destinataires(authenticated_client, hr_profile, usine):
    resp = authenticated_client.get("/api/alerts/no-punch-notifications/")
    assert resp.status_code == 200
