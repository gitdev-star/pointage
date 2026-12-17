from rest_framework.permissions import (
    SAFE_METHODS,
    BasePermission,
)

from accounts.permissions import (
    get_hr_profile,
    is_service_request,
)


class PermissionRecrutement(BasePermission):
    """
    Lecture :
    perm_recruitment_read.

    Écriture :
    perm_recruitment_write.

    Le Directeur RH et les appels internes
    disposent automatiquement de l'accès.
    """

    message = (
        "Vous n’avez pas la permission "
        "d’accéder au module Recrutement."
    )

    def has_permission(self, request, view):
        if is_service_request(request):
            return True

        profil = get_hr_profile(request)

        if not profil or not profil.is_active:
            return False

        if profil.is_director:
            return True

        if request.method in SAFE_METHODS:
            return profil.has_perm(
                "recruitment_read"
            )

        return profil.has_perm(
            "recruitment_write"
        )

    def has_object_permission(
        self,
        request,
        view,
        objet,
    ):
        return self.has_permission(
            request,
            view,
        )

class PermissionRecrutementLecture(BasePermission):
    """
    Actions de consultation envoyées en POST (export Excel) :
    le droit de lecture du recrutement suffit.
    """

    message = PermissionRecrutement.message

    def has_permission(self, request, view):
        if is_service_request(request):
            return True

        profil = get_hr_profile(request)

        if not profil or not profil.is_active:
            return False

        return profil.has_perm("recruitment_read") or profil.has_perm("recruitment_write")


def acces_recrutement_complet(request, view):
    """
    Accès habituel du module Recrutement (directeur,
    recruitment_read / recruitment_write, appels internes).
    """
    return PermissionRecrutement().has_permission(request, view)


class PermissionCompteRendu(BasePermission):
    """
    Compte rendu d'entretien cadre.

    Accès habituel du module Recrutement, ou rédacteur choisi
    à la planification : il peut lire, rédiger, valider et
    envoyer au DRH le compte rendu de ses candidats uniquement,
    sans pouvoir le supprimer.
    """

    message = (
        "Vous n’êtes pas rédacteur de ce compte rendu."
    )

    def has_permission(self, request, view):
        if acces_recrutement_complet(request, view):
            return True

        profil = get_hr_profile(request)

        if not profil or not profil.is_active:
            return False

        if getattr(view, "action", None) == "destroy":
            return False

        return profil.candidats_compte_rendu.exists()

    def has_object_permission(
        self,
        request,
        view,
        objet,
    ):
        if acces_recrutement_complet(request, view):
            return True

        profil = get_hr_profile(request)

        return bool(
            profil
            and objet.candidat.redacteurs_compte_rendu
            .filter(pk=profil.pk)
            .exists()
        )


class PermissionDemandeRecrutement(BasePermission):
    """
    Permission réservée aux demandes de recrutement.

    Lecture :
    perm_recruitment_requests_read.

    Écriture :
    perm_recruitment_requests_write.

    Les anciennes permissions recruitment_read/write
    restent acceptées afin de préserver les accès existants.
    """

    message = (
        "Vous n’avez pas la permission "
        "d’accéder aux demandes de recrutement."
    )

    def has_permission(self, request, view):
        if is_service_request(request):
            return True

        profil = get_hr_profile(request)

        if not profil or not profil.is_active:
            return False

        if profil.is_director:
            return True

        if request.method in SAFE_METHODS:
            return bool(
                profil.has_perm(
                    "recruitment_requests_read"
                )
                or profil.has_perm(
                    "recruitment_read"
                )
            )

        return bool(
            profil.has_perm(
                "recruitment_requests_write"
            )
            or profil.has_perm(
                "recruitment_write"
            )
        )

    def has_object_permission(
        self,
        request,
        view,
        objet,
    ):
        return self.has_permission(
            request,
            view,
        )
    
class PermissionDirecteurRecrutement(
    BasePermission
):
    message = (
        "Seul un directeur autorisé peut "
        "valider ou refuser cette demande."
    )

    def has_permission(self, request, view):
        if is_service_request(request):
            return True

        profil = get_hr_profile(request)

        return bool(
            profil
            and profil.is_active
            and (
                profil.is_director
                or getattr(
                    profil,
                    "perm_recruitment_validate",
                    False,
                )
            )
        )

    def has_object_permission(
        self,
        request,
        view,
        objet,
    ):
        return self.has_permission(
            request,
            view,
        )

class PermissionDRHRecrutement(BasePermission):
    """
    Deuxième décision : approbation ou refus final
    par le Directeur RH.
    """

    message = (
        "Seul le Directeur RH peut approuver "
        "ou refuser définitivement cette demande."
    )

    def has_permission(self, request, view):
        if is_service_request(request):
            return True

        profil = get_hr_profile(request)

        return bool(
            profil
            and profil.is_active
            and profil.is_director
        )

    def has_object_permission(
        self,
        request,
        view,
        objet,
    ):
        return self.has_permission(request, view)


class PermissionProprietaireDemande(
    BasePermission
):
    """
    Le propriétaire peut modifier sa demande.
    Le DRH peut accéder à toutes les demandes.
    """

    message = (
        "Vous ne pouvez pas modifier "
        "la demande d’un autre utilisateur."
    )

    def has_object_permission(
        self,
        request,
        view,
        objet,
    ):
        if is_service_request(request):
            return True

        profil = get_hr_profile(request)

        if not profil or not profil.is_active:
            return False

        if profil.is_director:
            return True

        if request.method in SAFE_METHODS:
            return bool(
                profil.has_perm(
                    "recruitment_requests_read"
                )
                or profil.has_perm(
                    "recruitment_read"
                )
            )

        peut_modifier = bool(
            profil.has_perm(
                "recruitment_requests_write"
            )
            or profil.has_perm(
                "recruitment_write"
            )
        )

        return bool(
            peut_modifier
            and objet.demandeur_id == profil.id
        )


def utilisateurs_voir_tout():
    """
    Identifiants (séparés par des virgules) qui voient tous les
    recrutements, sans notifications ni droit de validation :
    variable RECRUTEMENT_VOIR_TOUT du .env.
    Solution provisoire : à remplacer par une permission dans le
    profil RH lors du déploiement du module Transport.
    """
    import os

    return {
        nom.strip().lower()
        for nom in os.environ.get("RECRUTEMENT_VOIR_TOUT", "").split(",")
        if nom.strip()
    }


def voit_tous_les_recrutements(profil):
    """
    Directeur, responsable du recrutement, valideurs et utilisateurs
    de RECRUTEMENT_VOIR_TOUT : accès à toutes les demandes de
    recrutement.
    """
    return bool(
        profil.is_director
        or profil.is_recruitment_responsible
        or getattr(profil, "perm_recruitment_validate", False)
        or (profil.username or "").strip().lower() in utilisateurs_voir_tout()
    )


def filtrer_perimetre_recrutement(request, queryset, prefixe=""):
    """
    Limite les recrutements au périmètre de l'utilisateur :
    les demandes qu'il a créées et celles de son département.
    Un recrutement confidentiel échappe à ce périmètre : voir
    condition_confidentialite.
    « prefixe » : chemin vers la demande (ex : "demande__").
    """
    from django.db.models import Q

    if is_service_request(request):
        return queryset

    profil = get_hr_profile(request)

    if not profil:
        return queryset.none()

    confidentiel = Q(**{f"{prefixe}confidentiel": True})

    if not voit_recrutements_confidentiels(profil):
        confidentiel &= Q(**{f"{prefixe}demandeur": profil})

    if voit_tous_les_recrutements(profil):
        return queryset.filter(
            Q(**{f"{prefixe}confidentiel": False}) | confidentiel
        )

    condition = Q(**{f"{prefixe}demandeur": profil})

    departement = profil.department

    if departement:
        # Le département de la demande est retrouvé par son nom dans
        # le site : on compare donc le nom et le site.
        condition |= Q(**{f"{prefixe}departement": departement})
        condition |= Q(**{
            f"{prefixe}departement__name__iexact": departement.name,
            f"{prefixe}departement__factory_id": departement.factory_id,
        })

    return queryset.filter(
        Q(**{f"{prefixe}confidentiel": False}) & condition | confidentiel
    ).distinct()


# ---- Recrutements confidentiels ----

# Chemin de chaque objet vers sa demande
CHEMINS_DEMANDE = {
    "demande": "",
    "processus": "demande__",
    "candidat": "processus__demande__",
    "retour_rh": "candidat__processus__demande__",
    "embauche": "candidat__processus__demande__",
}


def voit_recrutements_confidentiels(profil):
    """Directeur RH, ou droit « Recrutements confidentiels »."""
    return bool(profil and profil.has_perm("recruitment_confidential"))


def demandes_masquees(request):
    """Demandes confidentielles que l'utilisateur ne doit pas voir."""
    from .models import DemandeRecrutement

    if is_service_request(request):
        return DemandeRecrutement.objects.none()

    profil = get_hr_profile(request)

    if voit_recrutements_confidentiels(profil):
        return DemandeRecrutement.objects.none()

    demandes = DemandeRecrutement.objects.filter(confidentiel=True)

    return demandes.exclude(demandeur=profil) if profil else demandes


def filtrer_confidentiels(request, queryset, prefixe="", candidat=None):
    """
    Retire ce qui appartient à un recrutement confidentiel non autorisé.
    « candidat » : champ contenant l'identifiant du candidat, quand ses
    rédacteurs de compte rendu gardent l'accès.
    """
    from django.db.models import Q

    chemin = prefixe or "pk__"
    autorise = ~Q(**{f"{chemin}in": demandes_masquees(request)})
    profil = get_hr_profile(request)

    if candidat and profil:
        autorise |= Q(**{
            f"{candidat}__in": profil.candidats_compte_rendu.values("pk")
        })

    return queryset.filter(autorise)


def filtrer_offres_confidentielles(request, queryset):
    """Une offre est masquée dès qu'un recrutement masqué l'utilise."""
    from .models import ProcessusRecrutement

    return queryset.exclude(
        pk__in=ProcessusRecrutement.objects.filter(
            demande__in=demandes_masquees(request),
            offre__isnull=False,
        ).values("offre_id")
    )


def filtrer_journal_confidentiel(request, queryset):
    """
    Journal d'audit : retire les lignes des recrutements masqués, y compris
    celles des candidats supprimés depuis (la ligne de suppression garde la
    référence du recrutement).
    """
    from django.db.models import Q

    from audit_log.models import AuditLog

    from . import models

    if is_service_request(request) or voit_recrutements_confidentiels(
        get_hr_profile(request)
    ):
        return queryset

    masquees = demandes_masquees(request)
    references = list(masquees.values_list("reference", flat=True))
    lignes = Q()
    chemins = {
        models.DemandeRecrutement: "pk",
        models.ProcessusRecrutement: "demande",
        models.PublicationOffre: "processus__demande",
        models.FicheTransparence: "processus__demande",
        models.Candidat: "processus__demande",
        models.CompteRenduEntretienCadre: "candidat__processus__demande",
        models.TachePreparationEmbauche: "candidat__processus__demande",
        models.Embauche: "candidat__processus__demande",
        models.DesistementEmbauche: "embauche__candidat__processus__demande",
        models.OffreRecrutement: "processus_recrutement__demande",
    }

    for modele, chemin in chemins.items():
        identifiants = modele.objects.filter(
            **{f"{chemin}__in": masquees}
        ).values_list("pk", flat=True)
        lignes |= Q(
            model_name=modele._meta.model_name,
            object_id__in=[str(pk) for pk in identifiants],
        )

    supprimes = AuditLog.objects.filter(
        Q(changes__recrutement__old__in=references)
        | Q(changes__confidentiel__old=True),
        app_label="recruitment",
        action__in=["DELETE", "CR_DELETE"],
    )

    for nom, identifiant in supprimes.values_list("model_name", "object_id"):
        lignes |= Q(model_name=nom, object_id=identifiant)

    return queryset.exclude(Q(app_label="recruitment") & lignes)
