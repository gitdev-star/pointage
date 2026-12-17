"""Justificatif obligatoire : sans lui, l'événement reste en attente et ne justifie rien."""
from datetime import date, time
from unittest.mock import Mock, patch

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from alerts.models import JustifiedAbsenceAssignment
from audit_log.models import AuditLog
from leaves.models import LeaveRequest, LeaveType
from leaves.situations import permissions_en_heure, situations_du_jour

pytestmark = pytest.mark.django_db

JOUR = date(2026, 12, 15)
URL = "/api/leaves/requests/"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def employe(test_employee):
    type(test_employee).objects.filter(pk=test_employee.pk).update(device_user_id=79, status="ACTIVE")
    test_employee.refresh_from_db()
    return test_employee


def _type(code, requis=True):
    return LeaveType.objects.update_or_create(
        code=code, defaults={"name": code, "days_per_year": 0, "requires_document": requis}
    )[0]


def _pdf(nom="certificat.pdf", contenu=b"%PDF-1.4 test"):
    return SimpleUploadedFile(nom, contenu)


def _creer(client, employe, code="RM", requis=True, **extra):
    corps = {
        "employee": employe.pk, "leave_type": _type(code, requis).pk,
        "start_date": JOUR, "end_date": JOUR, "days_requested": 1, **extra,
    }
    return client.post(URL, corps, format="multipart")


def _mail_justifies():
    with patch("alerts.listes_par_usine.requests.get", return_value=Mock(json=lambda: [{"user_id": 999}])):
        call_command("send_justified_absences", date=JOUR)


def test_en_attente_puis_valide_quand_le_fichier_est_joint(authenticated_client, hr_profile, employe):
    JustifiedAbsenceAssignment.objects.create(factory=employe.factory, email="rh@example.com")
    resp = _creer(authenticated_client, employe)
    assert resp.status_code == 201, resp.data
    assert resp.data["en_attente_justificatif"] is True and resp.data["justificatif_joint"] is False
    assert situations_du_jour(JOUR)[employe.pk]["statut"] == "EN_ATTENTE"
    _mail_justifies()
    assert mail.outbox == []

    pk = resp.data["id"]
    resp = authenticated_client.patch(f"{URL}{pk}/", {"document": _pdf()}, format="multipart")
    assert resp.status_code == 200, resp.data
    assert resp.data["en_attente_justificatif"] is False and resp.data["justificatif_joint"] is True
    assert "document" not in resp.data  # l'adresse du fichier n'est jamais donnée
    assert situations_du_jour(JOUR)[employe.pk]["statut"] == "JUSTIFIE"
    _mail_justifies()
    assert len(mail.outbox) == 1
    assert AuditLog.objects.filter(model_name="leaverequest", object_id=str(pk), action="UPDATE").exists()


def test_cree_avec_justificatif_et_relu(authenticated_client, hr_profile, employe):
    resp = _creer(authenticated_client, employe, document=_pdf())
    assert resp.status_code == 201 and resp.data["en_attente_justificatif"] is False
    leave = LeaveRequest.objects.get(pk=resp.data["id"])
    assert leave.document.name.startswith("prive/") and "certificat" not in leave.document.name
    fichier = authenticated_client.get(f"{URL}{leave.pk}/justificatif/")
    assert fichier.status_code == 200 and b"".join(fichier.streaming_content) == b"%PDF-1.4 test"
    assert fichier["Content-Type"] == "application/pdf"


@pytest.mark.parametrize("nom, contenu", [
    ("virus.exe", b"MZ"),
    ("page.pdf", b"<html><script>"),
    ("photo.png", b"%PDF-1.4"),
    ("gros.pdf", b"%PDF" + b"0" * (10 * 1024 * 1024)),
])
def test_fichier_refuse(authenticated_client, hr_profile, employe, nom, contenu):
    resp = _creer(authenticated_client, employe, document=_pdf(nom, contenu))
    assert resp.status_code == 400 and "document" in resp.data
    assert not LeaveRequest.objects.exists()


def test_type_sans_justificatif(authenticated_client, hr_profile, employe):
    assert _creer(authenticated_client, employe, "C", requis=False).data["en_attente_justificatif"] is False
    assert situations_du_jour(JOUR)[employe.pk]["statut"] == "JUSTIFIE"


def test_evenements_deja_enregistres_non_concernes(employe):
    LeaveRequest.objects.create(
        employee=employe, leave_type=_type("RM"), start_date=JOUR, end_date=JOUR, days_requested=1
    )
    assert situations_du_jour(JOUR)[employe.pk]["statut"] == "JUSTIFIE"


def test_permission_en_attente_n_excuse_pas_le_retard(authenticated_client, hr_profile, employe):
    resp = _creer(authenticated_client, employe, "PH", start_time=time(7, 30), end_time=time(11, 0))
    assert resp.status_code == 201, resp.data
    assert permissions_en_heure(JOUR, JOUR) == {}
    authenticated_client.patch(f"{URL}{resp.data['id']}/", {"document": _pdf()}, format="multipart")
    assert permissions_en_heure(JOUR, JOUR) == {"2026-12-15": {"79": [["07:30", "11:00"]]}}


def test_filtre_justificatif_manquant(authenticated_client, hr_profile, employe):
    attendu = _creer(authenticated_client, employe).data["id"]
    _creer(authenticated_client, employe, "C", requis=False)
    data = authenticated_client.get(URL, {"justificatif_manquant": "true"}).data
    lignes = data["results"] if isinstance(data, dict) else data
    assert [ligne["id"] for ligne in lignes] == [attendu]


def test_export_en_attente(authenticated_client, hr_profile, employe):
    from io import BytesIO
    from openpyxl import load_workbook

    _creer(authenticated_client, employe)
    with patch("leaves.views.pointages_par_jour", return_value={}):
        resp = authenticated_client.get(f"{URL}export/", {"year": 2026, "month": 12})
    assert resp.status_code == 200, getattr(resp, "data", resp)
    contenu = resp.content if not resp.streaming else b"".join(resp.streaming_content)
    valeurs = [c for f in load_workbook(BytesIO(contenu)) for r in f.iter_rows(values_only=True) for c in r]
    assert "RM (en attente)" in valeurs and "En attente" in valeurs


def test_justificatif_interdit_sans_droit(authenticated_client, hr_profile, employe):
    pk = _creer(authenticated_client, employe, document=_pdf()).data["id"]
    type(hr_profile).objects.filter(pk=hr_profile.pk).update(perm_leaves_read=False)
    assert authenticated_client.get(f"{URL}{pk}/justificatif/").status_code == 403
