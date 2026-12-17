"""Fiches de présence signées : saisie, écart avec les pointages et rappel de 16h00."""
from datetime import date, timedelta
from unittest.mock import patch

import pytest
import requests
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from alerts.models import PresenceSheetAssignment
from events.models import PublicHoliday
from presence_physique.models import DepartementControle, FichePresence, PageFiche

pytestmark = pytest.mark.django_db

JOUR = date(2026, 12, 15)  # mardi
BASE = "/api/presence-physique/"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def departement(test_employee):
    type(test_employee).objects.filter(pk=test_employee.pk).update(device_user_id=79, status="ACTIVE")
    DepartementControle.objects.create(department=test_employee.department)
    PresenceSheetAssignment.objects.create(factory=test_employee.factory, email="rh@example.com")
    return test_employee.department


def _pdf(nom="fiche.pdf", contenu=b"%PDF-1.4 fiche"):
    return SimpleUploadedFile(nom, contenu)


def _joindre(client, departement, jour=JOUR, nb=3, fichiers=None):
    corps = {"departement": departement.pk, "date": jour, "nb_presents": nb}
    fichiers = [_pdf()] if fichiers is None else fichiers
    if fichiers:
        corps["fichiers"] = fichiers
    return client.post(f"{BASE}fiches/", corps, format="multipart")


def _jour(client, pointages=None, **kwargs):
    with patch("presence_physique.services.pointages_par_jour", return_value=pointages or {}, **kwargs):
        resp = client.get(f"{BASE}jour/", {"date": JOUR.isoformat()})
    assert resp.status_code == 200, resp.data
    return resp.data


def test_fiche_jointe_et_ecart(authenticated_client, hr_profile, departement):
    ligne = _jour(authenticated_client)["departements"][0]
    assert ligne["fiche"] is None and ligne["ecart"] is None and ligne["effectif"] == 1

    resp = _joindre(authenticated_client, departement, fichiers=[_pdf("p1.pdf"), _pdf("p2.pdf")])
    assert resp.status_code == 201, resp.data
    ligne = _jour(authenticated_client, {JOUR.isoformat(): {79}})["departements"][0]
    assert (ligne["pointes"], ligne["ecart"]) == (1, 2)
    assert [p["nom"] for p in ligne["fiche"]["pages"]] == ["p1.pdf", "p2.pdf"]


def test_correction_du_nombre_sans_nouveau_scan(authenticated_client, hr_profile, departement):
    _joindre(authenticated_client, departement)
    resp = _joindre(authenticated_client, departement, nb=5, fichiers=[])
    assert resp.status_code == 200, resp.data
    assert FichePresence.objects.get().nb_presents == 5 and PageFiche.objects.count() == 1


def test_pointages_en_panne(authenticated_client, hr_profile, departement):
    data = _jour(authenticated_client, side_effect=requests.ConnectionError)
    assert data["pointages_disponibles"] is False and data["departements"][0]["pointes"] is None


def test_refus(authenticated_client, hr_profile, departement):
    demain = timezone.localdate() + timedelta(days=1)
    assert _joindre(authenticated_client, departement, fichiers=[]).status_code == 400
    assert _joindre(authenticated_client, departement, jour=demain).status_code == 400
    assert _joindre(authenticated_client, departement, nb=-1).status_code == 400
    assert _joindre(authenticated_client, departement, fichiers=[_pdf("x.pdf", b"<html>")]).status_code == 400
    DepartementControle.objects.all().delete()
    assert _joindre(authenticated_client, departement).status_code == 400
    assert not FichePresence.objects.exists()


def test_ouvrir_et_retirer_une_page(
    authenticated_client, hr_profile, departement, tmp_path, django_capture_on_commit_callbacks,
):
    _joindre(authenticated_client, departement)
    page = PageFiche.objects.get()
    resp = authenticated_client.get(f"{BASE}pages/{page.pk}/")
    assert b"".join(resp.streaming_content) == b"%PDF-1.4 fiche"
    with django_capture_on_commit_callbacks(execute=True):
        assert authenticated_client.delete(f"{BASE}pages/{page.pk}/").status_code == 204
    assert not PageFiche.objects.exists()
    assert not [f for f in tmp_path.rglob("*") if f.is_file()]


def test_lecture_seule(authenticated_client, hr_profile, departement):
    type(hr_profile).objects.filter(pk=hr_profile.pk).update(perm_presence_physique_write=False)
    _jour(authenticated_client)
    assert _joindre(authenticated_client, departement).status_code == 403


def test_choix_des_departements(authenticated_client, hr_profile, departement):
    url = f"{BASE}departements/"
    assert authenticated_client.get(url).data[0]["suivi"] is True
    assert authenticated_client.put(url, {"departements": []}, format="json").status_code == 200
    assert authenticated_client.get(url).data[0]["suivi"] is False
    assert authenticated_client.put(url, {"departements": "tous"}, format="json").status_code == 400


def test_rappel_seulement_s_il_manque_une_fiche(authenticated_client, hr_profile, departement):
    call_command("send_presence_sheet_reminders", date=JOUR)
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["rh@example.com"]
    assert departement.name in mail.outbox[0].body
    _joindre(authenticated_client, departement)
    call_command("send_presence_sheet_reminders", date=JOUR)
    assert len(mail.outbox) == 1


def test_pas_de_rappel_week_end_ni_ferie(departement):
    PublicHoliday.objects.create(name="Férié", date=JOUR, year=2026)
    for jour in (JOUR, date(2026, 12, 12)):
        call_command("send_presence_sheet_reminders", date=jour)
    assert mail.outbox == []


def test_api_destinataires(authenticated_client, hr_profile):
    assert authenticated_client.get("/api/alerts/presence-sheet-notifications/").status_code == 200
