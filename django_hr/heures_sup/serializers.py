from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from config.fichiers import valider_piece_jointe
from employees.models import Factory

from .controle import controler
from .models import ReglageHS

MAX_PAGES = 20
MAX_LIGNES = 2000
MAX_JOURS_AVANCE = 31


class ReglageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReglageHS
        fields = ["marge"]
        extra_kwargs = {"marge": {"required": True}}


class LigneSerializer(serializers.Serializer):
    matricule   = serializers.CharField(max_length=100)
    heure_debut = serializers.TimeField(required=False, allow_null=True, default=None)
    heure_fin   = serializers.TimeField(required=False, allow_null=True, default=None)


class ListeSerializer(serializers.Serializer):
    """Date, usine, horaire et salariés. Sans horaire propre, une ligne prend celui de la liste."""
    date        = serializers.DateField()
    usine       = serializers.PrimaryKeyRelatedField(queryset=Factory.objects.all())
    heure_debut = serializers.TimeField()
    heure_fin   = serializers.TimeField()
    lignes      = LigneSerializer(many=True, allow_empty=False, max_length=MAX_LIGNES)

    def validate_date(self, jour):
        if jour > timezone.localdate() + timedelta(days=MAX_JOURS_AVANCE):
            raise serializers.ValidationError(f"La date est à plus de {MAX_JOURS_AVANCE} jours.")
        return jour

    def validate(self, data):
        if data["heure_fin"] <= data["heure_debut"]:
            raise serializers.ValidationError({"heure_fin": ["L'heure de fin doit être après l'heure de début."]})
        for ligne in data["lignes"]:
            ligne["heure_debut"] = ligne["heure_debut"] or data["heure_debut"]
            ligne["heure_fin"] = ligne["heure_fin"] or data["heure_fin"]
            if ligne["heure_fin"] <= ligne["heure_debut"]:
                raise serializers.ValidationError(
                    {"lignes": [f"{ligne['matricule']} : l'heure de fin doit être après l'heure de début."]}
                )
        data["lignes"] = controler(data["date"], data["usine"], data["lignes"], self.context.get("autorisation"))
        return data


class AutorisationSerializer(ListeSerializer):
    """Enregistrement : toutes les lignes doivent être valides et la fiche jointe."""
    commentaire = serializers.CharField(required=False, allow_blank=True, default="", max_length=1000)
    fichiers    = serializers.ListField(
        child=serializers.FileField(validators=[valider_piece_jointe]),
        required=False, default=list, max_length=MAX_PAGES,
    )

    def validate(self, data):
        data = super().validate(data)
        erreurs = [f"{ligne['matricule']} : {ligne['erreur']}" for ligne in data["lignes"] if ligne["erreur"]]
        if erreurs:
            raise serializers.ValidationError({"lignes": erreurs[:20]})
        autorisation = self.context.get("autorisation")
        pages = autorisation.pages.count() if autorisation else 0
        if not data["fichiers"] and not pages:
            raise serializers.ValidationError({"fichiers": ["Joignez la fiche d'autorisation signée."]})
        if pages + len(data["fichiers"]) > MAX_PAGES:
            raise serializers.ValidationError({"fichiers": [f"{MAX_PAGES} fichiers au maximum."]})
        return data
