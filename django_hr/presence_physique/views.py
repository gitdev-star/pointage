from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import require_perm
from audit_log.utils import log_action
from config.fichiers import reponse_fichier
from employees.models import Department

from .models import DepartementControle, FichePresence, PageFiche
from .serializers import FicheSerializer
from .services import effectifs, etat_du_jour


class VuePresencePhysique(APIView):
    """Lecture : droit « Voir ». Toute modification : droit « Joindre »."""

    def get_permissions(self):
        droit = "read" if self.request.method in ("GET", "HEAD", "OPTIONS") else "write"
        return [require_perm(f"presence_physique_{droit}")()]


class JourView(VuePresencePhysique):
    """GET ?date=2026-12-17 : départements à contrôler, fiches et pointages."""

    def get(self, request):
        demande = request.query_params.get("date")
        try:
            jour = parse_date(demande) if demande else timezone.localdate()
        except ValueError:
            jour = None
        if jour is None:
            return Response({"detail": "Date invalide."}, status=400)
        return Response(etat_du_jour(jour))


class FicheView(VuePresencePhysique):
    """POST multipart : departement, date, nb_presents, commentaire, fichiers (0 à n)."""

    @transaction.atomic
    def post(self, request):
        serializer = FicheSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        auteur = getattr(request.user, "username", "") or ""

        ancienne = FichePresence.objects.filter(department=data["departement"], date=data["date"]).first()
        ancien_nombre = ancienne.nb_presents if ancienne else None
        fiche, creee = FichePresence.objects.update_or_create(
            department=data["departement"], date=data["date"],
            defaults={
                "nb_presents": data["nb_presents"], "commentaire": data["commentaire"], "saisi_par": auteur,
            },
        )
        for fichier in data["fichiers"]:
            PageFiche.objects.create(fiche=fiche, fichier=fichier, nom=fichier.name[:255], ajoute_par=auteur)
        log_action(request, fiche, "CREATE" if creee else "UPDATE", {
            "nb_presents": {"old": ancien_nombre, "new": fiche.nb_presents},
            "pages_ajoutees": {"old": None, "new": len(data["fichiers"])},
        })
        return Response({"id": fiche.pk}, status=201 if creee else 200)


class PageView(VuePresencePhysique):
    """GET : ouvre le scan. DELETE : retire une page jointe par erreur."""

    def get(self, request, pk):
        page = get_object_or_404(PageFiche.objects.select_related("fiche__department__factory"), pk=pk)
        dep = page.fiche.department
        return reponse_fichier(page.fichier, f"fiche_{dep.factory.name}_{dep.name}_{page.fiche.date}_{page.pk}")

    def delete(self, request, pk):
        page = get_object_or_404(PageFiche, pk=pk)
        log_action(request, page.fiche, "UPDATE", {"page_retiree": {"old": page.nom, "new": None}})
        fichier = page.fichier
        page.delete()
        transaction.on_commit(lambda: fichier.delete(save=False))
        return Response(status=204)


class DepartementsView(VuePresencePhysique):
    """Départements qui doivent rendre une fiche. PUT {"departements": [ids]}."""

    def get(self, request):
        suivis = set(DepartementControle.objects.values_list("department_id", flat=True))
        ids = effectifs()
        return Response([
            {
                "id": d.pk, "nom": d.name, "usine_nom": d.factory.name,
                "effectif": len(ids.get(d.pk, ())), "suivi": d.pk in suivis,
            }
            for d in Department.objects.filter(is_active=True)
            .select_related("factory").order_by("factory__name", "name")
        ])

    @transaction.atomic
    def put(self, request):
        choisis = request.data.get("departements")
        if not isinstance(choisis, list) or not all(type(i) is int for i in choisis):
            return Response({"detail": "Liste de départements invalide."}, status=400)
        choisis = set(Department.objects.filter(pk__in=choisis).values_list("pk", flat=True))
        DepartementControle.objects.exclude(department_id__in=choisis).delete()
        suivis = set(DepartementControle.objects.values_list("department_id", flat=True))
        DepartementControle.objects.bulk_create(
            [DepartementControle(department_id=i) for i in choisis - suivis]
        )
        return Response({"departements": sorted(choisis)})
