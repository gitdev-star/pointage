"""Listes des salariés autorisés à faire des HS, avec la fiche signée en pièce jointe."""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from config.fichiers import nom_prive


def chemin_fiche(instance, nom):
    """prive/autorisations_hs/<date>/<usine>/… : classement par date et par usine."""
    autorisation = instance.autorisation
    return nom_prive(f"autorisations_hs/{autorisation.date}/{autorisation.factory_id}", nom)


class ReglageHS(models.Model):
    """Une seule ligne (pk 1), modifiable dans l'onglet « Suivi »."""
    marge = models.PositiveSmallIntegerField(
        default=30, validators=[MinValueValidator(1), MaxValueValidator(240)],
        help_text="Minutes : à partir de cet écart, il y a une alerte.",
    )

    @classmethod
    def lire(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    def __str__(self):
        return "Réglages des autorisations HS"


class AutorisationHS(models.Model):
    date        = models.DateField(db_index=True)
    factory     = models.ForeignKey("employees.Factory", on_delete=models.PROTECT, related_name="autorisations_hs")
    heure_debut = models.TimeField()
    heure_fin   = models.TimeField()
    commentaire = models.TextField(blank=True, default="")
    saisi_par   = models.CharField(max_length=150, blank=True, default="")
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "factory", "pk"]

    def __str__(self):
        return f"Autorisation HS {self.factory} du {self.date:%d/%m/%Y}"


class LigneAutorisation(models.Model):
    """Un salarié autorisé. Nom, département et section sont copiés à la saisie :
    l'archive reste juste si la personne change de section ou quitte l'entreprise."""
    autorisation = models.ForeignKey(AutorisationHS, on_delete=models.CASCADE, related_name="lignes")
    employee     = models.ForeignKey(
        "employees.Employee", on_delete=models.SET_NULL, null=True, blank=True, related_name="autorisations_hs",
    )
    matricule    = models.CharField(max_length=100)
    nom          = models.CharField(max_length=511, blank=True, default="")
    departement  = models.CharField(max_length=100, blank=True, default="")
    section      = models.CharField(max_length=100, blank=True, default="")
    heure_debut  = models.TimeField()
    heure_fin    = models.TimeField()

    class Meta:
        ordering = ["section", "nom", "pk"]
        unique_together = [("autorisation", "matricule")]

    def __str__(self):
        return f"{self.matricule} {self.nom}"


class PageAutorisation(models.Model):
    """Scan de la fiche signée (une fiche peut tenir sur plusieurs fichiers)."""
    autorisation = models.ForeignKey(AutorisationHS, on_delete=models.CASCADE, related_name="pages")
    fichier      = models.FileField(upload_to=chemin_fiche, max_length=200)
    nom          = models.CharField(max_length=255, help_text="Nom du fichier d'origine")
    ajoute_par   = models.CharField(max_length=150, blank=True, default="")
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.nom
