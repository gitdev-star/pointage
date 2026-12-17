"""Contrôle des matricules saisis dans une liste d'autorisation."""
from collections import defaultdict

from employees.models import Employee

from .models import LigneAutorisation

CLASSE_CADRE = "HC"
PARTIS = {Employee.Status.TERMINATED, Employee.Status.INACTIVE}


def est_cadre(employe):
    return bool(employe.classification_id and employe.classification.classe == CLASSE_CADRE)


def cle(matricule):
    """« 5297 » et « 005297 » désignent la même personne."""
    texte = str(matricule or "").strip().upper()
    return texte.lstrip("0") or texte if texte.isdigit() else texte


def nom_complet(employe):
    return " ".join(filter(None, [employe.last_name, employe.first_name]))


def employes_par_matricule(matricules):
    cherches = {cle(m) for m in matricules}
    trouves = defaultdict(list)
    for emp in Employee.objects.select_related("factory", "department", "section", "classification"):
        if cle(emp.employee_id) in cherches:
            trouves[cle(emp.employee_id)].append(emp)
    return trouves


def _erreur(emp, candidats, jour):
    if not candidats:
        return "Matricule inconnu"
    if len(candidats) > 1:
        return "Plusieurs salariés correspondent : saisissez le matricule complet"
    if est_cadre(emp):
        return "Cadre : non concerné par les autorisations HS"
    if emp.status in PARTIS and not (emp.termination_date and emp.termination_date >= jour):
        return "N'est plus dans l'effectif"
    return None


def controler(jour, usine, lignes, autorisation=None):
    """lignes : [{matricule, heure_debut, heure_fin}]. Renvoie les mêmes lignes
    complétées (employe, nom, departement, section, erreur, avertissement)."""
    employes = employes_par_matricule(ligne["matricule"] for ligne in lignes)
    deja = defaultdict(list)
    autres = LigneAutorisation.objects.filter(autorisation__date=jour)
    if autorisation:
        autres = autres.exclude(autorisation=autorisation)
    for mat, debut, fin in autres.values_list("matricule", "heure_debut", "heure_fin"):
        deja[cle(mat)].append((debut, fin))

    resultat, vus = [], set()
    for ligne in lignes:
        code = cle(ligne["matricule"])
        exacts = [e for e in employes[code] if e.employee_id == str(ligne["matricule"]).strip()]
        candidats = exacts or employes[code]
        emp = candidats[0] if len(candidats) == 1 else None
        erreur = _erreur(emp, candidats, jour)
        if not erreur and emp.pk in vus:
            erreur = "Matricule en double dans la liste"
        if not erreur and any(ligne["heure_debut"] < f and d < ligne["heure_fin"] for d, f in deja[code]):
            erreur = "Déjà autorisé ce jour-là sur les mêmes heures, dans une autre liste"
        if emp:
            vus.add(emp.pk)
        resultat.append({
            **ligne,
            "matricule": emp.employee_id if emp else str(ligne["matricule"]).strip(),
            "employe": emp,
            "nom": nom_complet(emp) if emp else "",
            "departement": emp.department.name if emp and emp.department_id else "",
            "section": emp.section.name if emp and emp.section_id else "",
            "erreur": erreur,
            "avertissement": (
                f"Usine : {emp.factory.name if emp.factory_id else 'non renseignée'}"
                if emp and not erreur and emp.factory_id != usine.pk else None
            ),
        })
    return resultat
