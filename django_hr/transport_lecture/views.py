"""
Lecture des chauffeurs et des employés par l'application Transport.

L'application Transport (dépôt et base à part) appelle ces deux adresses
avec l'en-tête X-Service-Key (SERVICE_INTERNAL_KEY) :

    GET /api/transport/chauffeurs/            employés actifs au poste de chauffeur
    GET /api/transport/employes/?search=...   recherche de passagers (transport de nuit)

Lecture seule, réservée à la clé de service : aucun utilisateur RH n'y a
accès, et aucune table n'est ajoutée.
"""
from django.db.models import Q
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.permissions import BasePermission

from accounts.authentication import ServiceAuthentication
from accounts.permissions import is_service_request
from employees.models import Employee

POSTE_CHAUFFEUR = "chauffeur"
RECHERCHE_MIN = 2
RECHERCHE_MAX = 20


class CleDeServiceSeulement(BasePermission):
    message = "Réservé à l'application Transport (clé de service)."

    def has_permission(self, request, view):
        return is_service_request(request)


def nom_employe(employe):
    nom = " ".join(v for v in [employe.last_name, employe.first_name] if v).strip()
    return nom or employe.employee_id


class ChauffeurSerializer(serializers.ModelSerializer):
    nom_complet = serializers.SerializerMethodField()
    poste = serializers.CharField(source="job_title.name", read_only=True, default="")
    site = serializers.CharField(source="factory.name", read_only=True, default="")

    class Meta:
        model = Employee
        fields = ["id", "employee_id", "first_name", "last_name", "nom_complet", "phone", "poste", "site"]

    def get_nom_complet(self, employe):
        return nom_employe(employe)


class EmployeSerializer(serializers.ModelSerializer):
    nom_complet = serializers.SerializerMethodField()
    fonction = serializers.CharField(source="job_title.name", read_only=True, default="")
    section = serializers.CharField(source="section.name", read_only=True, default="")
    site = serializers.CharField(source="factory.name", read_only=True, default="")

    class Meta:
        model = Employee
        fields = [
            "id", "employee_id", "first_name", "last_name", "nom_complet",
            "fonction", "section", "site", "address",
        ]

    def get_nom_complet(self, employe):
        return nom_employe(employe)


class _LectureTransport(ListAPIView):
    authentication_classes = [ServiceAuthentication]
    permission_classes = [CleDeServiceSeulement]
    pagination_class = None
    filter_backends = []


class ChauffeursView(_LectureTransport):
    serializer_class = ChauffeurSerializer

    def get_queryset(self):
        return (
            Employee.objects
            .select_related("job_title", "factory")
            .filter(status=Employee.Status.ACTIVE, job_title__name__icontains=POSTE_CHAUFFEUR)
            .order_by("last_name", "first_name")
        )


class EmployesView(_LectureTransport):
    serializer_class = EmployeSerializer

    def get_queryset(self):
        texte = (self.request.query_params.get("search") or "").strip()
        if len(texte) < RECHERCHE_MIN:
            return Employee.objects.none()
        return (
            Employee.objects
            .select_related("job_title", "section", "factory")
            .filter(status=Employee.Status.ACTIVE)
            .filter(
                Q(employee_id__icontains=texte)
                | Q(first_name__icontains=texte)
                | Q(last_name__icontains=texte)
            )
            .order_by("last_name", "first_name")[:RECHERCHE_MAX]
        )
