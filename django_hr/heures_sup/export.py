"""Export Excel du suivi des HS : totaux par salarié, puis détail par jour."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill

from .rapprochement import ECART, LIBELLES, NON_AUTORISE, PERMISSION, SANS_POINTAGE, par_salarie

ENTETE = PatternFill(fill_type="solid", fgColor="1565C0")


def _feuille(wb, titre, colonnes, lignes):
    feuille = wb.create_sheet(titre)
    feuille.freeze_panes = "A2"
    entetes = []
    for i, (nom, largeur) in enumerate(colonnes):
        feuille.column_dimensions[chr(ord("A") + i)].width = largeur
        cellule = WriteOnlyCell(feuille, value=nom)
        cellule.font = Font(bold=True, color="FFFFFF")
        cellule.fill = ENTETE
        entetes.append(cellule)
    feuille.append(entetes)
    for ligne in lignes:
        feuille.append(ligne)
    feuille.auto_filter.ref = f"A1:{chr(ord('A') + len(colonnes) - 1)}{len(lignes) + 1}"


def _heures(minutes):
    return None if minutes is None else round(minutes / 60, 2)


def classeur(lignes):
    wb = Workbook(write_only=True)
    personne = [("Usine", 12), ("Département", 20), ("Section", 24), ("Matricule", 12), ("Nom", 36)]
    champs = ("usine", "departement", "section", "matricule", "nom")
    _feuille(
        wb, "Par salarié",
        personne + [("Jours autorisés", 16), ("HS autorisées", 15), ("HS pointées", 14),
                    ("Sans pointage", 15), ("Écarts", 10), ("HS sans autorisation", 22),
                    ("Permissions à vérifier", 22)],
        [[*(t[c] for c in champs), t["jours_autorises"], _heures(t["autorise"]), _heures(t["pointe"]),
          t[SANS_POINTAGE], t[ECART], t[NON_AUTORISE], t[PERMISSION]] for t in par_salarie(lignes)],
    )
    _feuille(
        wb, "Détail par jour",
        [("Date", 12)] + personne + [("Horaire autorisé", 20), ("Arrivée", 10), ("Sortie", 10),
                                     ("HS autorisées", 15), ("HS pointées", 14), ("Écart", 10), ("Permission", 18),
                                     ("Situation", 26)],
        [[x["date"].strftime("%d/%m/%Y"), *(x[c] for c in champs), x["horaire"], x["arrivee"], x["sortie"],
          _heures(x["autorise"]), _heures(x["pointe"]), _heures(x["ecart"]), x["permission"], LIBELLES[x["statut"]]] for x in lignes],
    )
    tampon = BytesIO()
    wb.save(tampon)
    return tampon.getvalue()
