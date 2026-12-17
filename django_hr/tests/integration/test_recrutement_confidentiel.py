"""Recrutements confidentiels : choix du DRH et accès réservé, partout."""
from datetime import timedelta

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from accounts.models import HRProfile
from audit_log.models import AuditLog
from recruitment.models import (
    Candidat, CompteRenduEntretienCadre, DemandeRecrutement, FicheTransparence, OffreRecrutement, ProcessusRecrutement,
    PublicationOffre,
)

pytestmark = pytest.mark.django_db

BASE = "/api/recruitment/"
# Tous les droits du recrutement, sauf les confidentiels
DROITS = {f"perm_recruitment_{d}": True for d in ("read", "write", "validate", "requests_read", "requests_write")}


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def profil(hr_profile):
    """L'utilisateur connecté : voit tous les recrutements, mais pas les confidentiels."""
    hr_profile.perm_recruitment_confidential = False
    hr_profile.save()
    return hr_profile


def changer(profil, **champs):
    HRProfile.objects.filter(pk=profil.pk).update(**champs)


@pytest.fixture
def collegue(db):
    return HRProfile.objects.create(auth_user_id=9001, username="collegue", email="collegue@example.com", **DROITS)


@pytest.fixture
def creer(test_factory, test_department, test_poste, collegue):
    def _creer(confidentiel=False, statut="VALIDEE", demandeur=collegue, **champs):
        return DemandeRecrutement.objects.create(
            type_recrutement="CADRE", demandeur=demandeur, matricule_demandeur="1", nom_demandeur="X",
            poste_demandeur="X", departement_demandeur="X", factory=test_factory, departement=test_department,
            poste=test_poste, nombre_cdi=1, date_prevue_recrutement=timezone.localdate() + timedelta(days=90),
            motif="RAJOUT", experience_professionnelle="x", competences_techniques="x", savoir_faire="x",
            savoir_etre="x", statut=statut, confidentiel=confidentiel, **champs,
        )
    return _creer


@pytest.fixture
def dossier(creer):
    """Un recrutement confidentiel complet."""
    demande = creer(confidentiel=True)
    offre = OffreRecrutement.objects.create(titre="Offre secrète")
    processus = ProcessusRecrutement.objects.create(demande=demande, offre=offre, etape_actuelle=2)
    candidat = Candidat.objects.create(
        processus=processus, nom="SECRET", prenom="Jean", date_candidature=timezone.localdate(),
        cv=SimpleUploadedFile("cv.pdf", b"%PDF"),
    )
    PublicationOffre.objects.create(processus=processus, canal="Site", date_publication=timezone.localdate())
    FicheTransparence.objects.create(
        processus=processus, date_fiche=timezone.localdate(), lieu=FicheTransparence.Lieu.values[0],
        fichier=SimpleUploadedFile("fiche.pdf", b"%PDF"),
    )
    return candidat


LISTES = ("demandes", "processus", "candidats", "offres", "publications", "fiches-transparence")


def nombres(client):
    resultat = {}
    for nom in LISTES:
        data = client.get(f"{BASE}{nom}/").data
        resultat[nom] = len(data["results"] if isinstance(data, dict) else data)
    return resultat


# ---- choix du DRH ----

@pytest.mark.parametrize("corps", [{}, {"confidentiel": None}, {"confidentiel": "oui"}])
def test_choix_obligatoire(authenticated_client, profil, creer, corps):
    changer(profil, is_director=True)
    demande = creer(statut="EN_ATTENTE_DRH")
    resp = authenticated_client.post(f"{BASE}demandes/{demande.pk}/approuver-drh/", corps, format="json")
    assert resp.status_code == 400 and "confidentiel" in resp.data
    demande.refresh_from_db()
    assert demande.statut == "EN_ATTENTE_DRH" and not ProcessusRecrutement.objects.exists()


@pytest.mark.parametrize("choix", [True, False])
def test_approbation(authenticated_client, profil, creer, choix):
    changer(profil, is_director=True)
    demande = creer(statut="EN_ATTENTE_DRH")
    resp = authenticated_client.post(
        f"{BASE}demandes/{demande.pk}/approuver-drh/", {"confidentiel": choix}, format="json",
    )
    assert resp.status_code == 200, resp.data
    demande.refresh_from_db()
    assert demande.statut == "VALIDEE" and demande.confidentiel is choix


def test_seul_le_drh_change_le_choix(authenticated_client, profil, creer):
    demande = creer(demandeur=profil)
    url = f"{BASE}demandes/{demande.pk}/"
    assert authenticated_client.post(f"{url}confidentialite/", {"confidentiel": True}, format="json").status_code == 403
    authenticated_client.patch(url, {"confidentiel": True}, format="json")
    demande.refresh_from_db()
    assert demande.confidentiel is False

    changer(profil, is_director=True)
    resp = authenticated_client.post(f"{url}confidentialite/", {"confidentiel": True}, format="json")
    assert resp.status_code == 200, resp.data
    demande.refresh_from_db()
    assert demande.confidentiel is True
    assert AuditLog.objects.filter(changes__confidentiel__new=True, action="UPDATE").count() == 1


def test_choix_impossible_avant_l_approbation(authenticated_client, profil, creer):
    changer(profil, is_director=True)
    url = f"{BASE}demandes/{creer(statut='EN_ATTENTE').pk}/confidentialite/"
    assert authenticated_client.post(url, {"confidentiel": True}, format="json").status_code == 409


def test_liste_des_personnes_ayant_acces(authenticated_client, profil, collegue, creer):
    changer(profil, is_director=True)
    HRProfile.objects.create(auth_user_id=9002, username="droit", perm_recruitment_confidential=True)
    HRProfile.objects.create(auth_user_id=9003, username="responsable", is_recruitment_responsible=True, email="r@example.com")
    HRProfile.objects.create(auth_user_id=9004, username="autre", **DROITS)
    data = authenticated_client.get(f"{BASE}demandes/{creer().pk}/confidentialite/").data
    assert {a["nom"] for a in data["acces"]} == {profil.username, "droit", "collegue"}
    assert data["responsable_sans_acces"] == "responsable"


# ---- accès ----

def test_masque_partout_sans_le_droit(authenticated_client, profil, dossier):
    assert set(nombres(authenticated_client).values()) == {0}
    demande = dossier.processus.demande
    for url in (f"demandes/{demande.pk}/", f"processus/{dossier.processus_id}/", f"candidats/{dossier.pk}/",
                f"processus/{dossier.processus_id}/fichier-suivi-excel/", f"mes-comptes-rendus/{dossier.pk}/cv/"):
        assert authenticated_client.get(BASE + url).status_code == 404, url


def test_visible_avec_le_droit(authenticated_client, profil, dossier):
    changer(profil, perm_recruitment_confidential=True)
    assert set(nombres(authenticated_client).values()) == {1}


def test_le_droit_ouvre_les_autres_departements(authenticated_client, profil, dossier, creer):
    """Sans « voir tout », le droit ouvre les confidentiels, pas les normaux des autres."""
    changer(profil, perm_recruitment_confidential=True, perm_recruitment_validate=False)
    creer()
    assert nombres(authenticated_client)["demandes"] == 1


def test_visible_par_le_directeur(authenticated_client, profil, dossier):
    changer(profil, is_director=True)
    assert set(nombres(authenticated_client).values()) == {1}


def test_demandeur_voit_sa_demande_et_pas_les_autres(authenticated_client, profil, dossier, creer):
    demande = dossier.processus.demande
    DemandeRecrutement.objects.filter(pk=demande.pk).update(demandeur=profil)
    creer(confidentiel=True)
    assert set(nombres(authenticated_client).values()) == {1}


def test_meme_departement_ne_suffit_pas(authenticated_client, profil, dossier, creer):
    changer(profil, perm_recruitment_validate=False, department=dossier.processus.demande.departement)
    creer()
    assert nombres(authenticated_client)["demandes"] == 1


def test_recrutement_normal_inchange(authenticated_client, profil, dossier):
    DemandeRecrutement.objects.update(confidentiel=False)
    assert set(nombres(authenticated_client).values()) == {1}


def test_ajout_de_candidat_refuse(authenticated_client, profil, dossier):
    corps = {"processus": dossier.processus_id, "nom": "A", "prenom": "B", "date_candidature": timezone.localdate()}
    resp = authenticated_client.post(f"{BASE}candidats/", corps, format="json")
    assert resp.status_code == 400 and "processus" in resp.data
    changer(profil, perm_recruitment_confidential=True)
    assert authenticated_client.post(f"{BASE}candidats/", corps, format="json").status_code == 201


def test_redacteur_garde_son_candidat_seulement(authenticated_client, profil, dossier):
    autre = Candidat.objects.create(processus=dossier.processus, nom="AUTRE", prenom="B",
                                    date_candidature=timezone.localdate())
    CompteRenduEntretienCadre.objects.bulk_create([
        CompteRenduEntretienCadre(candidat=c, reference=f"CR-{c.pk}") for c in (dossier, autre)
    ])
    assert authenticated_client.get(f"{BASE}comptes-rendus-cadres/").data == []
    dossier.redacteurs_compte_rendu.add(profil)
    data = authenticated_client.get(f"{BASE}comptes-rendus-cadres/").data
    assert [c["candidat"] for c in data] == [dossier.pk]
    assert authenticated_client.get(f"{BASE}mes-comptes-rendus/{dossier.pk}/cv/").status_code == 200
    assert nombres(authenticated_client)["candidats"] == 0


def test_tableau_de_bord(authenticated_client, profil, dossier, creer):
    ProcessusRecrutement.objects.create(demande=creer())
    url = f"{BASE}demandes/tableau-de-bord/"

    def totaux():
        data = authenticated_client.get(url).data
        return data["indicateurs"]["total_demandes"], sum(p["effectif"] for p in data["synthese"]["postes_ouverts"])

    assert totaux() == (1, 1)
    changer(profil, perm_recruitment_confidential=True)
    assert totaux() == (2, 2)


def test_journal(authenticated_client, profil, dossier):
    changer(profil, perm_recruitment_confidential=True)
    for nom in ("GARDE", "SUPPRIME"):
        pk = authenticated_client.post(f"{BASE}candidats/", {
            "processus": dossier.processus_id, "nom": nom, "prenom": "B", "date_candidature": timezone.localdate(),
        }, format="json").data["id"]
    assert authenticated_client.delete(f"{BASE}candidats/{pk}/").status_code == 204

    def lignes():
        data = authenticated_client.get("/api/audit/logs/").data
        return len(data["results"] if isinstance(data, dict) else data)

    assert lignes() == 3
    changer(profil, perm_recruitment_confidential=False)
    assert lignes() == 0


@pytest.mark.parametrize("droit, envoye", [(False, 0), (True, 1)])
def test_mail_au_responsable(creer, settings, droit, envoye):
    settings.FRONTEND_URL = "http://test"
    from recruitment.emails import notifier_processus_recrutement_cree
    HRProfile.objects.create(auth_user_id=9005, username="resp", email="resp@example.com",
                             is_recruitment_responsible=True, perm_recruitment_confidential=droit)
    notifier_processus_recrutement_cree(ProcessusRecrutement.objects.create(demande=creer(confidentiel=True)))
    assert len(mail.outbox) == envoye


def test_fichier_au_nom_impossible_a_deviner(dossier):
    nom = dossier.processus.fiches_transparence.get().fichier.name
    assert nom.startswith("recruitment/transparence/") and nom.endswith("/fiche.pdf")
    assert len(nom.split("/")[2]) == 32
