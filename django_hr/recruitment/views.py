import re
from collections import defaultdict
from io import BytesIO

from rest_framework.viewsets import ModelViewSet

from .emails import (
    notifier_decision_demande,
    notifier_nouvelle_demande,
    notifier_validation_directeur_au_drh,
    envoyer_compte_rendu_cadre,
    notifier_services_preparation_cadre,
    envoyer_documents_onboarding_cadre,
    notifier_processus_recrutement_cree,
    envoyer_email,
    envoyer_invitation_entretien,
    notifier_compte_rendu_a_faire,
    preparer_annulation_entretien,
)

from django.core.exceptions import (
    ValidationError as DjangoValidationError,
    ImproperlyConfigured
)
from django.db import transaction, close_old_connections 
import json
import mimetypes
import os

from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from django_filters.rest_framework import (
    DjangoFilterBackend,
)


from .services.compte_rendu_pdf import (
    generer_pdf_compte_rendu,
)

from .services.preparation_embauche import (
    creer_taches_preparation_cadre,
    supprimer_taches_si_non_retenu,
)

from .services.fiche_poste import generer_fiche_poste

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from rest_framework import (
    filters,
    serializers as drf_serializers,
    status,
    viewsets,
)

from rest_framework.exceptions import PermissionDenied, ValidationError

from rest_framework.decorators import action

from rest_framework.parsers import (
    FormParser,
    JSONParser,
    MultiPartParser,
)

from rest_framework.response import Response

from accounts.permissions import get_hr_profile
from audit_log.utils import diff_dict, log_action, snapshot

from .models import (
    DemandeRecrutement,
    ProcessusRecrutement,
    OffreRecrutement,
    PublicationOffre,
    FicheTransparence,
    Candidat,
    RetourRHCandidat,
    DocumentCandidat,
    Embauche,
    CompteRenduEntretienCadre,
    TachePreparationEmbauche,
    DesistementEmbauche,
    TACHES_PREPARATION_CADRE,
)

from .permissions import (
    PermissionRecrutement,
    PermissionRecrutementLecture,
    PermissionCompteRendu,
    acces_recrutement_complet,
    PermissionDemandeRecrutement,
    PermissionDirecteurRecrutement,
    PermissionDRHRecrutement,
    PermissionProprietaireDemande,
    CHEMINS_DEMANDE,
    filtrer_confidentiels,
    filtrer_offres_confidentielles,
    filtrer_perimetre_recrutement,
)

from .serializers import (
    DemandeRecrutementSerializer,
    ProcessusRecrutementSerializer,
    OffreRecrutementSerializer,
    PublicationOffreSerializer,
    FicheTransparenceSerializer,
    CandidatSerializer,
    RetourRHCandidatSerializer,
    DocumentCandidatSerializer,
    EmbaucheSerializer,
    DesistementEmbaucheSerializer,
    CompteRenduEntretienCadreSerializer,
    TachePreparationEmbaucheSerializer,
    creer_employe_depuis_embauche,
    DOCUMENTS_RH_PAR_DEFAUT,
)

from datetime import datetime, time

from django.db.models import (
    Count,
    F,
    IntegerField,
    Max,
    Q,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, ExtractMonth
from django.utils.timezone import make_aware


SITE_TOUS = "Tous sites"


def date_cloture_affichee(processus, desistements):
    """
    Même règle que la liste des processus : la clôture après reprise
    si un désistement a relancé le recrutement, sinon la première
    clôture (avant désistement), sinon la date de clôture du processus.
    """
    for desistement in reversed(desistements):
        if (
            desistement["relancer_recrutement"]
            and desistement["date_nouvelle_cloture"]
        ):
            return desistement["date_nouvelle_cloture"]

    for desistement in desistements:
        if desistement["date_cloture_initiale"]:
            return desistement["date_cloture_initiale"]

    return processus.date_cloture


def synthese_par_site(request, debut, fin):
    """
    Synthèse du tableau de bord, par site :
    - ouvertures : effectif demandé des processus dont la demande
      date de la période ;
    - effectif en cours / reste à recruter : tous les processus non
      clôturés aujourd'hui, quelle que soit leur date d'ouverture ;
    - volume clôturé : recrutés des processus clôturés sur la période.
    Et la liste des postes ouverts sur la période (statut actuel).
    """
    processus_liste = list(
        filtrer_perimetre_recrutement(
            request,
            ProcessusRecrutement.objects.select_related(
                "demande__factory",
                "demande__departement",
                "demande__poste",
            ),
            prefixe="demande__",
        )
    )
    ids = [processus.pk for processus in processus_liste]

    recrutes = dict(
        Candidat.objects
        .filter(
            processus_id__in=ids,
            statut=Candidat.Statut.EMBAUCHE,
        )
        .values("processus_id")
        .annotate(nombre=Count("id"))
        .values_list("processus_id", "nombre")
    )

    desistements = defaultdict(list)
    for desistement in (
        DesistementEmbauche.objects
        .filter(embauche__candidat__processus_id__in=ids)
        .order_by("date_enregistrement", "pk")
        .values(
            "embauche__candidat__processus_id",
            "relancer_recrutement",
            "date_cloture_initiale",
            "date_nouvelle_cloture",
        )
    ):
        desistements[
            desistement["embauche__candidat__processus_id"]
        ].append(desistement)

    sites = defaultdict(
        lambda: {
            "ouvertures": 0,
            "effectif_en_cours": 0,
            "reste_a_recruter": 0,
            "volume_cloture": 0,
        }
    )
    postes = defaultdict(int)

    for processus in processus_liste:
        demande = processus.demande
        site = (
            demande.factory.name
            if demande.factory_id
            else SITE_TOUS
        )
        effectif = demande.nombre_total
        nombre_recrute = recrutes.get(processus.pk, 0)
        cloture = (
            processus.statut
            == ProcessusRecrutement.Statut.CLOTURE
        )

        if (
            demande.date_creation
            and debut <= demande.date_creation < fin
        ):
            sites[site]["ouvertures"] += effectif
            postes[
                (
                    site,
                    (
                        demande.departement.name
                        if demande.departement_id
                        else "Non renseigné"
                    ),
                    (
                        demande.poste.name
                        if demande.poste_id
                        else "Poste non renseigné"
                    ),
                    processus.get_statut_display(),
                )
            ] += effectif

        if not cloture:
            sites[site]["effectif_en_cours"] += effectif
            sites[site]["reste_a_recruter"] += max(
                effectif - nombre_recrute,
                0,
            )
        else:
            date_cloture = date_cloture_affichee(
                processus,
                desistements.get(processus.pk, []),
            )
            if date_cloture and debut <= date_cloture < fin:
                sites[site]["volume_cloture"] += nombre_recrute

    def ordre_site(nom):
        # « Tous sites » en dernier, puis ordre alphabétique
        return (nom == SITE_TOUS, nom.lower())

    return {
        "sites": [
            {"site": nom, **valeurs}
            for nom, valeurs in sorted(
                sites.items(),
                key=lambda item: ordre_site(item[0]),
            )
            if any(valeurs.values())
        ],
        "postes_ouverts": [
            {
                "site": site,
                "departement": departement,
                "poste": poste,
                "statut": statut,
                "effectif": effectif,
            }
            for (site, departement, poste, statut), effectif in sorted(
                postes.items(),
                key=lambda item: (
                    ordre_site(item[0][0]),
                    item[0][1].lower(),
                    item[0][2].lower(),
                    item[0][3],
                ),
            )
        ],
    }


NOMS_MOIS_MINUSCULES = [
    "janvier", "février", "mars", "avril", "mai", "juin", "juillet",
    "août", "septembre", "octobre", "novembre", "décembre",
]


def ecrire_tableau_synthese(feuille, ligne, titre, entetes, lignes, total,
                            colonnes_nombres, largeurs):
    """
    Écrit un tableau à partir de la ligne donnée (titre, en-tête bleu
    foncé, lignes alternées, total) et renvoie la ligne suivante libre.
    """
    bleu_fonce = "1F2A44"
    bordure = Border(bottom=Side(style="thin", color="D9DEE7"))

    def ecrire(numero, valeurs, police=None, fond=None):
        for colonne, valeur in enumerate(valeurs, start=1):
            if isinstance(valeur, str) and valeur[:1] in ("=", "+", "-", "@"):
                valeur = " " + valeur
            cellule = feuille.cell(row=numero, column=colonne, value=valeur)
            cellule.alignment = Alignment(
                horizontal=(
                    "right" if colonne - 1 in colonnes_nombres else "left"
                ),
                vertical="center",
                wrap_text=True,
            )
            cellule.border = bordure
            if police:
                cellule.font = police
            if fond:
                cellule.fill = PatternFill("solid", fgColor=fond)
            largeurs[colonne] = max(
                largeurs.get(colonne, 0),
                len(str(valeur if valeur is not None else "")),
            )

    titre_cellule = feuille.cell(row=ligne, column=1, value=titre)
    titre_cellule.font = Font(bold=True, size=14, color=bleu_fonce)
    feuille.row_dimensions[ligne].height = 24
    ligne += 2

    ecrire(ligne, entetes, Font(bold=True, color="FFFFFF"), bleu_fonce)
    feuille.row_dimensions[ligne].height = 30
    ligne += 1

    for numero, valeurs in enumerate(lignes):
        ecrire(ligne, valeurs, fond="EEF2F7" if numero % 2 == 0 else None)
        ligne += 1

    ecrire(ligne, total, Font(bold=True), "DCE6F1")
    return ligne + 3


def date_cloture_par_embauches(processus):
    """
    Date de clôture d'un recrutement : la date d'embauche (début du contrat)
    la plus récente parmi les embauches confirmées, hors désistements.
    Midi heure locale, pour rester sur le bon jour quel que soit le fuseau.
    Sans embauche confirmée, on garde la date du jour.
    """
    derniere_embauche = (
        Embauche.objects
        .filter(
            candidat__processus=processus,
            date_confirmation__isnull=False,
            desistement__isnull=True,
        )
        .aggregate(derniere=Max("date_debut_contrat"))["derniere"]
    )

    if not derniere_embauche:
        return timezone.now()

    return make_aware(datetime.combine(derniere_embauche, time(12, 0)))


def remplir_feuille_export(feuille, titre, entetes, lignes, total, colonnes_nombres):
    """
    Export Excel de la liste des processus : titre, en-tête bleu foncé,
    lignes alternées et ligne de total (même présentation que les synthèses).
    """
    bleu_fonce = "1F2A44"
    gris_ligne = "EEF2F7"
    bleu_total = "DCE6F1"
    bordure = Border(bottom=Side(style="thin", color="D9DEE7"))
    nombre_colonnes = len(entetes)

    feuille.title = re.sub(r"[\[\]:*?/\\]", "", titre)[:31] or "Export"
    feuille.sheet_view.showGridLines = False

    feuille.append([titre])
    feuille.cell(row=1, column=1).font = Font(bold=True, size=14, color=bleu_fonce)
    feuille.row_dimensions[1].height = 24
    feuille.append([])

    def alignement(index_colonne):
        if index_colonne in colonnes_nombres:
            return Alignment(horizontal="right", vertical="center")
        return Alignment(horizontal="left", vertical="center", wrap_text=True)

    feuille.append(entetes)
    for index, cellule in enumerate(feuille[3]):
        cellule.font = Font(bold=True, color="FFFFFF")
        cellule.fill = PatternFill("solid", fgColor=bleu_fonce)
        cellule.alignment = alignement(index)
    feuille.row_dimensions[3].height = 20

    largeurs = [len(entete) for entete in entetes]

    def valeur_cellule(valeur):
        # Nombres gardés tels quels ; texte jamais interprété comme formule
        if isinstance(valeur, bool) or valeur is None:
            return "" if valeur is None else ("Oui" if valeur else "Non")
        if isinstance(valeur, (int, float)):
            return valeur
        texte = str(valeur)[:500]
        return " " + texte if texte.startswith("=") else texte

    def ajouter_ligne(valeurs, fond=None, gras=False):
        valeurs = [valeur_cellule(valeur) for valeur in list(valeurs)[:nombre_colonnes]]
        valeurs += [""] * (nombre_colonnes - len(valeurs))
        feuille.append(valeurs)
        for index, cellule in enumerate(feuille[feuille.max_row]):
            cellule.alignment = alignement(index)
            cellule.border = bordure
            if fond:
                cellule.fill = PatternFill("solid", fgColor=fond)
            if gras:
                cellule.font = Font(bold=True)
            largeurs[index] = max(largeurs[index], len(str(valeurs[index] or "")))

    for numero, ligne in enumerate(lignes):
        if isinstance(ligne, list):
            ajouter_ligne(ligne, fond=gris_ligne if numero % 2 == 0 else None)

    if isinstance(total, list):
        ajouter_ligne(total, fond=bleu_total, gras=True)

    for index, largeur in enumerate(largeurs, start=1):
        feuille.column_dimensions[get_column_letter(index)].width = min(max(largeur + 4, 10), 45)

    feuille.freeze_panes = "A4"


# Tableau de bord : causes de l'écart (postes demandés non encore recrutés),
# dans l'ordre d'affichage.
CAUSES_ECART = [
    ("PAS_COMMENCE", "Recrutement pas commencé"),
    ("EN_COURS", "Recrutement en cours"),
    ("EN_PAUSE", "Recrutement en pause"),
    ("A_CONFIRMER", "Candidat retenu, embauche pas encore confirmée"),
    ("CONFIRME_APRES", "Embauche confirmée après le trimestre"),
    ("CLOTURE", "Recrutement clôturé sans pourvoir tous les postes"),
]


def explication_ecart(demandes, ecart_par_departement, debut, fin):
    """
    Explique l'écart du tableau de bord, demande par demande.

    Pour chaque demande du trimestre, les postes pas encore recrutés sur le
    trimestre sont rangés par cause. Seuls les départements qui ont un écart
    sont pris en compte. Si un département a reçu d'autres embauches sur le
    trimestre (demande plus ancienne, ou plus d'embauches que demandé sur une
    autre demande), elles réduisent son écart : c'est la ligne
    « compensation ». Ainsi, la somme des causes moins la compensation est
    égale à l'écart total affiché.
    """
    prefixe = "processus__candidats__embauche"
    demandes = (
        demandes
        .filter(departement_id__in=[
            dep for dep, ecart in ecart_par_departement.items() if ecart > 0
        ])
        .select_related("departement__factory", "poste", "processus")
        .annotate(
            confirmes_trimestre=Count(
                f"{prefixe}__id",
                filter=Q(**{
                    f"{prefixe}__date_confirmation__gte": debut,
                    f"{prefixe}__date_confirmation__lt": fin,
                }),
                distinct=True,
            ),
            confirmes_apres=Count(
                f"{prefixe}__id",
                filter=Q(**{f"{prefixe}__date_confirmation__gte": fin}),
                distinct=True,
            ),
            a_confirmer=Count(
                f"{prefixe}__id",
                filter=Q(**{f"{prefixe}__date_confirmation__isnull": True}),
                distinct=True,
            ),
        )
        .order_by("reference")
    )

    causes = {code: [] for code, _ in CAUSES_ECART}
    restants_par_departement = {}

    for demande in demandes:
        restants = max(
            demande.nombre_cdi + demande.nombre_cdd - demande.confirmes_trimestre,
            0,
        )
        if not restants:
            continue
        restants_par_departement[demande.departement_id] = (
            restants_par_departement.get(demande.departement_id, 0) + restants
        )

        try:
            processus = demande.processus
        except ProcessusRecrutement.DoesNotExist:
            processus = None

        repartition = []
        a_confirmer = min(demande.a_confirmer, restants)
        if a_confirmer:
            repartition.append(("A_CONFIRMER", a_confirmer))
            restants -= a_confirmer
        confirmes_apres = min(demande.confirmes_apres, restants)
        if confirmes_apres:
            repartition.append(("CONFIRME_APRES", confirmes_apres))
            restants -= confirmes_apres
        if restants:
            statut = processus.statut if processus else "PAS_COMMENCE"
            if statut == ProcessusRecrutement.Statut.RELANCE_DESISTEMENT:
                statut = "EN_COURS"
            repartition.append((statut, restants))

        departement = demande.departement
        for code, nombre in repartition:
            causes[code].append({
                "demande_id": demande.id,
                "reference": demande.reference,
                "departement": (
                    f"{departement.factory.name} / {departement.name}"
                    if departement else "Département non renseigné"
                ),
                "poste": str(demande.poste) if demande.poste_id else "",
                "postes_demandes": demande.nombre_cdi + demande.nombre_cdd,
                "postes": nombre,
                "etape": (
                    processus.libelle_etape_actuelle
                    if processus and code == "EN_COURS" else ""
                ),
                "motif_pause": (
                    processus.motif_pause
                    if processus and code == "EN_PAUSE" else ""
                ),
            })

    compensation = sum(
        max(restants - ecart_par_departement.get(dep, 0), 0)
        for dep, restants in restants_par_departement.items()
    )

    return {
        "causes": [
            {
                "code": code,
                "libelle": libelle,
                "postes": sum(item["postes"] for item in causes[code]),
                "demandes": causes[code],
            }
            for code, libelle in CAUSES_ECART
            if causes[code]
        ],
        "compensation": compensation,
    }


def lire_emails_participants(valeur, obligatoire=True):
    """
    Emails des participants à l'entretien cadre : liste, ou texte
    séparé par des virgules, points-virgules ou retours à la ligne.
    Au moins une adresse, toutes valides ; doublons retirés.
    """
    from django.core.validators import validate_email

    if isinstance(valeur, str):
        valeur = valeur.replace(";", ",").replace("\n", ",").split(",")

    emails = []

    for email in valeur or []:
        email = str(email).strip().lower()

        if email and email not in emails:
            emails.append(email)

    if obligatoire and not emails:
        raise drf_serializers.ValidationError({
            "emails_participants": (
                "Indiquez l'email d'au moins un participant : "
                "il recevra la demande de compte rendu."
            )
        })

    invalides = []

    for email in emails:
        try:
            validate_email(email)
        except DjangoValidationError:
            invalides.append(email)

    if invalides:
        raise drf_serializers.ValidationError({
            "emails_participants": (
                "Adresse(s) invalide(s) : " + ", ".join(invalides)
            )
        })

    return emails


def email_profil(profil):
    """Adresse d'un profil RH (email, ou username s'il en est une)."""
    if not profil:
        return ""

    email = (profil.email or "").strip().lower()

    if not email and "@" in (profil.username or ""):
        email = profil.username.strip().lower()

    return email


def noms_profils(profils):
    """
    Nom affiché de chaque profil RH ({id: nom}), retrouvé dans la
    fiche employé par l'email, sinon le username.
    """
    from employees.models import Employee

    employes = {}

    for email, prenom, nom in (
        Employee.objects
        .exclude(email__isnull=True)
        .exclude(email="")
        .values_list("email", "first_name", "last_name")
    ):
        employes[email.strip().lower()] = " ".join(
            partie for partie in [prenom, nom] if partie
        )

    noms = {}

    for profil in profils:
        email = email_profil(profil)
        nom = employes.get(email, "")

        if not nom and profil.username and "@" not in profil.username:
            debut = f"{profil.username.strip().lower()}@"
            trouves = [
                valeur for cle, valeur in employes.items()
                if cle.startswith(debut)
            ]
            if len(trouves) == 1:
                nom = trouves[0]

        noms[profil.pk] = nom or profil.username

    return noms


def lire_confidentiel(request):
    """Choix obligatoire du DRH : true ou false, jamais deviné."""
    valeur = request.data.get("confidentiel")

    if not isinstance(valeur, bool):
        raise ValidationError({
            "confidentiel": ["Choisissez « Normal » ou « Confidentiel »."]
        })

    return valeur


def acces_confidentiel(demande):
    """
    Personnes ayant accès à la demande si elle est confidentielle, et
    responsable du recrutement s'il n'en fait pas partie.
    """
    from accounts.models import HRProfile

    actifs = list(HRProfile.objects.filter(is_active=True))
    noms = noms_profils(actifs)
    acces = []
    responsable_sans_acces = None

    for profil in actifs:
        if profil.is_director:
            motif = "Directeur RH"
        elif profil.pk == demande.demandeur_id:
            motif = "Demandeur"
        elif profil.perm_recruitment_confidential:
            motif = "Droit « Recrutements confidentiels »"
        else:
            if profil.is_recruitment_responsible:
                responsable_sans_acces = noms[profil.pk]
            continue

        acces.append({"id": profil.pk, "nom": noms[profil.pk], "motif": motif})

    acces.sort(key=lambda a: (a["nom"] or "").lower())

    return {
        "acces": acces,
        "responsable_sans_acces": responsable_sans_acces,
    }


def lire_redacteurs_compte_rendu(valeur, obligatoire=True):
    """
    Rédacteurs du compte rendu choisis à la planification :
    liste d'identifiants de profils RH actifs, chacun avec un email.
    """
    from accounts.models import HRProfile

    # Envoi multipart (avec le CV) : la liste arrive en JSON.
    if isinstance(valeur, str):
        try:
            valeur = json.loads(valeur or "[]")
        except ValueError:
            raise drf_serializers.ValidationError({
                "redacteurs": "Rédacteur invalide."
            })

    if not isinstance(valeur, (list, tuple)):
        valeur = [valeur] if valeur else []

    identifiants = []

    for identifiant in valeur or []:
        try:
            identifiant = int(identifiant)
        except (TypeError, ValueError):
            raise drf_serializers.ValidationError({
                "redacteurs": "Rédacteur invalide."
            })

        if identifiant not in identifiants:
            identifiants.append(identifiant)

    if obligatoire and not identifiants:
        raise drf_serializers.ValidationError({
            "redacteurs": (
                "Choisissez au moins un rédacteur : il recevra "
                "la demande de compte rendu."
            )
        })

    profils = list(
        HRProfile.objects.filter(pk__in=identifiants, is_active=True)
    )

    if len(profils) != len(identifiants):
        raise drf_serializers.ValidationError({
            "redacteurs": "Un rédacteur choisi n'existe pas ou est inactif."
        })

    sans_email = [p.username for p in profils if not email_profil(p)]

    if sans_email:
        raise drf_serializers.ValidationError({
            "redacteurs": (
                "Pas d'adresse email dans le profil de : "
                + ", ".join(sans_email)
            )
        })

    return profils


EXTENSIONS_CV = {".pdf", ".doc", ".docx", ".png", ".jpg", ".jpeg"}
TAILLE_MAX_CV = 10 * 1024 * 1024


def lire_cv(fichier):
    """CV joint à la planification : PDF, Word ou image, 10 Mo au plus."""
    if not fichier:
        return None

    extension = os.path.splitext(fichier.name)[1].lower()

    if extension not in EXTENSIONS_CV:
        raise drf_serializers.ValidationError({
            "cv": (
                "Le CV doit être un fichier PDF, Word (.doc, .docx) "
                "ou une image (.png, .jpg, .jpeg)."
            )
        })

    if fichier.size > TAILLE_MAX_CV:
        raise drf_serializers.ValidationError({
            "cv": "Le CV ne doit pas dépasser 10 Mo."
        })

    return fichier


def candidat_pour_redacteur(candidat, profil=None):
    """
    Informations du candidat utiles au rédacteur du compte rendu.
    « À rédiger » est propre à chaque personne : dès qu'elle a soumis
    sa partie, le compte rendu passe dans ses « Envoyés », même si
    l'autre partie n'est pas encore soumise.
    """
    compte_rendu = getattr(candidat, "compte_rendu_cadre", None)
    demande = candidat.processus.demande
    partie_soumise = bool(compte_rendu and compte_rendu.a_soumis(profil))

    return {
        "id": candidat.pk,
        "nom": candidat.nom,
        "prenom": candidat.prenom,
        "nom_complet": candidat.nom_complet,
        "email": candidat.email,
        "telephone": candidat.telephone,
        "poste_nom": demande.poste.name if demande.poste else "",
        "reference_processus": demande.reference,
        "date_entretien_prevue": candidat.date_entretien_prevue,
        "date_entretien_realisee": candidat.date_entretien_realisee,
        "statut": candidat.statut,
        "statut_libelle": candidat.get_statut_display(),
        "compte_rendu_id": compte_rendu.pk if compte_rendu else None,
        "compte_rendu_statut": (
            compte_rendu.statut if compte_rendu else None
        ),
        "a_rediger": entretien_a_rediger(candidat) and not partie_soumise,
        "partie_soumise_par_moi": partie_soumise,
        "cv_nom": (
            (candidat.cv_nom_original or "CV") if candidat.cv else None
        ),
    }


def entretien_a_rediger(candidat):
    """
    Compte rendu à rédiger : entretien réalisé (ou date prévue
    passée) et compte rendu pas encore envoyé.
    """
    if candidat.statut in [
        Candidat.Statut.ENTRETIEN_REALISE,
        Candidat.Statut.COMPTE_RENDU_BROUILLON,
    ]:
        return True

    return bool(
        candidat.statut == Candidat.Statut.ENTRETIEN_PLANIFIE
        and candidat.date_entretien_prevue
        and candidat.date_entretien_prevue <= timezone.now()
    )


def valeur_audit(valeur):
    """Valeur enregistrable dans le journal (JSON) : fichiers, objets
    liés et listes deviennent du texte ou des identifiants."""
    if valeur is None or isinstance(valeur, (str, int, float, bool)):
        return valeur
    if isinstance(valeur, (list, tuple, set)):
        return [valeur_audit(element) for element in valeur]
    if isinstance(valeur, dict):
        return {cle: valeur_audit(element) for cle, element in valeur.items()}
    if hasattr(valeur, "pk"):
        return valeur.pk
    if hasattr(valeur, "isoformat"):
        return valeur.isoformat()
    if hasattr(valeur, "name") and hasattr(valeur, "storage"):
        return valeur.name or ""
    return str(valeur)


def instantane_audit(instance):
    """Champs de l'objet, prêts à être comparés avant / après."""
    return {
        cle: valeur_audit(valeur)
        for cle, valeur in snapshot(instance).items()
    }


class RecrutementsConfidentiels:
    """
    Masque les objets des recrutements confidentiels, en lecture comme en
    écriture : un identifiant masqué est traité comme inexistant.
    """

    # Chemin de l'objet vers sa demande, ex. « processus__demande__ »
    chemin_demande = None
    # Champ contenant l'identifiant du candidat, quand ses rédacteurs
    # de compte rendu gardent l'accès
    champ_candidat = None

    def get_queryset(self):
        queryset = super().get_queryset()

        if self.chemin_demande is None:
            return queryset

        return filtrer_confidentiels(
            self.request, queryset, self.chemin_demande, self.champ_candidat,
        )

    def get_serializer(self, *args, **kwargs):
        serializer = super().get_serializer(*args, **kwargs)
        champs = getattr(serializer, "fields", {}) if "data" in kwargs else {}

        for nom, champ in champs.items():
            if getattr(champ, "queryset", None) is None:
                continue

            if nom in CHEMINS_DEMANDE:
                champ.queryset = filtrer_confidentiels(
                    self.request,
                    champ.queryset,
                    CHEMINS_DEMANDE[nom],
                    "pk" if nom == "candidat" and self.champ_candidat else None,
                )
            elif nom == "offre_id":
                champ.queryset = filtrer_offres_confidentielles(self.request, champ.queryset)

        return serializer

    def reference_journal(self, instance):
        """Référence du recrutement, gardée dans la ligne de suppression."""
        if self.chemin_demande is None:
            return {}

        demande = instance
        for attribut in filter(None, self.chemin_demande.split("__")):
            demande = getattr(demande, attribut)

        return {
            "recrutement": {"old": demande.reference, "new": None},
            **({"confidentiel": {"old": True, "new": None}} if demande.confidentiel else {}),
        }


class ViewSetRecrutementBase(
    RecrutementsConfidentiels,
    viewsets.ModelViewSet,
):
    """
    Classe commune aux ViewSets du recrutement.
    """

    permission_classes = [
        PermissionRecrutement,
    ]

    parser_classes = [
        JSONParser,
        MultiPartParser,
        FormParser,
    ]

    def perform_create(self, serializer):
        instance = serializer.save()

        log_action(
            self.request,
            instance,
            "CREATE",
        )

    def perform_update(self, serializer):
        # Journal : champs modifiés (avant / après)
        avant = instantane_audit(serializer.instance)
        instance = serializer.save()

        log_action(
            self.request,
            instance,
            "UPDATE",
            diff_dict(avant, instantane_audit(instance)),
        )

    def perform_destroy(self, instance):
        log_action(
            self.request,
            instance,
            "DELETE",
            self.reference_journal(instance),
        )

        instance.delete()


class DemandeRecrutementViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = ""

    queryset = (
        DemandeRecrutement.objects
        .select_related(
            "demandeur",
            "factory",
            "departement",
            "poste",
            "decide_par",
            "approuve_par_drh",
        )
        .all()
    )

    serializer_class = (
        DemandeRecrutementSerializer
    )

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = [
        "statut",
        "factory",
        "departement",
        "poste",
        "motif",
        "motif_remplacement",
    ]

    search_fields = [
        "reference",
        "nom_demandeur",
        "matricule_demandeur",
        "poste__name",
        "departement__name",
    ]

    ordering_fields = [
        "date_creation",
        "date_prevue_recrutement",
        "statut",
    ]

    ordering = [
        "-date_creation",
    ]

    def get_queryset(self):
        # Un manager ne voit que les demandes de son périmètre.
        return filtrer_perimetre_recrutement(
            self.request,
            super().get_queryset(),
        )

    @action(
    detail=False,
    methods=["get"],
    url_path="tableau-de-bord",
)
    def tableau_de_bord(self, request):
        try:
            annee = int(
                request.query_params.get(
                    "annee",
                    timezone.localdate().year,
                )
            )

            trimestre = int(
                request.query_params.get(
                    "trimestre",
                    ((timezone.localdate().month - 1) // 3) + 1,
                )
            )

            mois_filtre = request.query_params.get("mois")
            mois_filtre = int(mois_filtre) if mois_filtre else None
        except (TypeError, ValueError):
            return Response(
                {
                    "detail": (
                        "L’année et le trimestre doivent "
                        "être des nombres entiers."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if trimestre not in [1, 2, 3, 4]:
            return Response(
                {
                    "detail": (
                        "Le trimestre doit être compris "
                        "entre 1 et 4."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        mois_debut = ((trimestre - 1) * 3) + 1

        if mois_filtre is not None and not (
            mois_debut <= mois_filtre < mois_debut + 3
        ):
            return Response(
                {
                    "detail": (
                        "Le mois doit faire partie "
                        "du trimestre choisi."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Un mois choisi : la période devient ce mois seul.
        nombre_mois = 3

        if mois_filtre is not None:
            mois_debut = mois_filtre
            nombre_mois = 1

        debut = make_aware(
            datetime(
                annee,
                mois_debut,
                1,
            )
        )

        if mois_debut + nombre_mois > 12:
            fin = make_aware(
                datetime(
                    annee + 1,
                    1,
                    1,
                )
            )
        else:
            fin = make_aware(
                datetime(
                    annee,
                    mois_debut + nombre_mois,
                    1,
                )
            )

        # Seules les demandes approuvées par le DRH
        # sont comptées.
        statuts_valides = [
            DemandeRecrutement.Statut.VALIDEE,
            DemandeRecrutement.Statut.TERMINEE,
        ]

        demandes = (
            filtrer_confidentiels(request, DemandeRecrutement.objects.all())
            .filter(
                date_creation__gte=debut,
                date_creation__lt=fin,
                statut__in=statuts_valides,
            )
        )

        embauches = (
            filtrer_confidentiels(
                request, Embauche.objects.all(), "candidat__processus__demande__",
            )
            .filter(
                date_confirmation__gte=debut,
                date_confirmation__lt=fin,
                date_confirmation__isnull=False,
            )
        )

        demandes_par_departement = {
            item["departement_id"]: {
                "departement": (
                    f"{item['departement__factory__name']}"
                    f" / {item['departement__name']}"
                ),
                "demandes": item["demandes"] or 0,
            }
            for item in (
                demandes
                .values(
                    "departement_id",
                    "departement__name",
                    "departement__factory__name",
                )
                .annotate(
                    demandes=Coalesce(
                        Sum(
                            F("nombre_cdi")
                            + F("nombre_cdd")
                        ),
                        Value(0),
                        output_field=IntegerField(),
                    )
                )
                .order_by("departement__name")
            )
        }

        prefixe = "candidat__processus__demande__departement"

        recrutes_par_departement = {}
        noms_departements_recrutes = {}

        for item in (
            embauches
            .values(
                f"{prefixe}_id",
                f"{prefixe}__name",
                f"{prefixe}__factory__name",
            )
            .annotate(
                recrutes=Count("id")
            )
        ):
            departement_id = item[f"{prefixe}_id"]

            recrutes_par_departement[
                departement_id
            ] = item["recrutes"]

            if item[f"{prefixe}__name"]:
                noms_departements_recrutes[
                    departement_id
                ] = (
                    f"{item[f'{prefixe}__factory__name']}"
                    f" / {item[f'{prefixe}__name']}"
                )

        ids_departements = set(
            demandes_par_departement
        ) | set(
            recrutes_par_departement
        )

        departements = []
        ecart_par_departement = {}

        for departement_id in ids_departements:
            demande_info = demandes_par_departement.get(
                departement_id,
                {},
            )

            nombre_demande = demande_info.get(
                "demandes",
                0,
            )

            nombre_recrute = recrutes_par_departement.get(
                departement_id,
                0,
            )

            departements.append(
                {
                    "departement": demande_info.get(
                        "departement",
                        noms_departements_recrutes.get(
                            departement_id,
                            "Département non renseigné",
                        ),
                    ),
                    "demandes": nombre_demande,
                    "recrutes": nombre_recrute,
                    "ecart": max(
                        nombre_demande - nombre_recrute,
                        0,
                    ),
                }
            )
            ecart_par_departement[departement_id] = (
                departements[-1]["ecart"]
            )

        departements.sort(
            key=lambda item: item["departement"]
        )

        recrutes_par_mois = {
            item["mois"]: item["recrutes"]
            for item in (
                embauches
                .annotate(
                    mois=ExtractMonth(
                        "date_confirmation"
                    )
                )
                .values("mois")
                .annotate(
                    recrutes=Count("id")
                )
                .order_by("mois")
            )
        }

        noms_mois = {
            1: "Janvier",
            2: "Février",
            3: "Mars",
            4: "Avril",
            5: "Mai",
            6: "Juin",
            7: "Juillet",
            8: "Août",
            9: "Septembre",
            10: "Octobre",
            11: "Novembre",
            12: "Décembre",
        }

        mois = [
            {
                "mois": noms_mois[numero],
                "recrutes": recrutes_par_mois.get(
                    numero,
                    0,
                ),
            }
            for numero in range(
                mois_debut,
                mois_debut + nombre_mois,
            )
        ]

        return Response(
            {
                "annee": annee,
                "trimestre": trimestre,
                "mois_filtre": mois_filtre,
                "mois": mois,
                "departements": departements,
                "indicateurs": {
                    # Besoins exprimés : nombre de demandes.
                    "total_demandes": demandes.count(),
                    # Personnes à recruter : total CDI + CDD.
                    "total_personnes": sum(
                        item["demandes"]
                        for item in departements
                    ),
                    "total_recrutes": sum(
                        item["recrutes"]
                        for item in departements
                    ),
                    "total_ecart": sum(
                        item["ecart"]
                        for item in departements
                    ),
                    "total_departements": len(
                        departements
                    ),
                },
                # Pourquoi l'écart : postes restants par cause.
                "explication_ecart": explication_ecart(
                    demandes,
                    ecart_par_departement,
                    debut,
                    fin,
                ),
                # Synthèse par site et postes ouverts sur la période.
                "synthese": synthese_par_site(
                    request,
                    debut,
                    fin,
                ),
            }
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="tableau-de-bord/export",
    )
    def export_tableau_de_bord(self, request):
        """
        Export Excel de la synthèse du tableau de bord : « Synthèse par
        site » et « Postes ouverts » sur une feuille, avec les mêmes
        filtres (année, trimestre, mois) et les mêmes chiffres qu'à l'écran.
        """
        reponse_tableau = self.tableau_de_bord(request)

        if reponse_tableau.status_code != 200:
            return reponse_tableau

        donnees = reponse_tableau.data
        synthese = donnees["synthese"]
        annee = donnees["annee"]
        mois_filtre = donnees["mois_filtre"]

        if mois_filtre:
            nom_mois = NOMS_MOIS_MINUSCULES[mois_filtre - 1]
            periode = f"en {nom_mois}"
            suffixe = f"{annee}_{mois_filtre:02d}_{nom_mois}"
            libelle = f"{nom_mois} {annee}"
        else:
            trimestre = donnees["trimestre"]
            rang = "1er" if trimestre == 1 else f"{trimestre}e"
            periode = f"au {rang} trimestre"
            suffixe = f"{annee}_T{trimestre}"
            libelle = f"{rang} trimestre {annee}"

        sites = synthese["sites"]
        postes = synthese["postes_ouverts"]
        champs = [
            "ouvertures",
            "effectif_en_cours",
            "reste_a_recruter",
            "volume_cloture",
        ]

        workbook = Workbook()
        feuille = workbook.active
        feuille.title = "Synthèse"
        feuille.sheet_view.showGridLines = False
        largeurs = {}

        ligne = ecrire_tableau_synthese(
            feuille,
            1,
            "Synthèse par site",
            [
                "Site",
                f"Ouvertures {periode}",
                "Effectif visé en cours",
                "Reste à recruter",
                "Volume clôturé",
            ],
            [
                [site["site"]] + [site[champ] for champ in champs]
                for site in sites
            ],
            ["Total"] + [
                sum(site[champ] for site in sites)
                for champ in champs
            ],
            [1, 2, 3, 4],
            largeurs,
        )

        ecrire_tableau_synthese(
            feuille,
            ligne,
            f"Postes ouverts {periode}",
            [
                "Site",
                "Département",
                "Poste",
                "Effectif visé",
                "Statut",
            ],
            [
                [
                    poste["site"],
                    poste["departement"],
                    poste["poste"],
                    poste["effectif"],
                    poste["statut"],
                ]
                for poste in postes
            ],
            [
                "Total",
                "",
                len(postes),
                sum(poste["effectif"] for poste in postes),
                "",
            ],
            [3],
            largeurs,
        )

        for colonne, largeur in largeurs.items():
            feuille.column_dimensions[
                get_column_letter(colonne)
            ].width = min(max(largeur + 4, 12), 45)

        feuille.oddHeader.center.text = (
            f"Tableau de bord du recrutement — {libelle}"
        )

        sortie = BytesIO()
        workbook.save(sortie)

        reponse = HttpResponse(
            sortie.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument"
                ".spreadsheetml.sheet"
            ),
        )
        reponse["Content-Disposition"] = (
            f'attachment; filename="synthese_recrutement_{suffixe}.xlsx"'
        )
        return reponse

    def perform_create(self, serializer):
        demande = serializer.save()

        log_action(
            self.request,
            demande,
            "CREATE",
        )

        transaction.on_commit(
            lambda: notifier_nouvelle_demande(demande)
        )

    def get_permissions(self):
        if self.action in [
            "valider",
            "refuser",
        ]:
            return [
                PermissionDirecteurRecrutement()
            ]

        if self.action in [
            "approuver_drh",
            "refuser_drh",
            "confidentialite",
        ]:
            return [
                PermissionDRHRecrutement()
            ]

        # Le tableau de bord et l'action liée au
        # processus restent soumis à la permission
        # générale du module Recrutement.
        if self.action in [
            "tableau_de_bord",
            "changer_statut_processus_indisponible",
        ]:
            return [
                PermissionRecrutement()
            ]

        if self.action in [
            "update",
            "partial_update",
            "destroy",
        ]:
            return [
                PermissionDemandeRecrutement(),
                PermissionProprietaireDemande(),
            ]

        # Créer, lister, consulter, mes-demandes :
        # permission « Demandes de recrutement ».
        return [
            PermissionDemandeRecrutement()
        ]

    @action(
        detail=False,
        methods=["get"],
        url_path="mes-demandes",
    )
    def mes_demandes(self, request):
        profil = get_hr_profile(request)

        if not profil:
            return Response(
                {
                    "detail": (
                        "Profil utilisateur introuvable."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        demandes = (
            self.get_queryset()
            .filter(demandeur=profil)
        )

        page = self.paginate_queryset(demandes)

        if page is not None:
            serializer = self.get_serializer(
                page,
                many=True,
            )

            return self.get_paginated_response(
                serializer.data
            )

        serializer = self.get_serializer(
            demandes,
            many=True,
        )

        return Response(serializer.data)

    @action(
        detail=True,
        methods=["post"],
        url_path="valider",
    )
    @transaction.atomic
    def valider(self, request, pk=None):
        demande = get_object_or_404(
            DemandeRecrutement.objects
            .select_for_update(),
            pk=pk,
        )

        self.check_object_permissions(
            request,
            demande,
        )

        if (
            demande.statut
            != DemandeRecrutement.Statut.EN_ATTENTE
        ):
            return Response(
                {
                    "detail": (
                        "Cette demande n'est plus en "
                        "attente du directeur."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        profil = get_hr_profile(request)

        demande.statut = (
            DemandeRecrutement
            .Statut.EN_ATTENTE_DRH
        )

        demande.decide_par = profil

        demande.date_decision = (
            timezone.now()
        )

        demande.motif_decision = str(
            request.data.get(
                "motif_decision",
                "",
            )
        ).strip()

        demande.save(
            update_fields=[
                "statut",
                "decide_par",
                "date_decision",
                "motif_decision",
                "date_modification",
            ]
        )

        log_action(
            request,
            demande,
            "VALIDATE",
        )

        transaction.on_commit(
            lambda demande_id=demande.pk: (
                notifier_validation_directeur_au_drh(
                    DemandeRecrutement.objects
                    .select_related(
                        "demandeur",
                        "factory",
                        "departement",
                        "poste",
                        "decide_par",
                    )
                    .get(pk=demande_id)
                )
            )
        )

        serializer = self.get_serializer(
            demande
        )

        return Response(
            {
                "message": (
                    "La demande a été validée par "
                    "le directeur et transmise au DRH."
                ),
                "processus_cree": False,
                "demande": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="changer-statut-processus-indisponible",
    )
    def changer_statut_processus_indisponible(self, request, pk=None):
        processus = self.get_object()
        nouveau_statut = request.data.get("statut")

        if nouveau_statut == ProcessusRecrutement.Statut.EN_PAUSE:
            motif = str(request.data.get("motif_pause", "")).strip()
            if not motif:
                return Response(
                    {"motif_pause": "Précisez la raison de la mise en pause."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if processus.statut == ProcessusRecrutement.Statut.CLOTURE:
                return Response(
                    {"detail": "Un recrutement clôturé ne peut pas être mis en pause."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            processus.statut = ProcessusRecrutement.Statut.EN_PAUSE
            processus.motif_pause = motif
            processus.date_pause = timezone.now()
        elif nouveau_statut == ProcessusRecrutement.Statut.EN_COURS:
            if processus.statut != ProcessusRecrutement.Statut.EN_PAUSE:
                return Response(
                    {"detail": "Seul un recrutement en pause peut être repris."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            processus.statut = (
                ProcessusRecrutement.Statut.EN_COURS
                if processus.etapes_terminees
                else ProcessusRecrutement.Statut.PAS_COMMENCE
            )
            processus.motif_pause = ""
            processus.date_pause = None
        else:
            return Response(
                {"statut": "Statut demandé non autorisé."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        processus.save(
            update_fields=["statut", "motif_pause", "date_pause", "date_modification"]
        )
        return Response(self.get_serializer(processus).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="refuser",
    )
    @transaction.atomic
    def refuser(self, request, pk=None):
        demande = get_object_or_404(
            DemandeRecrutement.objects
            .select_for_update(),
            pk=pk,
        )

        self.check_object_permissions(
            request,
            demande,
        )

        if (
            demande.statut
            != DemandeRecrutement.Statut.EN_ATTENTE
        ):
            return Response(
                {
                    "detail": (
                        "Cette demande a déjà "
                        "été traitée."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        motif_decision = str(
            request.data.get(
                "motif_decision",
                "",
            )
        ).strip()

        if not motif_decision:
            return Response(
                {
                    "motif_decision": (
                        "Le motif du refus "
                        "est obligatoire."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        profil = get_hr_profile(request)

        demande.statut = (
            DemandeRecrutement
            .Statut.REFUSEE_DIRECTEUR
        )

        demande.motif_decision = (
            motif_decision
        )

        demande.decide_par = profil

        demande.date_decision = (
            timezone.now()
        )

        demande.save(
            update_fields=[
                "statut",
                "motif_decision",
                "decide_par",
                "date_decision",
                "date_modification",
            ]
        )

        log_action(
            request,
            demande,
            "REJECT",
        )

        transaction.on_commit(
            lambda: notifier_decision_demande(demande)
        )

        serializer = self.get_serializer(
            demande
        )

        return Response(
            {
                "message": (
                    "La demande a été refusée."
                ),
                "demande": serializer.data,
            }
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="approuver-drh",
    )
    @transaction.atomic
    def approuver_drh(self, request, pk=None):
        demande = get_object_or_404(
            DemandeRecrutement.objects
            .select_for_update(),
            pk=pk,
        )

        self.check_object_permissions(
            request,
            demande,
        )

        if (
            demande.statut
            != DemandeRecrutement.Statut.EN_ATTENTE_DRH
        ):
            return Response(
                {
                    "detail": (
                        "Cette demande n'est pas en "
                        "attente de l'approbation du DRH."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        profil = get_hr_profile(request)

        if not profil:
            return Response(
                {"detail": "Profil DRH introuvable."},
                status=status.HTTP_403_FORBIDDEN,
            )

        confidentiel = lire_confidentiel(request)

        demande.statut = (
            DemandeRecrutement.Statut.VALIDEE
        )
        demande.approuve_par_drh = profil
        demande.date_approbation_drh = timezone.now()
        demande.commentaire_drh = str(
            request.data.get("commentaire_drh", "")
        ).strip()
        demande.confidentiel = confidentiel

        demande.save(
            update_fields=[
                "statut",
                "approuve_par_drh",
                "date_approbation_drh",
                "commentaire_drh",
                "confidentiel",
                "date_modification",
            ]
        )

        processus, cree = (
            ProcessusRecrutement.objects
            .get_or_create(demande=demande)
        )

        log_action(
            request,
            demande,
            "APPROVE_DRH",
            {"confidentiel": {"old": None, "new": confidentiel}},
        )

        transaction.on_commit(
            lambda demande_id=demande.pk: (
                notifier_decision_demande(
                    DemandeRecrutement.objects
                    .select_related(
                        "demandeur",
                        "poste",
                    )
                    .get(pk=demande_id)
                )
            )
        )

        transaction.on_commit(
            lambda processus_id=processus.pk: (
                notifier_processus_recrutement_cree(
                    ProcessusRecrutement.objects
                    .select_related(
                        "demande",
                        "demande__poste",
                    )
                    .get(pk=processus_id)
                )
            )
        )

        return Response(
            {
                "message": (
                    "La demande a été approuvée par le "
                    "DRH et le processus est disponible."
                ),
                "processus_cree": cree,
                "demande": self.get_serializer(demande).data,
                "processus": (
                    ProcessusRecrutementSerializer(
                        processus,
                        context={"request": request},
                    ).data
                ),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="confidentialite",
    )
    @transaction.atomic
    def confidentialite(self, request, pk=None):
        """
        GET : personnes qui ont accès au recrutement s'il est confidentiel.
        POST {"confidentiel": true} : le DRH change son choix après coup.
        """
        demande = self.get_object()

        if request.method == "POST":
            confidentiel = lire_confidentiel(request)

            if demande.statut not in [
                DemandeRecrutement.Statut.VALIDEE,
                DemandeRecrutement.Statut.TERMINEE,
            ]:
                return Response(
                    {"detail": "Ce choix se fait au moment de l’approbation du DRH."},
                    status=status.HTTP_409_CONFLICT,
                )

            if confidentiel != demande.confidentiel:
                demande.confidentiel = confidentiel
                demande.save(update_fields=["confidentiel", "date_modification"])
                log_action(
                    request,
                    demande,
                    "UPDATE",
                    {"confidentiel": {"old": not confidentiel, "new": confidentiel}},
                )

        return Response({
            "confidentiel": demande.confidentiel,
            **acces_confidentiel(demande),
        })

    @action(
        detail=True,
        methods=["post"],
        url_path="refuser-drh",
    )
    @transaction.atomic
    def refuser_drh(self, request, pk=None):
        demande = get_object_or_404(
            DemandeRecrutement.objects
            .select_for_update(),
            pk=pk,
        )

        self.check_object_permissions(
            request,
            demande,
        )

        if (
            demande.statut
            != DemandeRecrutement.Statut.EN_ATTENTE_DRH
        ):
            return Response(
                {
                    "detail": (
                        "Cette demande n'est pas en "
                        "attente de l'approbation du DRH."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        commentaire = str(
            request.data.get("commentaire_drh", "")
        ).strip()

        if not commentaire:
            return Response(
                {
                    "commentaire_drh": (
                        "Le motif du refus du DRH est "
                        "obligatoire."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        profil = get_hr_profile(request)

        if not profil:
            return Response(
                {"detail": "Profil DRH introuvable."},
                status=status.HTTP_403_FORBIDDEN,
            )

        demande.statut = (
            DemandeRecrutement.Statut.REFUSEE_DRH
        )
        demande.approuve_par_drh = profil
        demande.date_approbation_drh = timezone.now()
        demande.commentaire_drh = commentaire

        demande.save(
            update_fields=[
                "statut",
                "approuve_par_drh",
                "date_approbation_drh",
                "commentaire_drh",
                "date_modification",
            ]
        )

        log_action(
            request,
            demande,
            "REJECT_DRH",
        )

        transaction.on_commit(
            lambda demande_id=demande.pk: (
                notifier_decision_demande(
                    DemandeRecrutement.objects
                    .select_related(
                        "demandeur",
                        "poste",
                    )
                    .get(pk=demande_id)
                )
            )
        )

        return Response(
            {
                "message": "La demande a été refusée par le DRH.",
                "demande": self.get_serializer(demande).data,
            },
            status=status.HTTP_200_OK,
        )


class ProcessusRecrutementViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = "demande__"

    queryset = (
        ProcessusRecrutement.objects
        .select_related(
            "demande",
            "demande__factory",
            "demande__departement",
            "demande__poste",
            "offre",
            "cloture_par",
            "commentaire_blocage_par",
        )
        .prefetch_related(
            "publications",
            "candidats",
            "candidats__embauche__desistement",
        )
        .all()
    )

    serializer_class = (
        ProcessusRecrutementSerializer
    )

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    search_fields = [
        "demande__reference",
        "demande__poste__name",
        "demande__departement__name",
        "candidats__nom",
        "candidats__prenom",
        "candidats__email",
        "offre__reference",
        "offre__titre",
        "offre__nom_fichier_original",
    ]

    ordering_fields = [
        "date_creation",
        "date_modification",
        "etape_actuelle",
    ]

    ordering = [
        "-date_creation",
    ]

    def get_queryset(self):
        # Un manager ne voit que les recrutements de son périmètre.
        return filtrer_perimetre_recrutement(
            self.request,
            super().get_queryset(),
            prefixe="demande__",
        )

    def verifier_etape(
        self,
        processus,
        numero_etape,
    ):
        demande = processus.demande

        est_cadre = (
            demande.type_recrutement
            ==
            DemandeRecrutement
            .TypeRecrutement.CADRE
        )

        # Etape 1 commune : création et publication
        # de l'offre (facultatives).
        if numero_etape == 1:
            return None

        if est_cadre:
            return self.verifier_etape_cadre(
                processus,
                numero_etape,
            )

        return self.verifier_etape_ouvrier(
            processus,
            numero_etape,
        )

    def verifier_etape_cadre(
        self,
        processus,
        numero_etape,
    ):
        # Etape 2 :
        # candidatures, entretiens
        # et comptes rendus.
        if numero_etape == 2:
            candidats = (
                processus.candidats.exclude(
                    statut__in=[
                        Candidat.Statut.DESISTE,
                        Candidat.Statut.EMBAUCHE,
                    ]
                )
            )

            if not candidats.exists():
                return (
                    "Ajoutez au moins un "
                    "candidat cadre."
                )

            statuts_finaux = [
                Candidat.Statut.RETENU,
                Candidat.Statut.NON_RETENU,
            ]

            candidat_non_traite = (
                candidats
                .exclude(
                    statut__in=statuts_finaux
                )
                .first()
            )

            if candidat_non_traite:
                return (
                    "L'entretien et le compte "
                    "rendu doivent etre termines "
                    "pour le candidat "
                    f"{candidat_non_traite.nom_complet}."
                )

            compte_rendu_non_envoye = (
                candidats
                .exclude(
                    compte_rendu_cadre__statut=(
                        CompteRenduEntretienCadre
                        .Statut.ENVOYE
                    )
                )
                .first()
            )

            if compte_rendu_non_envoye:
                return (
                    "Le compte rendu de "
                    f"{compte_rendu_non_envoye.nom_complet} "
                    "doit etre envoye au DRH."
                )

            candidat_retenu_existe = (
                candidats
                .filter(
                    statut__in=[
                        Candidat.Statut.RETENU,
                    ]
                )
                .exists()
            )

            if not candidat_retenu_existe:
                return (
                    "Au moins un candidat cadre "
                    "doit etre retenu."
                )

            return None

        # Etape 3 :
        # préparation de l'embauche.
        # Etape 3 :
# préparation automatique de l'embauche.
        if numero_etape == 3:
            candidats_retenus = (
                processus
                .candidats
                .filter(
                    statut=Candidat.Statut.RETENU
                )
            )

            if not candidats_retenus.exists():
                return (
                    "Aucun candidat cadre "
                    "retenu n'est disponible."
                )

            nombre_taches_attendues = len(
                TACHES_PREPARATION_CADRE
            )

            for candidat in candidats_retenus:
                taches = (
                    candidat
                    .taches_preparation_embauche
                    .all()
                )

                if (
                    taches.count()
                    < nombre_taches_attendues
                ):
                    return (
                        "Toutes les demandes de "
                        "préparation n'ont pas été "
                        "créées pour "
                        f"{candidat.nom_complet}."
                    )

                # Les mails aux services sont facultatifs,
                # mais au moins un service doit être prévenu.
                if not taches.filter(
                    notification_email_envoyee=True
                ).exists():
                    return (
                        "Envoyez la demande de préparation à "
                        "au moins un service (IT, Comptabilité "
                        "ou RH) pour "
                        f"{candidat.nom_complet}."
                    )

            return None

        # Etape 4 :
        # embauche, onboarding et clôture.
        if numero_etape == 4:
            nombre_embauches = (
                processus
                .candidats
                .filter(
                    statut=(
                        Candidat.Statut.EMBAUCHE
                    )
                )
                .count()
            )

            if nombre_embauches == 0:
                return (
                    "Au moins une embauche doit "
                    "être confirmée avant de "
                    "clôturer le recrutement."
                )

            if not processus.peut_etre_cloture:
                return (
                    "La checklist d'embauche et d'onboarding doit être "
                    "complète pour chaque candidat cadre retenu. "
                    "Le RI et le Code société doivent également avoir "
                    "été envoyés par e-mail lorsque le candidat possède "
                    "une adresse e-mail."
                )

            return None

        return (
            "Cette étape n'existe pas dans "
            "le parcours de recrutement "
            "des cadres."
        )

    def verifier_etape_ouvrier(
        self,
        processus,
        numero_etape,
    ):
        # Etape 2 :
        # fiche de transparence.
        if numero_etape == 2:
            if not (
                processus
                .fiches_transparence
                .exists()
            ):
                return (
                    "La fiche de transparence "
                    "est obligatoire."
                )

            return None

        # Etape 3 :
        # suivi des candidatures.
        if numero_etape == 3:
            if not (
                processus
                .liste_candidats_confirmee
            ):
                return (
                    "Confirmez la liste "
                    "des candidats."
                )

            candidat_retenu_existe = (
                processus
                .candidats
                .filter(
                    statut=(
                        Candidat.Statut.RECU
                    )
                )
                .exists()
            )

            if not candidat_retenu_existe:
                return (
                    "Au moins un candidat doit "
                    "avoir une fiche de test."
                )

            # La liste des dossiers à fournir est facultative :
            # elle n'empêche pas de passer à l'étape suivante.
            return None

        # Etape 4 :
        # embauche et clôture.
        if numero_etape == 4:
            nombre_embauches = (
                processus
                .candidats
                .filter(
                    statut=(
                        Candidat.Statut.EMBAUCHE
                    )
                )
                .count()
            )

            if nombre_embauches == 0:
                return (
                    "Au moins une embauche doit "
                    "être confirmée avant de "
                    "clôturer le recrutement."
                )

            return None

        return (
            "Cette étape n'existe pas dans "
            "le parcours de recrutement "
            "des ouvriers."
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="terminer-etape",
    )
    def terminer_etape(
        self,
        request,
        pk=None,
    ):
        processus_initial = (
            self.get_object()
        )

        if processus_initial.statut == ProcessusRecrutement.Statut.EN_PAUSE:
            return Response(
                {"detail": "Reprenez le processus avant de terminer une étape."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            numero_etape = int(
                request.data.get(
                    "numero_etape"
                )
            )

        except (TypeError, ValueError):
            return Response(
                {
                    "numero_etape": (
                        "Indiquez un numéro "
                        "d'étape valide."
                    )
                },
                status=(
                    status.HTTP_400_BAD_REQUEST
                ),
            )

        with transaction.atomic():
            processus = (
                ProcessusRecrutement
                .objects
                .select_for_update(
                    of=("self",)
                )
                .select_related(
                    "demande",
                    "demande__factory",
                    "demande__departement",
                    "demande__poste",
                    "offre",
                )
                .get(
                    pk=processus_initial.pk
                )
            )

            erreur = self.verifier_etape(
                processus,
                numero_etape,
            )

            if erreur:
                return Response(
                    {
                        "detail": erreur
                    },
                    status=(
                        status
                        .HTTP_400_BAD_REQUEST
                    ),
                )

            profil_cloture = None

            if numero_etape == processus.nombre_etapes:
                profil_cloture = get_hr_profile(request)

                if not profil_cloture:
                    return Response(
                        {
                            "detail": (
                                "Le profil RH de l'utilisateur connecté "
                                "est introuvable."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            try:
                processus.terminer_etape(
                    numero_etape
                )

            except (
                DjangoValidationError
            ) as erreur:
                detail = (
                    erreur.message_dict
                    if hasattr(
                        erreur,
                        "message_dict",
                    )
                    else erreur.messages
                )

                return Response(
                    {
                        "detail": detail
                    },
                    status=(
                        status
                        .HTTP_400_BAD_REQUEST
                    ),
                )

            if (
                numero_etape
                == processus.nombre_etapes
            ):
                # Date de la dernière embauche, et non le jour du clic
                nouvelle_date_cloture = (
                    date_cloture_par_embauches(processus)
                )

                # Recherche d'une reprise qui n'a
                # pas encore été clôturée.
                desistements_en_reprise = (
                    DesistementEmbauche.objects
                    .filter(
                        embauche__candidat__processus=(
                            processus
                        ),
                        relancer_recrutement=True,
                        date_nouvelle_cloture__isnull=True,
                    )
                )

                processus.date_cloture = (
                    nouvelle_date_cloture
                )

                processus.cloture_par = (
                    profil_cloture
                )

                processus.save(
                    update_fields=[
                        "date_cloture",
                        "cloture_par",
                        "date_modification",
                    ]
                )

                # Si le processus avait été repris après
                # un désistement, on conserve la trace
                # de sa nouvelle clôture.
                desistements_en_reprise.update(
                    date_nouvelle_cloture=(
                        nouvelle_date_cloture
                    )
                )

        log_action(
            request,
            processus,
            "STEP_DONE",
            {
                "numero_etape": (
                    numero_etape
                ),
                "type_recrutement": (
                    processus
                    .demande
                    .type_recrutement
                ),
            },
        )

        serializer = self.get_serializer(
            processus
        )

        return Response(
            {
                "message": (
                    f"L'étape {numero_etape} "
                    "a été terminée."
                ),
                "processus": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="changer-statut")
    def changer_statut(self, request, pk=None):
        processus = self.get_object()
        nouveau_statut = request.data.get("statut")

        if nouveau_statut == ProcessusRecrutement.Statut.EN_PAUSE:
            motif = str(request.data.get("motif_pause", "")).strip()
            if not motif:
                return Response(
                    {"motif_pause": "Précisez la raison de la mise en pause."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if processus.statut == ProcessusRecrutement.Statut.CLOTURE:
                return Response(
                    {"detail": "Un recrutement clôturé ne peut pas être mis en pause."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            processus.statut = ProcessusRecrutement.Statut.EN_PAUSE
            processus.motif_pause = motif
            processus.date_pause = timezone.now()
        elif nouveau_statut == ProcessusRecrutement.Statut.EN_COURS:
            if processus.statut != ProcessusRecrutement.Statut.EN_PAUSE:
                return Response(
                    {"detail": "Seul un recrutement en pause peut être repris."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            processus.statut = (
                ProcessusRecrutement.Statut.EN_COURS
                if processus.etapes_terminees
                else ProcessusRecrutement.Statut.PAS_COMMENCE
            )
            processus.motif_pause = ""
            processus.date_pause = None
        else:
            return Response(
                {"statut": "Statut demandé non autorisé."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        processus.save(
            update_fields=["statut", "motif_pause", "date_pause", "date_modification"]
        )
        return Response(self.get_serializer(processus).data)

    @action(detail=True, methods=["post"], url_path="commentaire-blocage")
    def commentaire_blocage(self, request, pk=None):
        """
        Liste des processus : enregistre (ou efface, si le texte est vide)
        le commentaire qui explique ce qui bloque le recrutement.
        """
        processus = self.get_object()
        texte = str(request.data.get("commentaire_blocage", "")).strip()

        if len(texte) > 2000:
            return Response(
                {"commentaire_blocage": "Le commentaire est limité à 2000 caractères."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        processus.commentaire_blocage = texte
        processus.commentaire_blocage_date = timezone.now() if texte else None
        processus.commentaire_blocage_par = get_hr_profile(request) if texte else None
        processus.save(
            update_fields=[
                "commentaire_blocage",
                "commentaire_blocage_date",
                "commentaire_blocage_par",
                "date_modification",
            ]
        )

        log_action(
            request,
            processus,
            "UPDATE",
            {"commentaire_blocage": texte},
        )

        return Response(self.get_serializer(processus).data)

    @action(detail=True, methods=["get"], url_path="fichier-suivi-excel")
    def fichier_suivi_excel(
        self,
        request,
        pk=None,
    ):
        """Génération facultative du fichier Excel de suivi."""
        processus = self.get_object()
        workbook = Workbook()
        feuille = workbook.active
        feuille.title = "Suivi des candidatures"

        feuille.append(
            [
                "N°",
                "Référence",
                "Poste",
                "Nom",
                "Prénom",
                "Téléphone",
                "E-mail",
                "Date de candidature",
                "Source",
                "Fiche de test",
                "Résultat",
            ]
        )

        for numero, candidat in enumerate(
            processus.candidats.all(),
            start=1,
        ):
            feuille.append(
                [
                    numero,
                    processus.demande.reference,
                    processus.demande.poste.name,
                    candidat.nom,
                    candidat.prenom,
                    candidat.telephone,
                    candidat.email,
                    candidat.date_candidature.isoformat(),
                    candidat.source,
                    (
                        "Oui"
                        if candidat.fiche_test_recue
                        else "Non"
                    ),
                    candidat.get_statut_display(),
                ]
            )

        sortie = BytesIO()
        workbook.save(sortie)

        reponse = HttpResponse(
            sortie.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-"
                "officedocument.spreadsheetml.sheet"
            ),
        )
        nom_fichier = f"suivi-{processus.demande.reference}.xlsx"
        reponse["Content-Disposition"] = (
            f'attachment; filename="{nom_fichier}"'
        )
        return reponse

    @action(
        detail=False,
        methods=["post"],
        url_path="export-excel",
        permission_classes=[PermissionRecrutementLecture],
    )
    def export_excel(self, request):
        """
        Liste des processus : export Excel des résultats filtrés à l'écran
        (recrutements en cours, clôturés ou la liste elle-même).
        L'écran envoie les lignes déjà filtrées ; le serveur met en forme.
        """
        feuilles = request.data.get("feuilles")

        if not isinstance(feuilles, list) or not 1 <= len(feuilles) <= 5:
            return Response(
                {"detail": "Aucune donnée à exporter."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        workbook = Workbook()
        workbook.remove(workbook.active)

        for feuille_data in feuilles:
            entetes = feuille_data.get("entetes") or []
            lignes = feuille_data.get("lignes") or []

            if not entetes or len(lignes) > 5000:
                return Response(
                    {"detail": "Export impossible : données invalides."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            remplir_feuille_export(
                workbook.create_sheet(),
                titre=str(feuille_data.get("titre") or "Export")[:100],
                entetes=[str(entete) for entete in entetes],
                lignes=lignes,
                total=feuille_data.get("total"),
                colonnes_nombres=set(feuille_data.get("colonnes_nombres") or []),
            )

        sortie = BytesIO()
        workbook.save(sortie)

        nom_fichier = re.sub(
            r"[^A-Za-z0-9_.-]+",
            "_",
            str(request.data.get("nom_fichier") or "export_recrutement"),
        )[:80]

        reponse = HttpResponse(
            sortie.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-"
                "officedocument.spreadsheetml.sheet"
            ),
        )
        reponse["Content-Disposition"] = f'attachment; filename="{nom_fichier}.xlsx"'
        return reponse


    @action(
        detail=True,
        methods=["post"],
        url_path="generer-liste-dossiers",
    )
    @transaction.atomic
    def generer_liste_dossiers(
        self,
        request,
        pk=None,
    ):
        """
        Étape 3 des ouvriers : génère en une seule fois la
        liste des dossiers à fournir pour tous les candidats
        reçus. Remplace l'ancienne étape "Retour RH" : un
        RetourRHCandidat est créé (ou complété) pour chaque
        candidat, afin que l'étape Embauche dispose de la
        liste des pièces à vérifier.
        """
        processus = self.get_object()

        if (
            processus.demande.type_recrutement
            ==
            DemandeRecrutement
            .TypeRecrutement.CADRE
        ):
            return Response(
                {
                    "detail": (
                        "La liste des dossiers concerne "
                        "uniquement les ouvriers."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            processus.statut
            == ProcessusRecrutement.Statut.CLOTURE
        ):
            return Response(
                {
                    "detail": (
                        "Ce processus de "
                        "recrutement est terminé."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        candidats_recus = list(
            processus.candidats.filter(
                statut=Candidat.Statut.RECU
            )
        )

        if not candidats_recus:
            return Response(
                {
                    "detail": (
                        "Cochez la fiche de test d'au "
                        "moins un candidat avant de "
                        "générer la liste."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        profil = get_hr_profile(request)

        responsable_rh = (
            (
                getattr(profil, "nom_complet", "")
                or getattr(profil, "username", "")
            )
            if profil
            else ""
        ) or "RH"

        for candidat in candidats_recus:
            retour_rh = (
                RetourRHCandidat.objects
                .filter(candidat=candidat)
                .first()
            )

            if retour_rh is None:
                retour_rh = RetourRHCandidat(
                    candidat=candidat,
                    responsable_rh=responsable_rh,
                )

            retour_rh.date_remise_liste = (
                timezone.localdate()
            )
            retour_rh.liste_imprimee = True
            retour_rh.liste_remise = True
            retour_rh.save()

            if not retour_rh.documents.exists():
                DocumentCandidat.objects.bulk_create(
                    [
                        DocumentCandidat(
                            retour_rh=retour_rh,
                            libelle=libelle,
                        )
                        for libelle in (
                            DOCUMENTS_RH_PAR_DEFAUT
                        )
                    ]
                )

        log_action(
            request,
            processus,
            "UPDATE",
            {
                "liste_dossiers_generee": [
                    candidat.nom_complet
                    for candidat in candidats_recus
                ],
            },
        )

        return Response(
            {
                "message": (
                    "La liste des dossiers à fournir "
                    f"a été générée pour "
                    f"{len(candidats_recus)} candidat(s)."
                ),
                "documents": DOCUMENTS_RH_PAR_DEFAUT,
                "candidats": [
                    candidat.nom_complet
                    for candidat in candidats_recus
                ],
            },
            status=status.HTTP_200_OK,
        )


class OffreRecrutementViewSet(
    ViewSetRecrutementBase
):
    queryset = (
        OffreRecrutement.objects
        .prefetch_related(
            "processus_recrutement",
        )
        .all()
    )

    serializer_class = (
        OffreRecrutementSerializer
    )

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = [
        "active",
    ]

    search_fields = [
        "reference",
        "titre",
        "nom_fichier_original",
    ]

    ordering_fields = [
        "reference",
        "titre",
        "date_creation",
        "date_modification",
    ]

    ordering = [
        "-date_creation",
    ]

    def get_queryset(self):
        queryset = filtrer_offres_confidentielles(
            self.request,
            super().get_queryset(),
        )

        inclure_inactives = (
            self.request.query_params.get(
                "inclure_inactives"
            )
        )

        if inclure_inactives not in [
            "1",
            "true",
            "True",
        ]:
            queryset = queryset.filter(
                active=True
            )

        return queryset

class PublicationOffreViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = "processus__demande__"

    queryset = (
        PublicationOffre.objects
        .select_related(
            "processus",
            "processus__demande",
            "processus__demande__poste",
            "processus__offre",
        )
        .all()
    )

    serializer_class = (
        PublicationOffreSerializer
    )

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = [
        "processus",
        "canal",
        "date_publication",
        "date_limite_candidature",
    ]

    search_fields = [
        "canal",
        "lien_ou_reference",
        "commentaire",
        "processus__demande__reference",
        "processus__demande__poste__name",
        "processus__offre__reference",
        "processus__offre__titre",
    ]

    ordering_fields = [
        "date_publication",
        "date_limite_candidature",
        "date_creation",
        "date_modification",
    ]

    ordering = [
        "-date_publication",
    ]

class FicheTransparenceViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = "processus__demande__"

    queryset = (
        FicheTransparence.objects
        .select_related(
            "processus",
            "processus__demande",
            "processus__demande__poste",
        )
        .all()
    )

    serializer_class = (
        FicheTransparenceSerializer
    )

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = [
        "processus",
        "lieu",
        "original_signe",
        "date_fiche",
    ]

    search_fields = [
        "processus__demande__reference",
        "processus__demande__poste__name",
        "observations",
    ]

    ordering_fields = [
        "date_fiche",
        "date_upload",
        "date_modification",
    ]

    ordering = [
        "-date_upload",
    ]

class CandidatViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = "processus__demande__"

    queryset = (
        Candidat.objects
        .select_related(
            "processus",
            "processus__demande",
            "processus__demande__poste",
            "processus__demande__factory",
        )
        .prefetch_related(
            "processus__publications",
            "redacteurs_compte_rendu",
        )
        .all()
    )

    serializer_class = (
        CandidatSerializer
    )

    @action(
        detail=False,
        methods=["get"],
        url_path="redacteurs-possibles",
    )
    def redacteurs_possibles(self, request):
        """
        Profils RH actifs pouvant être choisis comme rédacteurs
        du compte rendu (ils ont un compte dans l'application).
        """
        from accounts.models import HRProfile

        profils = list(
            HRProfile.objects.filter(is_active=True).order_by("username")
        )
        noms = noms_profils(profils)

        resultats = [
            {
                "id": profil.pk,
                "username": profil.username,
                "email": email_profil(profil),
                "nom": noms[profil.pk],
                "fonction": profil.job_title,
            }
            for profil in profils
        ]

        resultats.sort(key=lambda r: (r["nom"] or "").lower())

        return Response(resultats)

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = [
        "processus",
        "statut",
        "date_candidature",
        "date_entretien_prevue",
        "date_entretien_realisee",
    ]

    search_fields = [
        "nom",
        "prenom",
        "email",
        "telephone",
        "source",
        (
            "processus__demande"
            "__reference"
        ),
    ]

    ordering_fields = [
        "date_candidature",
        "date_entretien_prevue",
        "date_entretien_realisee",
        "date_creation",
        "nom",
        "prenom",
    ]

    ordering = [
        "nom",
        "prenom",
    ]

    def perform_create(
        self,
        serializer,
    ):
        processus = (
            serializer
            .validated_data[
                "processus"
            ]
        )

        if (
            processus.statut
            ==
            ProcessusRecrutement
            .Statut.CLOTURE
        ):
            raise drf_serializers.ValidationError(
                {
                    "processus": (
                        "Ce processus de "
                        "recrutement est terminé."
                    )
                }
            )

        est_cadre = (
            processus
            .demande
            .type_recrutement
            ==
            DemandeRecrutement
            .TypeRecrutement.CADRE
        )

        etape_attendue = (
            2 if est_cadre else 3
        )

        # Tant que le recrutement n'est pas clôturé,
        # on peut revenir à l'étape de suivi des
        # candidatures pour ajouter des candidats.
        if (
            processus.etape_actuelle
            < etape_attendue
        ):
            raise drf_serializers.ValidationError(
                {
                    "processus": (
                        "Les candidats peuvent "
                        "être ajoutés à partir "
                        f"de l'étape "
                        f"{etape_attendue}."
                    )
                }
            )

        candidat = serializer.save()

        log_action(
            self.request,
            candidat,
            "CREATE",
        )

    def perform_destroy(self, instance):
        embauche = getattr(
            instance,
            "embauche",
            None,
        )

        if embauche and embauche.confirmee:
            raise ValidationError({
                "detail": (
                    "Un candidat dont l'embauche est "
                    "confirmee ne peut pas etre supprime. "
                    "En cas de depart, enregistrez un "
                    "desistement afin de conserver "
                    "l'historique."
                )
            })

        # Entretien à venir : on retire la réunion des calendriers
        # Outlook. Le mail est préparé avant la suppression.
        annulation = None

        if (
            instance.statut == Candidat.Statut.ENTRETIEN_PLANIFIE
            and instance.date_entretien_prevue
            and instance.date_entretien_prevue > timezone.now()
        ):
            invites = list(instance.emails_participants_entretien or [])
            email_auteur = email_profil(get_hr_profile(self.request))

            if email_auteur and email_auteur not in invites:
                invites.append(email_auteur)

            annulation = preparer_annulation_entretien(instance, invites)

        super().perform_destroy(instance)

        if annulation:
            envoyer_email(**annulation)

    def verifier_candidat_cadre(
        self,
        candidat,
    ):
        if not candidat.est_cadre:
            raise drf_serializers.ValidationError(
                {
                    "detail": (
                        "Cette action concerne "
                        "uniquement les candidats "
                        "cadres."
                    )
                }
            )

        processus = (
            candidat.processus
        )

        if (
            processus.statut
            ==
            ProcessusRecrutement
            .Statut.CLOTURE
        ):
            raise drf_serializers.ValidationError(
                {
                    "detail": (
                        "Ce processus est terminé."
                    )
                }
            )

        # Tant que le recrutement n'est pas clôturé,
        # on peut revenir à l'étape 2 pour gérer
        # les entretiens des candidats cadres.
        if processus.etape_actuelle < 2:
            raise drf_serializers.ValidationError(
                {
                    "detail": (
                        "Les entretiens cadres "
                        "sont disponibles à partir "
                        "de l'étape 2."
                    )
                }
            )

    @action(
        detail=True,
        methods=["post"],
        url_path=(
            "planifier-entretien"
        ),
    )
    def planifier_entretien(
        self,
        request,
        pk=None,
    ):
        candidat = self.get_object()

        self.verifier_candidat_cadre(
            candidat
        )

        if (
            candidat.statut
            not in [
                Candidat.Statut.AJOUTE,
                Candidat.Statut
                .ENTRETIEN_PLANIFIE,
            ]
        ):
            raise drf_serializers.ValidationError(
                {
                    "detail": (
                        "L'entretien ne peut "
                        "plus être planifié pour "
                        "ce candidat."
                    )
                }
            )

        champ_date = (
            drf_serializers
            .DateTimeField()
        )

        try:
            date_entretien = (
                champ_date.run_validation(
                    request.data.get(
                        "date_entretien_prevue"
                    )
                )
            )
        except (
            drf_serializers
            .ValidationError
        ) as error:
            raise drf_serializers.ValidationError(
                {
                    "date_entretien_prevue": (
                        error.detail
                    )
                }
            )

        # Date passée acceptée pour l'instant : permet d'enregistrer
        # un entretien déjà tenu, en attendant la synchronisation
        # avec le calendrier Outlook.

        # avec le calendrier Outlook. Les emails ne sont alors pas
        # obligatoires.

        # Rédacteurs choisis par le responsable recrutement : leurs
        # emails reçoivent le mail et la relance. L'ancienne saisie
        # libre des emails reste acceptée.
        redacteurs = None

        if "redacteurs" in request.data:
            redacteurs = lire_redacteurs_compte_rendu(
                request.data.get("redacteurs"),
                obligatoire=date_entretien > timezone.now(),
            )
            emails_participants = []

            for profil in redacteurs:
                email = email_profil(profil)
                if email not in emails_participants:
                    emails_participants.append(email)
        else:
            emails_participants = lire_emails_participants(
                request.data.get("emails_participants"),
                obligatoire=date_entretien > timezone.now(),
            )

        # CV obligatoire s'il n'y en a pas encore ; sans nouveau
        # fichier, on garde l'ancien.
        cv = lire_cv(request.FILES.get("cv"))

        if not cv and not candidat.cv:
            raise drf_serializers.ValidationError({
                "cv": "Joignez le CV du candidat (PDF, Word ou image)."
            })

        # Pour l'invitation Outlook : déjà envoyée si l'entretien
        # était planifié, et personnes retirées à prévenir.
        deja_planifie = (
            candidat.statut == Candidat.Statut.ENTRETIEN_PLANIFIE
        )
        ancienne_date = candidat.date_entretien_prevue
        reunion_a_venir = bool(
            deja_planifie
            and ancienne_date
            and ancienne_date > timezone.now()
        )
        anciens_invites = list(
            candidat.emails_participants_entretien or []
        )

        candidat.date_entretien_prevue = (
            date_entretien
        )

        candidat.date_entretien_realisee = (
            None
        )

        candidat.statut = (
            Candidat.Statut
            .ENTRETIEN_PLANIFIE
        )

        # Nouvelle date : le mail de compte rendu et sa relance
        # repartent de cette date.
        candidat.emails_participants_entretien = (
            emails_participants
        )
        candidat.date_mail_compte_rendu = None
        candidat.date_relance_compte_rendu = None

        champs_modifies = [
            "date_entretien_prevue",
            "date_entretien_realisee",
            "statut",
            "emails_participants_entretien",
            "date_mail_compte_rendu",
            "date_relance_compte_rendu",
            "date_modification",
        ]

        if cv:
            # Nouveau CV : l'ancien fichier est supprimé du disque
            if candidat.cv:
                candidat.cv.delete(save=False)

            candidat.cv = cv
            candidat.cv_nom_original = os.path.basename(cv.name)[:255]
            champs_modifies += ["cv", "cv_nom_original"]

        candidat.save(
            update_fields=champs_modifies
        )

        if redacteurs is not None:
            candidat.redacteurs_compte_rendu.set(redacteurs)

        log_action(
            request,
            candidat,
            "INT_PLAN",
            {
                "date_entretien_prevue": (
                    date_entretien.isoformat()
                ),
                "emails_participants": (
                    emails_participants
                ),
                "redacteurs": (
                    [profil.username for profil in redacteurs]
                    if redacteurs is not None
                    else None
                ),
                "cv": candidat.cv_nom_original if cv else None,
            },
        )

        message = "L'entretien a été planifié."

        # Invitation Outlook : rédacteurs + personne qui planifie.
        planificateur = email_profil(get_hr_profile(request))
        invites = list(emails_participants)

        if planificateur and planificateur not in invites:
            invites.append(planificateur)

        if reunion_a_venir:
            # Réunion déjà dans les calendriers : on l'annule pour
            # les personnes retirées, ou pour tous si la nouvelle
            # date est passée (entretien déjà tenu).
            if date_entretien > timezone.now():
                a_annuler = [
                    email for email in anciens_invites
                    if email not in invites
                ]
            else:
                a_annuler = list(
                    dict.fromkeys(anciens_invites + invites)
                )

            annulation = preparer_annulation_entretien(
                candidat, a_annuler, ancienne_date
            )
            if annulation:
                envoyer_email(**annulation)

        # Invitation seulement pour un entretien à venir.
        if date_entretien > timezone.now():
            if envoyer_invitation_entretien(
                candidat,
                invites,
                modification=reunion_a_venir,
            ):
                message += (
                    " Invitation Outlook envoyée à "
                    f"{len(invites)} personne(s)."
                )
            elif invites:
                message += (
                    " L'invitation Outlook n'a pas pu "
                    "être envoyée."
                )

        serializer = self.get_serializer(
            candidat
        )

        return Response(
            {
                "message": message,
                "candidat": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="redacteurs-compte-rendu",
    )
    def modifier_redacteurs_compte_rendu(
        self,
        request,
        pk=None,
    ):
        """
        Ajoute ou change les rédacteurs du compte rendu sans
        reprogrammer l'entretien, tant que le compte rendu
        n'est pas envoyé au DRH.
        """
        candidat = self.get_object()

        self.verifier_candidat_cadre(
            candidat
        )

        if candidat.statut not in [
            Candidat.Statut.ENTRETIEN_PLANIFIE,
            Candidat.Statut.ENTRETIEN_REALISE,
            Candidat.Statut.COMPTE_RENDU_BROUILLON,
        ]:
            raise drf_serializers.ValidationError({
                "detail": (
                    "Les rédacteurs ne peuvent être modifiés "
                    "qu'après la planification et tant que le "
                    "compte rendu n'est pas envoyé."
                )
            })

        redacteurs = lire_redacteurs_compte_rendu(
            request.data.get("redacteurs"),
            obligatoire=True,
        )

        emails = []
        for profil in redacteurs:
            email = email_profil(profil)
            if email not in emails:
                emails.append(email)

        anciens = list(candidat.emails_participants_entretien or [])
        ajoutes = [email for email in emails if email not in anciens]
        retires = [email for email in anciens if email not in emails]

        candidat.emails_participants_entretien = emails
        candidat.save(
            update_fields=[
                "emails_participants_entretien",
                "date_modification",
            ]
        )
        candidat.redacteurs_compte_rendu.set(redacteurs)

        log_action(
            request,
            candidat,
            "UPDATE",
            {
                "redacteurs_compte_rendu": [
                    profil.username for profil in redacteurs
                ],
                "ajoutes": ajoutes,
                "retires": retires,
            },
        )

        message = "Les rédacteurs du compte rendu ont été enregistrés."
        entretien_a_venir = bool(
            candidat.statut == Candidat.Statut.ENTRETIEN_PLANIFIE
            and candidat.date_entretien_prevue
            and candidat.date_entretien_prevue > timezone.now()
        )

        if entretien_a_venir:
            # Réunion Outlook : invitation aux nouveaux rédacteurs,
            # annulation pour ceux qui sont retirés.
            if retires:
                annulation = preparer_annulation_entretien(
                    candidat, retires
                )
                if annulation:
                    envoyer_email(**annulation)

            if ajoutes and envoyer_invitation_entretien(
                candidat, ajoutes
            ):
                message += (
                    " Invitation Outlook envoyée à "
                    f"{len(ajoutes)} nouveau(x) rédacteur(s)."
                )
        elif ajoutes and (
            candidat.date_mail_compte_rendu
            or candidat.statut
            == Candidat.Statut.COMPTE_RENDU_BROUILLON
        ):
            # Le mail « compte rendu à faire » est déjà parti (ou ne
            # partira plus) : les nouveaux rédacteurs le reçoivent
            # tout de suite, avec le lien direct.
            if notifier_compte_rendu_a_faire(
                candidat, destinataires=ajoutes
            ):
                message += (
                    " Le lien du compte rendu a été envoyé à "
                    f"{len(ajoutes)} nouveau(x) rédacteur(s)."
                )

        serializer = self.get_serializer(candidat)

        return Response(
            {
                "message": message,
                "candidat": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path=(
            "terminer-entretien"
        ),
    )
    def terminer_entretien(
        self,
        request,
        pk=None,
    ):
        candidat = self.get_object()

        self.verifier_candidat_cadre(
            candidat
        )

        if (
            candidat.statut
            !=
            Candidat.Statut
            .ENTRETIEN_PLANIFIE
        ):
            raise drf_serializers.ValidationError(
                {
                    "detail": (
                        "L'entretien doit d'abord "
                        "être planifié."
                    )
                }
            )

        valeur_date = request.data.get(
            "date_entretien_realisee"
        )

        if valeur_date:
            champ_date = (
                drf_serializers
                .DateTimeField()
            )

            try:
                date_realisation = (
                    champ_date
                    .run_validation(
                        valeur_date
                    )
                )
            except (
                drf_serializers
                .ValidationError
            ) as error:
                raise (
                    drf_serializers
                    .ValidationError(
                        {
                            (
                                "date_entretien"
                                "_realisee"
                            ): error.detail
                        }
                    )
                )
        else:
            date_realisation = (
                timezone.now()
            )

        if (
            date_realisation
            > timezone.now()
        ):
            raise drf_serializers.ValidationError(
                {
                    (
                        "date_entretien"
                        "_realisee"
                    ): (
                        "La date de réalisation "
                        "ne peut pas être dans "
                        "le futur."
                    )
                }
            )

        candidat.date_entretien_realisee = (
            date_realisation
        )

        candidat.statut = (
            Candidat.Statut
            .ENTRETIEN_REALISE
        )

        try:
            candidat.save(
                update_fields=[
                    (
                        "date_entretien"
                        "_realisee"
                    ),
                    "statut",
                    "date_modification",
                ]
            )

        except DjangoValidationError as error:
            if hasattr(
                error,
                "message_dict",
            ):
                raise (
                    drf_serializers
                    .ValidationError(
                        error.message_dict
                    )
                )

            raise drf_serializers.ValidationError(
                {
                    "detail": error.messages
                }
            )

        log_action(
            request,
            candidat,
            "INT_DONE",
            {
                (
                    "date_entretien"
                    "_realisee"
                ): (
                    date_realisation
                    .isoformat()
                )
            },
        )

        serializer = self.get_serializer(
            candidat
        )

        return Response(
            {
                "message": (
                    "L'entretien est marqué "
                    "comme réalisé. Le compte "
                    "rendu peut maintenant être "
                    "rédigé."
                ),
                "candidat": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["delete"],
        url_path="fiche-test",
    )
    def supprimer_fiche_test(
        self,
        request,
        pk=None,
    ):
        candidat = self.get_object()

        if candidat.est_cadre:
            raise drf_serializers.ValidationError(
                {
                    "detail": (
                        "La fiche de test ne "
                        "concerne pas les cadres."
                    )
                }
            )

        if candidat.fiche_test:
            candidat.fiche_test.delete(
                save=False
            )

        candidat.fiche_test = None

        candidat.save()

        log_action(
            request,
            candidat,
            "TEST_DEL",
        )

        serializer = self.get_serializer(
            candidat
        )

        return Response(
            {
                "message": (
                    "La fiche de test "
                    "a été supprimée."
                ),
                "candidat": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

class CompteRenduEntretienCadreViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = "candidat__processus__demande__"
    champ_candidat = "candidat"

    queryset = (
        CompteRenduEntretienCadre.objects
        .select_related(
            "candidat",
            "candidat__processus",
            "candidat__processus__demande",
            "candidat__processus__demande__poste",
            "cree_par",
            "valide_par",
        )
        .all()
    )

    serializer_class = (
        CompteRenduEntretienCadreSerializer
    )

    # Accès habituel, ou rédacteur choisi à la planification
    permission_classes = [
        PermissionCompteRendu,
    ]

    def get_queryset(self):
        queryset = super().get_queryset()

        if acces_recrutement_complet(self.request, self):
            return queryset

        # Rédacteur : ses candidats uniquement
        return queryset.filter(
            candidat__redacteurs_compte_rendu=get_hr_profile(
                self.request
            )
        )

    def verifier_redacteur(self, candidat):
        """Un rédacteur ne travaille que sur ses candidats."""
        if acces_recrutement_complet(self.request, self):
            return

        profil = get_hr_profile(self.request)

        if not (
            profil
            and candidat.redacteurs_compte_rendu
            .filter(pk=profil.pk)
            .exists()
        ):
            raise PermissionDenied(
                "Vous n’êtes pas rédacteur du compte "
                "rendu de ce candidat."
            )

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = [
        "candidat",
        "candidat__processus",
        "statut",
        "decision_finale",
    ]

    search_fields = [
        "reference",
        "candidat__nom",
        "candidat__prenom",
        "candidat__email",
        "poste",
    ]

    ordering_fields = [
        "date_entretien",
        "date_creation",
        "date_modification",
        "date_validation",
        "date_envoi",
    ]

    ordering = [
        "-date_creation",
    ]

    def perform_create(
        self,
        serializer,
    ):
        profil = get_hr_profile(
            self.request
        )

        if not profil:
            raise ValidationError(
                {
                    "detail": (
                        "Profil utilisateur "
                        "introuvable."
                    )
                }
            )

        candidat = (
            serializer
            .validated_data["candidat"]
        )

        self.verifier_redacteur(candidat)

        if not candidat.est_cadre:
            raise ValidationError(
                {
                    "candidat": (
                        "Le compte rendu concerne "
                        "uniquement un candidat cadre."
                    )
                }
            )

        # Entretien passé mais pas encore marqué réalisé : le
        # rédacteur, prévenu par mail, peut tout de même commencer.
        if (
            candidat.statut
            == Candidat.Statut.ENTRETIEN_PLANIFIE
            and entretien_a_rediger(candidat)
        ):
            candidat.date_entretien_realisee = (
                candidat.date_entretien_prevue
            )
            candidat.statut = (
                Candidat.Statut.ENTRETIEN_REALISE
            )

        if (
            candidat.statut
            !=
            Candidat.Statut
            .ENTRETIEN_REALISE
        ):
            raise ValidationError(
                {
                    "candidat": (
                        "L'entretien doit être "
                        "terminé avant de rédiger "
                        "le compte rendu."
                    )
                }
            )

        compte_rendu = serializer.save(
            cree_par=profil
        )

        candidat.statut = (
            Candidat.Statut
            .COMPTE_RENDU_BROUILLON
        )

        candidat.save(
            update_fields=[
                "statut",
                "date_entretien_realisee",
                "date_modification",
            ]
        )

        log_action(
            self.request,
            compte_rendu,
            "CR_CREATE",
        )

    def perform_update(
        self,
        serializer,
    ):
        compte_rendu = (
            serializer.instance
        )

        if (
            compte_rendu.statut
            ==
            CompteRenduEntretienCadre
            .Statut.ENVOYE
        ):
            raise ValidationError(
                {
                    "detail": (
                        "Un compte rendu déjà  "
                        "envoyé ne peut plus "
                        "être modifié."
                    )
                }
            )

        # Un rédacteur ne peut pas déplacer le compte rendu
        # vers un autre candidat.
        self.verifier_redacteur(
            serializer.validated_data.get(
                "candidat",
                compte_rendu.candidat,
            )
        )

        with transaction.atomic():
            instance = serializer.save()

            log_action(
                self.request,
                instance,
                "CR_UPDATE",
            )

            # Une partie décochée (« Participer ») alors que les
            # autres sont déjà soumises : le compte rendu est complet.
            if instance.toutes_parties_soumises:
                self.finaliser(
                    instance,
                    get_hr_profile(self.request),
                )

    def perform_destroy(
        self,
        instance,
    ):
        if (
            instance.statut
            ==
            CompteRenduEntretienCadre
            .Statut.ENVOYE
        ):
            raise ValidationError(
                {
                    "detail": (
                        "Un compte rendu envoyé "
                        "ne peut pas être supprimé."
                    )
                }
            )

        candidat = instance.candidat

        log_action(
            self.request,
            instance,
            "CR_DELETE",
            self.reference_journal(instance),
        )

        instance.delete()

        candidat.statut = (
            Candidat.Statut
            .ENTRETIEN_REALISE
        )

        candidat.save(
            update_fields=[
                "statut",
                "date_modification",
            ]
        )

    @action(
        detail=True,
        methods=["get"],
        url_path="pdf",
    )
    def telecharger_pdf(
        self,
        request,
        pk=None,
    ):
        close_old_connections()
        compte_rendu = (
            self.get_object()
        )

        contenu_pdf = (
            generer_pdf_compte_rendu(
                compte_rendu
            )
        )

        reference = (
            compte_rendu.reference
            or f"CR-{compte_rendu.pk}"
        )

        response = HttpResponse(
            contenu_pdf,
            content_type="application/pdf",
        )

        response[
            "Content-Disposition"
        ] = (
            f'attachment; filename="'
            f'{reference}.pdf"'
        )

        log_action(
            request,
            compte_rendu,
            "CR_PDF",
        )

        return response

    LIBELLES_PARTIE = {"rh": "RH", "manager": "Manager"}

    def lire_partie(self, request):
        partie = str(request.data.get("partie", "")).strip().lower()

        if partie not in self.LIBELLES_PARTIE:
            raise ValidationError(
                {"partie": "Partie inconnue : « rh » ou « manager »."}
            )

        return partie

    def compte_rendu_verrouille(self):
        """Compte rendu relu et verrouillé pour la durée de la transaction."""
        return (
            CompteRenduEntretienCadre.objects
            .select_for_update()
            .select_related(
                "candidat",
                "candidat__processus",
                "candidat__processus__demande",
            )
            .get(pk=self.get_object().pk)
        )

    def finaliser(self, compte_rendu, profil):
        """
        Toutes les parties qui participent sont soumises : décision
        finale calculée (Retenu seulement si toutes disent Retenu),
        envoi au DRH, puis mise à jour du candidat.
        À appeler dans une transaction : si le mail ne part pas,
        tout est annulé (y compris la dernière soumission).
        """
        candidat = compte_rendu.candidat

        if candidat.statut not in [
            Candidat.Statut.ENTRETIEN_REALISE,
            Candidat.Statut.COMPTE_RENDU_BROUILLON,
        ]:
            raise ValidationError(
                {
                    "detail": (
                        "Le compte rendu ne peut pas être finalisé "
                        "dans l'état actuel du candidat."
                    )
                }
            )

        decision = compte_rendu.decision_calculee()

        compte_rendu.decision_finale = decision
        compte_rendu.statut = CompteRenduEntretienCadre.Statut.VALIDE
        compte_rendu.valide_par = profil
        compte_rendu.date_validation = timezone.now()

        try:
            compte_rendu.full_clean()
        except DjangoValidationError as error:
            if hasattr(error, "message_dict"):
                raise ValidationError(error.message_dict)

            raise ValidationError({"detail": error.messages})

        compte_rendu.save()

        try:
            envoye = envoyer_compte_rendu_cadre(compte_rendu)
        except ImproperlyConfigured as error:
            raise ValidationError({"email": str(error)})
        except Exception as error:
            raise ValidationError(
                {
                    "email": (
                        "Le compte rendu n'a pas pu être envoyé "
                        f"au DRH : {str(error)}"
                    )
                }
            )

        # Mail non parti : l'erreur annule toute la transaction.
        if not envoye:
            raise ValidationError(
                {
                    "detail": (
                        "Le compte rendu n'a pas pu être envoyé au "
                        "DRH (aucune adresse DRH ou erreur du serveur "
                        "mail). Rien n'a été enregistré : réessayez "
                        "plus tard ou prévenez l'administrateur."
                    )
                }
            )

        compte_rendu.statut = CompteRenduEntretienCadre.Statut.ENVOYE
        compte_rendu.date_envoi = timezone.now()
        compte_rendu.save(
            update_fields=["statut", "date_envoi", "date_modification"]
        )

        if decision == CompteRenduEntretienCadre.DecisionFinale.RETENU:
            candidat.statut = Candidat.Statut.RETENU
            candidat.save(update_fields=["statut", "date_modification"])
            taches = creer_taches_preparation_cadre(
                candidat=candidat,
                cree_par=profil,
            )
        else:
            candidat.statut = Candidat.Statut.NON_RETENU
            candidat.save(update_fields=["statut", "date_modification"])
            supprimer_taches_si_non_retenu(candidat)
            taches = []

        log_action(
            self.request,
            compte_rendu,
            "CR_SEND",
            {
                "decision_finale": decision,
                "nombre_taches_creees": len(taches),
            },
        )

        return decision, taches

    def reponse(self, compte_rendu, message, decision=None, taches=None):
        return Response(
            {
                "message": message,
                "envoye": compte_rendu.statut
                == CompteRenduEntretienCadre.Statut.ENVOYE,
                "candidat_retenu": (
                    decision
                    == CompteRenduEntretienCadre.DecisionFinale.RETENU
                ),
                "nombre_taches_preparation": len(taches or []),
                "compte_rendu": self.get_serializer(compte_rendu).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="soumettre-partie")
    def soumettre_partie(self, request, pk=None):
        """
        Un intervenant soumet sa partie (RH ou Manager) : elle est
        vérifiée puis verrouillée. Quand toutes les parties qui
        participent sont soumises, le compte rendu part au DRH.
        """
        profil = get_hr_profile(request)

        if not profil:
            raise ValidationError({"detail": "Profil utilisateur introuvable."})

        partie = self.lire_partie(request)
        libelle = self.LIBELLES_PARTIE[partie]

        with transaction.atomic():
            compte_rendu = self.compte_rendu_verrouille()
            self.verifier_redacteur(compte_rendu.candidat)

            if compte_rendu.statut == CompteRenduEntretienCadre.Statut.ENVOYE:
                raise ValidationError(
                    {"detail": "Le compte rendu a déjà été envoyé au DRH."}
                )

            if not getattr(compte_rendu, f"redacteur_{partie}"):
                raise ValidationError(
                    {
                        "partie": (
                            f"La partie {libelle} ne participe pas : "
                            "cochez « Participer » d'abord."
                        )
                    }
                )

            if getattr(compte_rendu, f"partie_{partie}_soumise"):
                raise ValidationError(
                    {"partie": f"La partie {libelle} est déjà soumise."}
                )

            erreurs = getattr(compte_rendu, f"verifier_avis_{partie}")()

            if not compte_rendu.date_entretien:
                erreurs["date_entretien"] = (
                    "La date de l’entretien est obligatoire."
                )

            if erreurs:
                raise ValidationError(erreurs)

            setattr(compte_rendu, f"partie_{partie}_soumise", True)
            setattr(compte_rendu, f"date_soumission_{partie}", timezone.now())
            setattr(compte_rendu, f"soumis_par_{partie}", profil)
            compte_rendu.save()

            log_action(
                request,
                compte_rendu,
                "CR_UPDATE",
                {"partie_soumise": partie},
            )

            decision, taches = None, []

            if compte_rendu.toutes_parties_soumises:
                decision, taches = self.finaliser(compte_rendu, profil)

        if decision:
            message = (
                f"Partie {libelle} soumise. Toutes les parties sont "
                "soumises : le compte rendu a été envoyé au DRH "
                f"(décision : {compte_rendu.get_decision_finale_display()})."
            )
        else:
            message = (
                f"Partie {libelle} soumise. Le compte rendu partira au "
                "DRH dès que l'autre partie sera soumise."
            )

        return self.reponse(compte_rendu, message, decision, taches)

    @action(detail=True, methods=["post"], url_path="rouvrir-partie")
    def rouvrir_partie(self, request, pk=None):
        """
        Rouvre une partie soumise pour la corriger, tant que le compte
        rendu n'est pas envoyé au DRH. Réservé à la personne qui l'a
        soumise, ou à un accès Recrutement complet.
        """
        partie = self.lire_partie(request)
        libelle = self.LIBELLES_PARTIE[partie]
        profil = get_hr_profile(request)

        with transaction.atomic():
            compte_rendu = self.compte_rendu_verrouille()
            self.verifier_redacteur(compte_rendu.candidat)

            if compte_rendu.statut == CompteRenduEntretienCadre.Statut.ENVOYE:
                raise ValidationError(
                    {
                        "detail": (
                            "Le compte rendu a déjà été envoyé au DRH : "
                            "il n'est plus modifiable."
                        )
                    }
                )

            if not getattr(compte_rendu, f"partie_{partie}_soumise"):
                raise ValidationError(
                    {"partie": f"La partie {libelle} n'est pas soumise."}
                )

            auteur_id = getattr(compte_rendu, f"soumis_par_{partie}_id")

            if not acces_recrutement_complet(request, self) and (
                not profil or profil.pk != auteur_id
            ):
                raise PermissionDenied(
                    "Seule la personne qui a soumis cette partie "
                    "peut la rouvrir."
                )

            setattr(compte_rendu, f"partie_{partie}_soumise", False)
            setattr(compte_rendu, f"date_soumission_{partie}", None)
            setattr(compte_rendu, f"soumis_par_{partie}", None)
            compte_rendu.save()

            log_action(
                request,
                compte_rendu,
                "CR_UPDATE",
                {"partie_rouverte": partie},
            )

        return self.reponse(
            compte_rendu,
            f"La partie {libelle} est rouverte : modifiez-la puis "
            "soumettez-la de nouveau.",
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="valider-envoyer",
    )
    def valider_envoyer(
        self,
        request,
        pk=None,
    ):
        """
        Ancien bouton « Valider et envoyer » : n'envoie plus que si
        toutes les parties sont soumises (décision calculée).
        """
        profil = get_hr_profile(request)

        if not profil:
            raise ValidationError({"detail": "Profil utilisateur introuvable."})

        with transaction.atomic():
            compte_rendu = self.compte_rendu_verrouille()

            if compte_rendu.statut == CompteRenduEntretienCadre.Statut.ENVOYE:
                return self.reponse(
                    compte_rendu,
                    "Le compte rendu a déjà été envoyé au DRH.",
                )

            if not compte_rendu.toutes_parties_soumises:
                raise ValidationError(
                    {
                        "detail": (
                            "Chaque partie doit être soumise par son "
                            "intervenant : le compte rendu part alors "
                            "automatiquement au DRH."
                        )
                    }
                )

            decision, taches = self.finaliser(compte_rendu, profil)

        return self.reponse(
            compte_rendu,
            "Le compte rendu a été envoyé au DRH.",
            decision,
            taches,
        )


class MesComptesRendusViewSet(viewsets.ViewSet):
    """
    Page « Mes comptes rendus à rédiger » : candidats dont
    l'utilisateur connecté est rédacteur du compte rendu.
    Ouverte à tout profil RH actif ; la liste est vide pour
    les autres.
    """

    def get_candidats(self):
        profil = get_hr_profile(self.request)

        if not profil:
            return Candidat.objects.none()

        return (
            Candidat.objects
            .filter(
                redacteurs_compte_rendu=profil,
                processus__demande__type_recrutement=(
                    DemandeRecrutement.TypeRecrutement.CADRE
                ),
            )
            .exclude(statut=Candidat.Statut.AJOUTE)
            .select_related(
                "processus__demande__poste",
                "compte_rendu_cadre",
            )
            .order_by("-date_entretien_prevue")
        )

    def list(self, request):
        return Response(
            [
                candidat_pour_redacteur(candidat, get_hr_profile(request))
                for candidat in self.get_candidats()
            ]
        )

    def retrieve(self, request, pk=None):
        candidat = get_object_or_404(self.get_candidats(), pk=pk)

        return Response(
            candidat_pour_redacteur(candidat, get_hr_profile(request))
        )

    @action(detail=True, methods=["get"], url_path="cv")
    def cv(self, request, pk=None):
        """
        CV du candidat : pour ses rédacteurs, et pour les
        personnes ayant l'accès Recrutement.
        """
        if acces_recrutement_complet(request, self):
            candidats = filtrer_confidentiels(
                request,
                Candidat.objects.all(),
                "processus__demande__",
                candidat="pk",
            )
        else:
            candidats = self.get_candidats()

        candidat = get_object_or_404(candidats, pk=pk)

        if not candidat.cv:
            raise drf_serializers.ValidationError(
                {"detail": "Aucun CV pour ce candidat."}
            )

        nom = candidat.cv_nom_original or os.path.basename(candidat.cv.name)

        return FileResponse(
            candidat.cv.open("rb"),
            as_attachment=True,
            filename=nom,
            content_type=(
                mimetypes.guess_type(nom)[0]
                or "application/octet-stream"
            ),
        )

class TachePreparationEmbaucheViewSet(
    RecrutementsConfidentiels,
    viewsets.ModelViewSet,
):
    chemin_demande = "candidat__processus__demande__"

    serializer_class = (
        TachePreparationEmbaucheSerializer
    )

    queryset = (
        TachePreparationEmbauche.objects
        .select_related(
            "candidat",
            "candidat__processus",
            "candidat__processus__demande",
            "assignee_a",
            "cree_par",
            "terminee_par",
        )
        .order_by(
            "statut",
            "service",
            "date_creation",
        )
    )

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = {
        "candidat": ["exact"],
        "candidat__processus": ["exact"],
        "service": ["exact"],
        "statut": ["exact"],
        "assignee_a": ["exact"],
        "terminee_par": ["exact"],
    }

    search_fields = [
        "candidat__nom",
        "candidat__prenom",
        "candidat__email",
        "libelle",
        "commentaire",
    ]

    ordering_fields = [
        "date_creation",
        "date_modification",
        "service",
        "statut",
    ]

    ordering = [
        "statut",
        "service",
        "date_creation",
    ]

    http_method_names = [
        "get",
        "patch",
        "post",
        "head",
        "options",
    ]

    @action(
        detail=True,
        methods=["post"],
        url_path="renvoyer-notification",
    )
    def renvoyer_notification(
        self,
        request,
        pk=None,
    ):
        """
        Renvoie l'e-mail pour toutes les tâches
        du même service et du même candidat.
        """
        tache = self.get_object()
        candidat = tache.candidat

        if not candidat.est_cadre:
            raise ValidationError(
                {
                    "detail": (
                        "Les notifications de préparation "
                        "concernent uniquement les candidats cadres."
                    )
                }
            )

        taches_service = list(
            TachePreparationEmbauche.objects
            .filter(
                candidat=candidat,
                service=tache.service,
            )
            .order_by("type_tache")
        )

        if not taches_service:
            raise ValidationError(
                {
                    "detail": (
                        "Aucune tâche n'est disponible "
                        "pour ce service."
                    )
                }
            )

        resultat_service = {
            "envoye": False,
            "destinataires": [],
            "erreur": (
                "Aucun résultat d'envoi disponible."
            ),
        }

        resultats = (
            notifier_services_preparation_cadre(
                candidat=candidat,
                taches=taches_service,
            )
            or {}
        )

        if isinstance(resultats, dict):
            resultat_service = resultats.get(
                tache.service,
                resultat_service,
            )

        tache.refresh_from_db()

        envoi_reussi = bool(
            resultat_service.get("envoye", False)
        )

        log_action(
            request,
            tache,
            "MAIL_RETRY",
            {
                "service": tache.service,
                "envoye": envoi_reussi,
            },
        )

        code_reponse = (
            status.HTTP_200_OK
            if envoi_reussi
            else status.HTTP_400_BAD_REQUEST
        )

        message = (
            "La notification a été renvoyée avec succès."
            if envoi_reussi
            else (
                resultat_service.get("erreur")
                or "La notification n'a pas pu être envoyée."
            )
        )

        return Response(
            {
                "message": message,
                "resultat": resultat_service,
                "tache": self.get_serializer(tache).data,
            },
            status=code_reponse,
        )
    
class RetourRHCandidatViewSet(RecrutementsConfidentiels, ModelViewSet):
    chemin_demande = "candidat__processus__demande__"

    queryset = (
        RetourRHCandidat.objects
        .select_related(
            "candidat",
            "candidat__processus",
        )
        .prefetch_related("documents")
        .order_by("-date_creation")
    )

    serializer_class = RetourRHCandidatSerializer

    filterset_fields = {
        "candidat": ["exact"],
        "candidat__processus": ["exact"],
        "liste_imprimee": ["exact"],
        "liste_remise": ["exact"],
    }

    search_fields = [
        "candidat__nom",
        "candidat__prenom",
        "responsable_rh",
    ]

class DocumentCandidatViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = "retour_rh__candidat__processus__demande__"

    queryset = (
        DocumentCandidat.objects
        .select_related(
            "retour_rh",
            "retour_rh__candidat",
        )
        .all()
    )

    serializer_class = (
        DocumentCandidatSerializer
    )

    filter_backends = [
        DjangoFilterBackend,
    ]

    filterset_fields = [
        "retour_rh",
        "recu",
    ]

    # Les documents sont créés automatiquement
    # lors de la création du Retour RH.
    http_method_names = [
        "get",
        "post",
        "patch",
        "head",
        "options",
    ]


class EmbaucheViewSet(RecrutementsConfidentiels, ModelViewSet):
    chemin_demande = "candidat__processus__demande__"

    serializer_class = EmbaucheSerializer

    queryset = (
        Embauche.objects
        .select_related(
            "candidat",
            "candidat__processus",
            "candidat__processus__demande",
            "candidat__processus__demande__poste",
            "candidat__processus__demande__departement",
            "employe",
        )
        .prefetch_related(
            "candidat__retour_rh__documents",
        )
        .order_by("-date_creation")
    )

    filterset_fields = {
        "candidat": ["exact"],
        "candidat__processus": ["exact"],
        "type_contrat": ["exact"],
        "date_confirmation": [
            "isnull",
        ],
    }

    search_fields = [
        "candidat__nom",
        "candidat__prenom",
        "candidat__email",
        "candidat__telephone",
        "verificateur",
    ]

    ordering_fields = [
        "date_creation",
        "date_confirmation",
        "date_debut_contrat",
    ]

    ordering = [
        "-date_creation",
    ]

    @action(
        detail=True,
        methods=["get"],
        url_path="fiche-poste",
    )
    def fiche_poste(self, request, pk=None):
        embauche = self.get_object()

        if not embauche.confirmee:
            raise ValidationError({
                "detail": (
                    "La fiche de poste est disponible après "
                    "la confirmation de l’embauche."
                )
            })

        contenu = generer_fiche_poste(embauche)
        nom_fichier = (
            f"fiche_de_poste_{embauche.candidat.nom}_"
            f"{embauche.candidat.prenom}.docx"
        ).replace(" ", "_")

        reponse = HttpResponse(
            contenu.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
        )
        reponse["Content-Disposition"] = (
            f'attachment; filename="{nom_fichier}"'
        )
        return reponse

    def perform_destroy(self, instance):
        if instance.date_confirmation:
            raise ValidationError(
                {
                    "detail": (
                        "Une embauche confirmée "
                        "ne peut pas être supprimée."
                    )
                }
            )

        instance.delete()

    def verifier_informations_embauche(
        self,
        embauche,
    ):
        erreurs = {}

        est_cadre = embauche.est_cadre

        # La date de vérification et le vérificateur ne sont plus
        # saisis à l'écran : ils sont remplis automatiquement
        # (date du jour, utilisateur connecté) et restent facultatifs.

        if not embauche.date_debut_contrat:
            erreurs["date_debut_contrat"] = (
                "La date de début du contrat "
                "est obligatoire."
            )

        if est_cadre:
            if not embauche.dossier_embauche_complet:
                erreurs["dossier_embauche_complet"] = (
                    "Le dossier d'embauche doit être complet."
                )

            if not embauche.contrat_travail_signe:
                erreurs["contrat_travail_signe"] = (
                    "Le contrat de travail signé doit être confirmé."
                )

            # La journée d'intégration et la communication des deux
            # documents sont vérifiées lors de la clôture finale.
            # L'e-mail envoyé après confirmation marque automatiquement
            # le RI et le Code société comme communiqués.
        else:
            if not embauche.signe_candidat:
                erreurs["signe_candidat"] = (
                    "La signature du candidat doit être confirmée."
                )

            if not embauche.signe_employeur:
                erreurs["signe_employeur"] = (
                    "La signature de l'employeur doit être confirmée."
                )

        if erreurs:
            raise ValidationError(erreurs)

    def verifier_quota_contrat(
        self,
        embauche,
    ):
        processus = (
            embauche
            .candidat
            .processus
        )

        demande = processus.demande

        if (
            embauche.type_contrat
            == Embauche.TypeContrat.CDI
        ):
            quota = demande.nombre_cdi
        else:
            quota = demande.nombre_cdd

        # On compte uniquement les personnes
        # toujours réellement embauchées.
        embauches_actives = (
            Embauche.objects
            .filter(
                candidat__processus=processus,
                candidat__statut=(
                    Candidat.Statut.EMBAUCHE
                ),
                type_contrat=(
                    embauche.type_contrat
                ),
                date_confirmation__isnull=False,
                desistement__isnull=True,
            )
            .exclude(
                pk=embauche.pk
            )
            .count()
        )

        if embauches_actives >= quota:
            raise ValidationError({
                "type_contrat": (
                    f"Le quota de {quota} contrat(s) "
                    f"{embauche.type_contrat} "
                    "est deja atteint."
                )
            })

    @action(
        detail=True,
        methods=["post"],
        url_path="confirmer",
    )
    def confirmer(self, request, pk=None):
        with transaction.atomic():
            embauche = (
                Embauche.objects
                .select_for_update()
                .select_related(
                    "candidat",
                    "candidat__processus",
                    "candidat__processus__demande",
                )
                .prefetch_related(
                    "candidat__retour_rh__documents",
                )
                .get(pk=self.get_object().pk)
            )

            demande = embauche.candidat.processus.demande
            est_cadre = (
                demande.type_recrutement
                == DemandeRecrutement.TypeRecrutement.CADRE
            )

            # Une embauche déjà  confirmée n'est pas recréée. Pour un
            # cadre, l'action permet toutefois de retenter un e-mail
            # qui aurait échoué lors de la première confirmation.
            deja_confirmee = bool(embauche.date_confirmation)

            if not deja_confirmee:
                if est_cadre:
                    statuts_autorises = [
                        Candidat.Statut.RETENU,
                        Candidat.Statut.EMBAUCHE,
                    ]
                    message_statut = (
                        "Seul un candidat cadre retenu peut être embauché."
                    )
                else:
                    statuts_autorises = [
                        Candidat.Statut.RECU,
                        Candidat.Statut.EMBAUCHE,
                    ]
                    message_statut = (
                        "Seul un candidat ouvrier reçu peut être embauché."
                    )

                if embauche.candidat.statut not in statuts_autorises:
                    raise ValidationError({"detail": message_statut})

                # La liste des dossiers à fournir est facultative :
                # elle n'est plus exigée pour confirmer l'embauche.
                self.verifier_informations_embauche(embauche)
                self.verifier_quota_contrat(embauche)

                embauche.date_confirmation = timezone.now()
                embauche.save(
                    update_fields=[
                        "date_confirmation",
                        "date_modification",
                    ]
                )

                candidat = embauche.candidat
                candidat.statut = Candidat.Statut.EMBAUCHE
                candidat.save(
                    update_fields=[
                        "statut",
                        "date_modification",
                    ]
                )

        resultat_email = None

        # Candidat cadre sans e-mail : pas d'envoi, le RI et le Code
        # société sont remis en main propre et cochés à la main.
        if (
            est_cadre
            and embauche.envoi_documents_cadre_requis
            and not embauche.documents_cadre_email_envoyes
        ):
            resultat_email = envoyer_documents_onboarding_cadre(
                embauche
            )

            # Recharge les champs de traçabilité modifiés par le
            # service d'e-mail avant de construire la réponse.
            embauche.refresh_from_db()

            if not resultat_email.get("envoye"):
                return Response(
                    {
                        "detail": (
                            "L'embauche a été confirmée, mais l'envoi du "
                            "RI et du Code société a échoué."
                        ),
                        "email": resultat_email,
                        "embauche": self.get_serializer(embauche).data,
                    },
                    status=status.HTTP_502_BAD_GATEWAY,
                )

        serializer = self.get_serializer(
            embauche
        )

        return Response(
            {
                **serializer.data,
                "email_onboarding": resultat_email,
            },
            status=status.HTTP_200_OK,
        )

class DesistementEmbaucheViewSet(
    ViewSetRecrutementBase
):
    chemin_demande = "embauche__candidat__processus__demande__"


    serializer_class = (
        DesistementEmbaucheSerializer
    )

    queryset = (
        DesistementEmbauche.objects
        .select_related(
            "embauche",
            "embauche__candidat",
            "embauche__candidat__processus",
            (
                "embauche__candidat__processus__"
                "demande"
            ),
            (
                "embauche__candidat__processus__"
                "demande__poste"
            ),
            "enregistre_par",
        )
        .order_by(
            "-date_enregistrement"
        )
    )

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = {
        "embauche": [
            "exact",
        ],

        "embauche__candidat": [
            "exact",
        ],

        "embauche__candidat__processus": [
            "exact",
        ],

        "relancer_recrutement": [
            "exact",
        ],

        "date_desistement": [
            "exact",
            "gte",
            "lte",
        ],

        "date_reprise_recrutement": [
            "exact",
            "gte",
            "lte",
            "isnull",
        ],
    }

    search_fields = [
        "embauche__candidat__nom",
        "embauche__candidat__prenom",
        "embauche__candidat__email",
        (
            "embauche__candidat__processus__"
            "demande__reference"
        ),
        (
            "embauche__candidat__processus__"
            "demande__poste__name"
        ),
        "motif",
        "commentaire",
    ]

    ordering_fields = [
        "date_desistement",
        "date_reprise_recrutement",
        "date_enregistrement",
    ]

    ordering = [
        "-date_enregistrement",
    ]

    def create(
        self,
        request,
        *args,
        **kwargs,
    ):
        serializer = self.get_serializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        embauche = (
            serializer
            .validated_data[
                "embauche"
            ]
        )

        with transaction.atomic():
            # Verrouillage afin d'éviter que deux
            # désistements soient enregistrés
            # simultanément pour la même embauche.
            embauche_verrouillee = (
                Embauche.objects
                .select_for_update()
                .select_related(
                    "candidat",
                    "candidat__processus",
                    (
                        "candidat__processus__"
                        "demande"
                    ),
                )
                .get(pk=embauche.pk)
            )

            if not embauche_verrouillee.confirmee:
                raise ValidationError({
                    "embauche": (
                        "Cette embauche n'a pas "
                        "encore été confirmée."
                    )
                })

            if (
                DesistementEmbauche.objects
                .filter(
                    embauche=(
                        embauche_verrouillee
                    )
                )
                .exists()
            ):
                raise ValidationError({
                    "embauche": (
                        "Le désistement de cette "
                        "personne a déjà  été "
                        "enregistré."
                    )
                })

            desistement = serializer.save(
                embauche=(
                    embauche_verrouillee
                )
            )

            processus = (
                embauche_verrouillee
                .candidat
                .processus
            )

            # Le candidat reste dans l'historique, mais ne doit plus
            # être compté parmi les reçus ou les embauchés actifs.
            Candidat.objects.filter(
                pk=embauche_verrouillee.candidat_id
            ).update(
                statut=Candidat.Statut.DESISTE,
                date_modification=timezone.now(),
            )

            embauche_verrouillee.candidat.refresh_from_db()

            if desistement.relancer_recrutement:
                # Dans les deux parcours, la reprise commence à
                # l'étape 2 : candidatures et entretiens pour les
                # cadres, fiche de transparence pour les ouvriers.
                etape_reprise = 2

                processus.statut = (
                    ProcessusRecrutement.Statut.RELANCE_DESISTEMENT
                )
                processus.etape_actuelle = etape_reprise
                processus.etapes_terminees = [
                    numero
                    for numero in processus.etapes_terminees
                    if numero < etape_reprise
                ]

                # La date_cloture existante est volontairement
                # conservée : elle représente la première clôture.
                processus.save(
                    update_fields=[
                        "statut",
                        "etape_actuelle",
                        "etapes_terminees",
                        "date_modification",
                    ]
                )

            log_action(
                request,
                desistement,
                "DESISTEMENT",
                changes={
                    "embauche_id": (
                        embauche_verrouillee.id
                    ),

                    "candidat_id": (
                        embauche_verrouillee
                        .candidat_id
                    ),

                    "date_desistement": (
                        str(
                            desistement
                            .date_desistement
                        )
                    ),

                    "relancer_recrutement": (
                        desistement
                        .relancer_recrutement
                    ),

                    "date_reprise_recrutement": (
                        str(
                            desistement
                            .date_reprise_recrutement
                        )
                        if desistement
                        .date_reprise_recrutement
                        else None
                    ),
                },
            )

        serializer_reponse = (
            self.get_serializer(
                desistement
            )
        )

        return Response(
            {
                "message": (
                    "Le désistement a été "
                    "enregistré."
                ),

                "desistement": (
                    serializer_reponse.data
                ),

                "reprise_recrutement": {
                    "demandee": (
                        desistement
                        .relancer_recrutement
                    ),

                    "date_prevue": (
                        desistement
                        .date_reprise_recrutement
                    ),

                    "processus_cree": False,
                },
            },
            status=status.HTTP_201_CREATED,
        )

    def perform_destroy(
        self,
        instance,
    ):

        instance.delete()

    @action(
        detail=False,
        methods=["get"],
        url_path="a-reprendre",
    )
    def a_reprendre(
        self,
        request,
    ):
        desistements = (
            self.get_queryset()
            .filter(
                relancer_recrutement=True,
                date_reprise_recrutement__lte=(
                    timezone.localdate()
                ),
                date_nouvelle_cloture__isnull=True,
            )
        )

        page = self.paginate_queryset(
            desistements
        )

        if page is not None:
            serializer = self.get_serializer(
                page,
                many=True,
            )

            return (
                self.get_paginated_response(
                    serializer.data
                )
            )

        serializer = self.get_serializer(
            desistements,
            many=True,
        )

        return Response(
            serializer.data
        )
