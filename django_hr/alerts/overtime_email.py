# =====================================================
# PATH: pointage/django_hr/alerts/overtime_email.py
# =====================================================
"""
Email de synthèse des heures supplémentaires (HS) par site.
Message court, détail par employé et par jour (arrivée, sortie, heures effectuées)
dans le fichier Excel joint, avec une alerte pour les semaines au-delà de
OVERTIME_WEEKLY_LIMIT_HOURS (20h par défaut) : liste dans le mail et en rouge dans l'Excel.
"""
import io
from datetime import date, timedelta

from django.conf import settings
from django.utils.html import escape
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from alerts.email_utils import _base_html, _send, format_heures

JOURS_FR = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Styles du fichier Excel joint
_ENTETE_FOND = PatternFill("solid", fgColor="1F2A44")
_ENTETE_POLICE = Font(bold=True, color="FFFFFF")
_ROUGE_FOND = PatternFill("solid", fgColor="FFC7CE")
_ROUGE_POLICE = Font(bold=True, color="9C0006")
_BORDURE = Border(*(Side(style="thin", color="D0D5DD"),) * 4)


def seuil_hebdo() -> float:
    """Seuil d'alerte des heures supplémentaires par semaine (20h par défaut)."""
    return float(getattr(settings, "OVERTIME_WEEKLY_LIMIT_HOURS", 20))


def semaines_de_periode(debut: date, fin: date) -> list:
    """Semaines du lundi au dimanche couvrant la période, coupées aux bornes
    (pour un mois, la somme des semaines = total du mois)."""
    semaines = []
    jour = debut
    while jour <= fin:
        fin_semaine = min(jour + timedelta(days=6 - jour.weekday()), fin)
        semaines.append((jour, fin_semaine))
        jour = fin_semaine + timedelta(days=1)
    return semaines


def libelle_semaine(semaine) -> str:
    debut, fin = semaine
    return f"{debut:%d/%m}" if debut == fin else f"{debut:%d/%m} au {fin:%d/%m}"


def hs_par_semaine(days: list, semaines: list) -> list:
    """Total des HS de chaque semaine, à partir du détail par jour."""
    totaux = [0.0] * len(semaines)
    for d in days or []:
        if not d.get("date"):
            continue
        jour = date.fromisoformat(d["date"])
        for i, (debut, fin) in enumerate(semaines):
            if debut <= jour <= fin:
                totaux[i] += float(d.get("overtime_hours") or 0)
                break
    return [round(t, 2) for t in totaux]


def depassements(rows: list, semaines: list, seuil: float) -> list:
    """Une ligne par employé et par semaine au-delà du seuil."""
    lignes = []
    for r in rows:
        for semaine, heures in zip(semaines, r["weeks"]):
            if heures > seuil:
                lignes.append({**r, "semaine": semaine, "heures_semaine": heures})
    return sorted(lignes, key=lambda x: (x["semaine"][0], -x["heures_semaine"], x["full_name"]))


def _texte(valeur) -> str:
    """Jamais de formule Excel (valeur commençant par =, +, - ou @)."""
    t = "" if valeur is None else str(valeur)
    return " " + t if t[:1] in ("=", "+", "-", "@") else t


def _feuille(feuille, titre: str, sous_titre: str, entetes: list) -> None:
    feuille.cell(row=1, column=1, value=titre).font = Font(bold=True, size=13)
    feuille.cell(row=2, column=1, value=sous_titre)
    for col, entete in enumerate(entetes, start=1):
        c = feuille.cell(row=4, column=col, value=entete)
        c.fill, c.font, c.border = _ENTETE_FOND, _ENTETE_POLICE, _BORDURE
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    feuille.freeze_panes = "A5"


def _ajuster_colonnes(feuille, nb_colonnes: int) -> None:
    for col in range(1, nb_colonnes + 1):
        lettre = get_column_letter(col)
        largeur = max((len(str(c.value)) for c in feuille[lettre][3:] if c.value is not None), default=8)
        feuille.column_dimensions[lettre].width = min(max(largeur + 2, 10), 40)


def _rouge(cellule) -> None:
    cellule.fill, cellule.font = _ROUGE_FOND, _ROUGE_POLICE


def construire_excel(titre: str, rows: list, semaines: list, seuil: float, alertes: list) -> bytes:
    """Feuille « Alerte +20h » (liste des dépassements) puis « Détail HS »."""
    classeur = Workbook()

    # ── Feuille 1 : dépassements du seuil hebdomadaire ────────────────
    f1 = classeur.active
    f1.title = f"Alerte +{seuil:g}h"
    entetes1 = ["Matricule", "Nom", "Emploi", "Département", "Semaine",
                "HS de la semaine", f"Au-delà de {seuil:g}h"]
    _feuille(f1, f"Heures supplémentaires au-delà de {seuil:g}h par semaine — {titre}",
             f"{len({a['employee_id'] for a in alertes})} employé(s) concerné(s)"
             if alertes else f"Aucun employé au-delà de {seuil:g}h par semaine.",
             entetes1)
    for i, a in enumerate(alertes, start=5):
        valeurs = [_texte(a["employee_id"]), _texte(a["full_name"]), _texte(a.get("job_title") or "—"),
                   _texte(a.get("department") or "—"), libelle_semaine(a["semaine"]),
                   format_heures(a["heures_semaine"]), format_heures(a["heures_semaine"] - seuil)]
        for col, v in enumerate(valeurs, start=1):
            c = f1.cell(row=i, column=col, value=v)
            c.border = _BORDURE
        _rouge(f1.cell(row=i, column=6))
    _ajuster_colonnes(f1, len(entetes1))

    # ── Feuille 2 : détail par employé et par jour ────────────────────
    f2 = classeur.create_sheet("Détail HS")
    cols_semaines = ([f"HS semaine\n{libelle_semaine(s)}" for s in semaines]
                     if len(semaines) > 1 else ["HS de la semaine"])
    col_alerte = f"Semaines > {seuil:g}h" if len(semaines) > 1 else f"Dépassement {seuil:g}h"
    entetes2 = (["Nom", "Matricule", "Département", "Poste"] + cols_semaines + [col_alerte] +
                ["Nombre de jours avec HS", "Total HS (h)", "Total HS",
                 "Date", "Jour", "Heure arrivée", "Heure sortie", "Heures effectuées", "HS du jour"])
    total = round(sum(r["overtime_hours"] for r in rows), 2)
    _feuille(f2, f"Heures supplémentaires (hors HC) — {titre}",
             f"Total HS : {format_heures(total)} — Nombre d'employés : {len(rows)}", entetes2)
    premiere_semaine = 5
    col_nb = premiere_semaine + len(semaines)

    def nb_depassements(r):
        return sum(1 for h in r["weeks"] if h > seuil)

    # Les employés au-delà du seuil d'abord, puis les autres (par nom)
    tries = sorted(rows, key=lambda r: (nb_depassements(r) == 0, r["full_name"]))
    ligne = 5
    for r in tries:
        nb = nb_depassements(r)
        employe = ([_texte(r["full_name"]), _texte(r["employee_id"]),
                    _texte(r.get("department") or "—"), _texte(r.get("job_title") or "—")] +
                   [format_heures(h) for h in r["weeks"]] +
                   [(nb if len(semaines) > 1 else "OUI") if nb else (0 if len(semaines) > 1 else "NON"),
                    r["overtime_days"], round(float(r["overtime_hours"]), 2),
                    format_heures(r["overtime_hours"])])
        for j, d in enumerate(r.get("days") or [{}]):
            jour = date.fromisoformat(d["date"]) if d.get("date") else None
            valeurs = (employe if j == 0 else [None] * len(employe)) + [
                jour.strftime("%d/%m/%Y") if jour else "",
                JOURS_FR[jour.weekday()] if jour else "",
                d.get("arrival") or "—",
                d.get("departure") or "—",
                format_heures(d.get("hours_done")) or "—",
                format_heures(d.get("overtime_hours")),
            ]
            for col, v in enumerate(valeurs, start=1):
                f2.cell(row=ligne, column=col, value=v).border = _BORDURE
            if j == 0:
                for k, h in enumerate(r["weeks"]):
                    if h > seuil:
                        _rouge(f2.cell(row=ligne, column=premiere_semaine + k))
                if nb:
                    _rouge(f2.cell(row=ligne, column=col_nb))
            ligne += 1
    _ajuster_colonnes(f2, len(entetes2))
    for k in range(len(semaines)):
        f2.column_dimensions[get_column_letter(premiere_semaine + k)].width = 14
    f2.row_dimensions[4].height = 32

    buf = io.BytesIO()
    classeur.save(buf)
    return buf.getvalue()


def _bloc_alerte_html(alertes: list, seuil: float, plusieurs_semaines: bool) -> str:
    if not alertes:
        return ""
    nb = len({a["employee_id"] for a in alertes})
    max_lignes = 50
    lignes = "".join(
        "<tr>"
        f"<td style='padding:4px 8px;border:1px solid #ddd;'>{escape(a['employee_id'])}</td>"
        f"<td style='padding:4px 8px;border:1px solid #ddd;'>{escape(a['full_name'])}</td>"
        f"<td style='padding:4px 8px;border:1px solid #ddd;'>{escape(a.get('job_title') or '—')}</td>"
        f"<td style='padding:4px 8px;border:1px solid #ddd;'>{escape(a.get('department') or '—')}</td>"
        + (f"<td style='padding:4px 8px;border:1px solid #ddd;'>{libelle_semaine(a['semaine'])}</td>"
           if plusieurs_semaines else "")
        + "<td style='padding:4px 8px;border:1px solid #ddd;color:#9C0006;font-weight:bold;'>"
        f"{format_heures(a['heures_semaine'])}</td>"
        "</tr>"
        for a in alertes[:max_lignes]
    )
    suite = (f"<p>… et {len(alertes) - max_lignes} autre(s) ligne(s) dans le fichier joint.</p>"
             if len(alertes) > max_lignes else "")
    th = "style='padding:4px 8px;border:1px solid #ddd;background:#f3f4f6;text-align:left;'"
    entete_semaine = f"<th {th}>Semaine</th>" if plusieurs_semaines else ""
    quand = " au moins une semaine" if plusieurs_semaines else " cette semaine"
    return (
        "<div style='border-left:4px solid #C0392B;background:#FDEDEC;padding:10px 14px;margin:12px 0;'>"
        f"<p style='margin:0 0 8px 0;color:#9C0006;'><strong>⚠ Alerte : {nb} employé(s) ont dépassé "
        f"{seuil:g}h d'heures supplémentaires{quand}.</strong></p>"
        "<table style='border-collapse:collapse;font-size:13px;'>"
        f"<tr><th {th}>Matricule</th><th {th}>Nom</th><th {th}>Emploi</th><th {th}>Département</th>"
        f"{entete_semaine}<th {th}>HS de la semaine</th></tr>"
        f"{lignes}</table>{suite}</div>"
    )


def notify_overtime_report(factory, periode_label: str, slug: str, rows: list,
                           recipients: list, cc: list = None, semaines: list = None) -> bool:
    """rows : liste de dicts {full_name, employee_id, department, job_title,
    overtime_hours, overtime_days, days, weeks} — employés non HC du site ayant fait des HS.
    days : [{date, arrival, departure, hours_done, overtime_hours}] (jours avec HS).
    weeks : HS de chaque semaine de `semaines` (liste de (début, fin))."""
    semaines = semaines or []
    seuil = seuil_hebdo()
    plusieurs = len(semaines) > 1
    total = round(sum(r["overtime_hours"] for r in rows), 2)
    count = len(rows)
    alertes = depassements(rows, semaines, seuil)
    nb_alertes = len({a["employee_id"] for a in alertes})
    pour = "pour la" if periode_label.startswith("semaine") else "pour le"

    subject = f"[RH] Heures supplémentaires — {periode_label} — {factory.name} ({format_heures(total)})"
    if nb_alertes:
        subject += f" — ⚠ {nb_alertes} au-delà de {seuil:g}h/semaine"

    contenu = construire_excel(f"{factory.name} — {periode_label}", rows, semaines, seuil, alertes)

    body_html = (
        f"<p>Bonjour,</p>"
        f"<p>Veuillez trouver ci-joint la synthèse des heures supplémentaires des employés "
        f"non HC de <strong>{escape(factory.name)}</strong> {pour} <strong>{periode_label}</strong>.</p>"
        f"<p>Nombre d'employés concernés : <strong>{count}</strong>.<br>"
        f"Total des heures supplémentaires : <strong>{format_heures(total)}</strong>.</p>"
        + _bloc_alerte_html(alertes, seuil, plusieurs) +
        f"<p>Le détail par employé est disponible dans le fichier Excel joint "
        f"(les semaines au-delà de {seuil:g}h y sont en rouge).</p>"
        f"<p>Cordialement,<br>Systeme RH</p>"
    )
    alerte_txt = ""
    if alertes:
        alerte_txt = (f"ALERTE : {nb_alertes} employe(s) ont depasse {seuil:g}h d'heures "
                      f"supplementaires sur une semaine :\n" +
                      "".join(f"  - {a['employee_id']} {a['full_name']} ({a.get('job_title') or '-'}, "
                              f"{a.get('department') or '-'}) : {format_heures(a['heures_semaine'])}"
                              + (f" (semaine du {libelle_semaine(a['semaine'])})" if plusieurs else "")
                              + "\n" for a in alertes) + "\n")
    text = (
        f"Bonjour,\n\n"
        f"Veuillez trouver ci-joint la synthese des heures supplementaires des employes "
        f"non HC de {factory.name} {pour} {periode_label}.\n\n"
        f"Nombre d'employes concernes : {count}.\n"
        f"Total des heures supplementaires : {format_heures(total)}.\n\n"
        f"{alerte_txt}"
        f"Le detail par employe est disponible dans le fichier Excel joint.\n\n"
        f"Cordialement,\nSysteme RH"
    )

    html = _base_html(f"Heures supplémentaires — {factory.name} — {periode_label}", body_html)
    filename = f"heures_sup_{factory.name.replace(' ', '_')}_{slug}.xlsx"
    return _send(subject, html, text, recipients, cc=cc,
                 attachments=[(filename, contenu, XLSX_MIME)])


def notify_overtime_limit_exceeded(periode_label: str, normal: float, limit: float,
                                   rows: list, recipients: list, scope: str = "") -> bool:
    """Un mail avec un CSV joint : Nom, Prénom, Matricule, heures au-delà du plafond.
    La règle affichée vient des settings (40h normales + 20h tolérées)."""
    import csv
    import io
    import logging
    import re
    from django.conf import settings
    from django.core.mail import EmailMultiAlternatives

    normal_h = float(settings.OVERTIME_NORMAL_HOURS)
    limit_h = float(settings.OVERTIME_LIMIT_HOURS)
    tolerated_h = limit_h - normal_h
    count = len(rows)
    sfx = f" — {scope}" if scope else ""
    subject = f"[RH] Plafond d'heures supplémentaires dépassé — {periode_label}{sfx} ({count})"

    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Nom", "Prénom", "Matricule", "Usine", "Section", "HS cumulées",
                f"Heures au-delà de {float(limit):g}h"])
    for r in sorted(rows, key=lambda r: -r["overtime_hours"]):
        h = float(r["overtime_hours"])
        w.writerow([r.get("last_name") or r["full_name"], r.get("first_name") or "",
                    r["employee_id"], r.get("factory") or "",
                    r.get("section") or "",
                    format_heures(h),
                    format_heures(max(h - float(limit), 0.0))])

    slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{periode_label}_{scope}").strip("_")
    filename = f"heures_sup_{slug}.csv"

    body_html = (
        "<p>Bonjour,</p>"
        f"<p><strong>{count}</strong> employé(s) ont dépassé le plafond d'heures "
        f"supplémentaires pour <strong>{periode_label}</strong>{sfx}.</p>"
        f"<p>Règle : <strong>{normal_h:g}h normales</strong> + "
        f"<strong>{tolerated_h:g}h tolérées</strong> (plafond {limit_h:g}h d'heures "
        "supplémentaires cumulées sur le mois).</p>"
        "<p>La liste (nom, prénom, matricule, heures au-delà du plafond) est dans le "
        "fichier CSV joint, ouvrable dans Excel.</p>"
        "<p style='margin-top:12px;'>Cordialement,<br>Systeme RH</p>"
    )
    text = (f"{count} employé(s) ont dépassé le plafond d'heures supplémentaires "
            f"({normal_h:g}h normales + {tolerated_h:g}h tolérées = {limit_h:g}h) "
            f"pour {periode_label}{sfx}. Liste en pièce jointe (CSV).")
    html = _base_html(f"Plafond heures supplémentaires — {periode_label}", body_html)

    try:
        msg = EmailMultiAlternatives(subject, text, None, list(recipients))
        msg.attach_alternative(html, "text/html")
        msg.attach(filename, buf.getvalue().encode("utf-8-sig"), "text/csv")
        msg.send(fail_silently=False)
        return True
    except Exception:
        logging.getLogger(__name__).exception("Echec envoi alerte plafond HS")
        return False
