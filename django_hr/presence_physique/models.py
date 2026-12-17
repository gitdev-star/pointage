"""Fiches de présence papier, signées puis scannées chaque jour par département."""
from django.db import models

from config.fichiers import nom_prive


def chemin_fiche(instance, nom):
    return nom_prive("fiches_presence", nom)


class DepartementControle(models.Model):
    """Département qui doit rendre une fiche chaque jour (les bureaux n'y sont pas)."""
    department = models.OneToOneField(
        "employees.Department", on_delete=models.CASCADE, related_name="controle_presence",
    )

    def __str__(self):
        return str(self.department)


class FichePresence(models.Model):
    department  = models.ForeignKey("employees.Department", on_delete=models.PROTECT, related_name="fiches_presence")
    date        = models.DateField()
    nb_presents = models.PositiveIntegerField(help_text="Nombre de présents relevé sur la fiche signée")
    commentaire = models.TextField(blank=True, default="")
    saisi_par   = models.CharField(max_length=150, blank=True, default="")
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "department"]
        unique_together = [("department", "date")]

    def __str__(self):
        return f"{self.department} — {self.date}"


class PageFiche(models.Model):
    fiche      = models.ForeignKey(FichePresence, on_delete=models.CASCADE, related_name="pages")
    fichier    = models.FileField(upload_to=chemin_fiche)
    nom        = models.CharField(max_length=255, help_text="Nom du fichier d'origine")
    ajoute_par = models.CharField(max_length=150, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return f"{self.fiche} : {self.nom}"
