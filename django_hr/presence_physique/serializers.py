from django.utils import timezone
from rest_framework import serializers

from config.fichiers import valider_piece_jointe
from employees.models import Department

from .models import FichePresence

MAX_PAGES = 20


class FicheSerializer(serializers.Serializer):
    """Création ou mise à jour de la fiche d'un département pour un jour."""
    departement = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.filter(controle_presence__isnull=False, is_active=True),
    )
    date        = serializers.DateField()
    nb_presents = serializers.IntegerField(min_value=0, max_value=100000)
    commentaire = serializers.CharField(required=False, allow_blank=True, default="", max_length=1000)
    fichiers    = serializers.ListField(
        child=serializers.FileField(validators=[valider_piece_jointe]),
        required=False, default=list, max_length=MAX_PAGES,
    )

    def validate_date(self, jour):
        if jour > timezone.localdate():
            raise serializers.ValidationError("La date ne peut pas être dans le futur.")
        return jour

    def validate(self, data):
        fiche = FichePresence.objects.filter(department=data["departement"], date=data["date"]).first()
        pages = fiche.pages.count() if fiche else 0
        if not data["fichiers"] and not pages:
            raise serializers.ValidationError({"fichiers": ["Joignez le scan de la fiche."]})
        if pages + len(data["fichiers"]) > MAX_PAGES:
            raise serializers.ValidationError({"fichiers": [f"{MAX_PAGES} fichiers au maximum par fiche."]})
        return data
