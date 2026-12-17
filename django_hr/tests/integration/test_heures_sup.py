"""Autorisations HS : saisie, archive, rapprochement avec les pointages et mail de 10h00."""
import json
from datetime import date, time, timedelta
from io import BytesIO
from unittest.mock import Mock, patch

import pytest
import requests
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.utils import timezone
from openpyxl import load_workbook

from alerts.models import NoPunchAssignment
from audit_log.models import AuditLog
from employees.models import Classification
from heures_sup.models import AutorisationHS, PageAutorisation
from leaves.models import LeaveRequest, LeaveType

pytestmark = pytest.mark.django_db

JOUR = date(2026, 12, 15)  # mardi
BASE = "/api/heures-sup/"
API = "heures_sup.rapprochement.requests.get"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def salaries(test_employee):
    """79, 80 et 81, plus un cadre (90)."""
    modele = type(test_employee)
    modele.objects.filter(pk=test_employee.pk).update(employee_id="000079", device_user_id=79, status="ACTIVE")
    cadre = Classification.objects.get_or_create(classe="HC", defaults={"salaire": 0})[0]
    for n in (80, 81, 90):
        modele.objects.create(
            employee_id=f"0000{n}", first_name="Salarié", last_name=str(n), device_user_id=n, status="ACTIVE",
            factory=test_employee.factory, department=test_employee.department, section=test_employee.section,
            job_title=test_employee.job_title, classification=cadre if n == 90 else None,
        )
    NoPunchAssignment.objects.create(factory=test_employee.factory, email="rh@example.com")
    test_employee.refresh_from_db()
    return test_employee


def _pdf(nom="fiche.pdf", contenu=b"%PDF-1.4 fiche"):
    return SimpleUploadedFile(nom, contenu)


def _enregistrer(client, usine, matricules=("79",), pk=None, fichiers=None, jour=JOUR, fin="18:30", debut="16:30"):
    lignes = [m if isinstance(m, dict) else {"matricule": m} for m in matricules]
    corps = {
        "date": jour, "usine": usine.pk, "heure_debut": debut, "heure_fin": fin, "lignes": json.dumps(lignes),
    }
    fichiers = [_pdf()] if fichiers is None else fichiers
    if fichiers:
        corps["fichiers"] = fichiers
    if pk:
        return client.put(f"{BASE}autorisations/{pk}/", corps, format="multipart")
    return client.post(f"{BASE}autorisations/", corps, format="multipart")


def _api(hs, jour=JOUR):
    """hs : {id pointeuse: heures sup du jour} ; 0 = a pointé sans HS."""
    return Mock(json=lambda: {"employees": [
        {"user_id": uid, "days": [
            {"date": jour.isoformat(), "arrival": "07:20", "departure": "18:30", "overtime_hours": h}
        ]} for uid, h in hs.items()
    ]})


def _suivi(client, hs, jour=JOUR, vue="jour"):
    with patch(API, return_value=_api(hs, jour)):
        resp = client.get(f"{BASE}suivi/", {"date_from": jour, "date_to": jour, "vue": vue})
    assert resp.status_code == 200, resp.data
    return resp.data["lignes"]


# ---- saisie ----

def test_liste_enregistree_avec_nom_et_section(authenticated_client, hr_profile, salaries):
    resp = _enregistrer(authenticated_client, salaries.factory, ["79", {"matricule": "000080", "heure_fin": "19:30"}])
    assert resp.status_code == 201, resp.data
    detail = authenticated_client.get(f"{BASE}autorisations/{resp.data['id']}/").data
    lignes = {x["matricule"]: x for x in detail["lignes"]}
    assert lignes["000079"]["nom"] and lignes["000079"]["section"] == salaries.section.name
    assert (lignes["000079"]["heure_fin"], lignes["000080"]["heure_fin"]) == ("18:30", "19:30")
    chemin = PageAutorisation.objects.get().fichier.name
    assert chemin.startswith(f"prive/autorisations_hs/2026-12-15/{salaries.factory_id}/")


@pytest.mark.parametrize("matricules, message", [
    (["12345"], "inconnu"),
    (["90"], "Cadre"),
    (["79", "000079"], "double"),
])
def test_matricule_refuse(authenticated_client, hr_profile, salaries, matricules, message):
    resp = _enregistrer(authenticated_client, salaries.factory, matricules)
    assert resp.status_code == 400 and message in str(resp.data)
    assert not AutorisationHS.objects.exists()


def test_parti_refuse(authenticated_client, hr_profile, salaries):
    type(salaries).objects.filter(pk=salaries.pk).update(status="TERMINATED")
    assert "effectif" in str(_enregistrer(authenticated_client, salaries.factory).data)


def test_deux_listes_le_meme_jour(authenticated_client, hr_profile, salaries):
    assert _enregistrer(authenticated_client, salaries.factory).status_code == 201
    assert "autre liste" in str(_enregistrer(authenticated_client, salaries.factory).data)
    assert _enregistrer(authenticated_client, salaries.factory, debut="18:30", fin="19:30").status_code == 201


def test_autres_refus(authenticated_client, hr_profile, salaries):
    usine, loin = salaries.factory, timezone.localdate() + timedelta(days=60)
    assert "fichiers" in _enregistrer(authenticated_client, usine, fichiers=[]).data
    assert "heure_fin" in _enregistrer(authenticated_client, usine, fin="16:00").data
    assert "lignes" in _enregistrer(authenticated_client, usine, []).data
    assert "date" in _enregistrer(authenticated_client, usine, jour=loin).data
    assert "fichiers" in _enregistrer(authenticated_client, usine, fichiers=[_pdf("x.pdf", b"<html>")]).data


def test_verifier_ne_bloque_pas(authenticated_client, hr_profile, salaries):
    resp = authenticated_client.post(f"{BASE}verifier/", {
        "date": "2026-12-15", "usine": salaries.factory_id, "heure_debut": "16:30", "heure_fin": "18:30",
        "lignes": [{"matricule": "79"}, {"matricule": "999"}],
    }, format="json")
    assert [x["erreur"] for x in resp.data] == [None, "Matricule inconnu"]


def test_ajout_d_une_section_sans_les_cadres(authenticated_client, hr_profile, salaries):
    resp = authenticated_client.get(f"{BASE}salaries/", {"section": salaries.section_id})
    assert sorted(resp.data) == ["000079", "000080", "000081"]


def test_modification_et_historique(authenticated_client, hr_profile, salaries):
    pk = _enregistrer(authenticated_client, salaries.factory, ["79", "80"]).data["id"]
    resp = _enregistrer(
        authenticated_client, salaries.factory, [{"matricule": "79", "heure_fin": "19:00"}, "81"], pk=pk, fichiers=[],
    )
    assert resp.status_code == 200, resp.data
    modif, creation = authenticated_client.get(f"{BASE}autorisations/{pk}/historique/").data
    assert creation["changements"]["salaries"]["new"] == 2 and modif["auteur"]
    assert modif["changements"]["salaries_ajoutes"]["new"] == "000081"
    assert modif["changements"]["salaries_retires"]["old"] == "000080"
    assert "16:30 – 18:30 → 16:30 – 19:00" in modif["changements"]["horaires"]["new"]


def test_recherche(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory, ["80"])
    periode = {"date_from": "2026-12-01", "date_to": "2026-12-31"}

    def nombre(**filtres):
        return len(authenticated_client.get(f"{BASE}autorisations/", {**periode, **filtres}).data)

    assert nombre() == nombre(recherche="000080") == nombre(recherche="salarié 80") == 1
    assert nombre(departement=salaries.department.name) == nombre(usine=salaries.factory_id) == 1
    assert nombre(recherche="000081") == nombre(departement="Autre") == nombre(usine=0) == 0


def test_fiche_ouverte_et_derniere_fiche_gardee(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory)
    url = f"{BASE}pages/{PageAutorisation.objects.get().pk}/"
    assert b"".join(authenticated_client.get(url).streaming_content) == b"%PDF-1.4 fiche"
    assert authenticated_client.delete(url).status_code == 400


def test_suppression(authenticated_client, hr_profile, salaries, tmp_path, django_capture_on_commit_callbacks):
    pk = _enregistrer(authenticated_client, salaries.factory).data["id"]
    with django_capture_on_commit_callbacks(execute=True):
        assert authenticated_client.delete(f"{BASE}autorisations/{pk}/").status_code == 204
    assert not [f for f in tmp_path.rglob("*") if f.is_file()]
    assert "000079" in str(authenticated_client.get(f"{BASE}autorisations/{pk}/historique/").data[0])


def test_lecture_seule(authenticated_client, hr_profile, salaries):
    type(hr_profile).objects.filter(pk=hr_profile.pk).update(perm_heures_sup_write=False)
    assert authenticated_client.get(f"{BASE}autorisations/").status_code == 200
    assert _enregistrer(authenticated_client, salaries.factory).status_code == 403


# ---- rapprochement ----

@pytest.mark.parametrize("hs, statut, ecart", [
    ({79: 2.0}, "CONFORME", 0),
    ({79: 2.48}, "CONFORME", 29),
    ({79: 2.5}, "ECART", 30),
    ({79: 1.5}, "ECART", -30),
    ({79: 0}, "ECART", -120),
    ({}, "SANS_POINTAGE", -120),
])
def test_statuts(authenticated_client, hr_profile, salaries, hs, statut, ecart):
    _enregistrer(authenticated_client, salaries.factory)
    (ligne,) = _suivi(authenticated_client, hs)
    assert (ligne["statut"], ligne["ecart"]) == (statut, ecart)


def _permission(employe):
    ph = LeaveType.objects.get_or_create(code="PH", defaults={"name": "Permission en heure", "days_per_year": 0})[0]
    LeaveRequest.objects.create(
        employee=employe, leave_type=ph, start_date=JOUR, end_date=JOUR, days_requested=0,
        start_time=time(7, 30), end_time=time(11, 0),
    )


@pytest.mark.parametrize("hs, statut", [
    ({79: 0}, "PERMISSION"), ({}, "PERMISSION"), ({79: 2.0}, "CONFORME"), ({79: 4.0}, "ECART"),
])
def test_permission_en_heure(authenticated_client, hr_profile, salaries, hs, statut):
    _enregistrer(authenticated_client, salaries.factory)
    _permission(salaries)
    (ligne,) = _suivi(authenticated_client, hs)
    assert (ligne["statut"], ligne["permission"]) == (statut, "07:30 – 11:00")


def test_permission_comptee_dans_le_mois_mais_pas_dans_le_mail(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory)
    _permission(salaries)
    (ligne,) = _suivi(authenticated_client, {79: 0}, vue="mois")
    assert (ligne["PERMISSION"], ligne["ECART"]) == (1, 0)
    _mail({79: 0})
    assert mail.outbox == []


def test_marge_modifiable(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory)
    url = f"{BASE}reglages/"
    assert _suivi(authenticated_client, {79: 2.75})[0]["statut"] == "ECART"
    assert authenticated_client.put(url, {"marge": 60}, format="json").status_code == 200
    assert _suivi(authenticated_client, {79: 2.75})[0]["statut"] == "CONFORME"
    trace = AuditLog.objects.get(model_name="reglagehs")
    assert trace.changes == {"marge": {"old": 30, "new": 60}}
    for refus in ({"marge": 0}, {"marge": 241}, {}):
        assert authenticated_client.put(url, refus, format="json").status_code == 400
    type(hr_profile).objects.filter(pk=hr_profile.pk).update(perm_heures_sup_write=False)
    assert authenticated_client.put(url, {"marge": 30}, format="json").status_code == 403


def test_hs_sans_autorisation_hors_cadres(authenticated_client, hr_profile, salaries):
    lignes = _suivi(authenticated_client, {80: 1.0, 81: 0, 90: 3.0, 555: 1.0})
    assert [(x["matricule"], x["statut"]) for x in lignes] == [("000080", "NON_AUTORISE")]


def test_week_end_pause_retiree(authenticated_client, hr_profile, salaries):
    samedi = date(2026, 12, 12)
    _enregistrer(authenticated_client, salaries.factory, jour=samedi, debut="07:30", fin="16:30")
    (ligne,) = _suivi(authenticated_client, {79: 8.0}, samedi)
    assert (ligne["autorise"], ligne["statut"]) == (480, "CONFORME")


def test_journee_en_cours(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory, jour=timezone.localdate())
    (ligne,) = _suivi(authenticated_client, {}, timezone.localdate())
    assert (ligne["statut"], ligne["ecart"]) == ("A_VENIR", None)


def test_totaux_du_mois(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory)
    lignes = {x["matricule"]: x for x in _suivi(authenticated_client, {79: 2.0, 80: 1.0}, vue="mois")}
    assert (lignes["000079"]["autorise"], lignes["000079"]["pointe"]) == (120, 120)
    assert lignes["000080"]["NON_AUTORISE"] == 1


def test_pointages_indisponibles(authenticated_client, hr_profile, salaries):
    with patch(API, side_effect=requests.ConnectionError):
        resp = authenticated_client.get(f"{BASE}suivi/", {"date_from": JOUR, "date_to": JOUR})
    assert resp.status_code == 503


def test_export(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory)
    with patch(API, return_value=_api({79: 4.0})):
        resp = authenticated_client.get(f"{BASE}export/", {"date_from": JOUR, "date_to": JOUR})
    classeur = load_workbook(BytesIO(resp.content))
    assert classeur.sheetnames == ["Par salarié", "Détail par jour"]
    assert list(classeur["Détail par jour"].values)[1][-1] == "Écart d'heures"


# ---- mail ----

def _mail(hs, jour=JOUR, **options):
    with patch(API, return_value=_api(hs, jour)):
        call_command("send_overtime_check", date=JOUR + timedelta(days=1), **options)


def test_mail_anomalies(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory, ["79", "81"])
    _mail({79: 2.0, 80: 1.0})
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["rh@example.com"]
    corps = mail.outbox[0].body
    assert "Nombre : 2" in corps and "Autorisé sans pointage" in corps and "HS sans autorisation" in corps


def test_mail_rien_a_signaler(authenticated_client, hr_profile, salaries):
    _enregistrer(authenticated_client, salaries.factory)
    _mail({79: 2.0})
    assert mail.outbox == []


def test_mail_aucune_liste_saisie(salaries):
    _mail({79: 2.0, 80: 1.0})
    html = mail.outbox[0].alternatives[0][0]
    assert "aucune liste d'autorisation" in html and "000080" not in html


def test_mail_du_lundi_couvre_le_week_end(salaries):
    with patch(API, return_value=_api({})) as api:
        call_command("send_overtime_check", date=date(2026, 12, 14))
    params = api.call_args.kwargs["params"]
    assert (params["date_from"], params["date_to"]) == ("2026-12-11", "2026-12-13")


def test_mail_simulation_et_panne(salaries):
    _mail({79: 2.0}, simulation=True)
    with patch(API, side_effect=requests.ConnectionError), pytest.raises(CommandError):
        call_command("send_overtime_check", date=JOUR)
    assert mail.outbox == []
