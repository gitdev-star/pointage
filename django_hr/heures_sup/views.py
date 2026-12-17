import json
import logging

import requests
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import require_perm
from audit_log.models import AuditLog
from audit_log.utils import log_action
from config.fichiers import reponse_fichier
from employees.models import Employee, Factory

from .controle import CLASSE_CADRE
from .export import classeur
from .models import AutorisationHS, LigneAutorisation, PageAutorisation, ReglageHS
from .rapprochement import LIBELLES, par_salarie, rapprocher
from .serializers import AutorisationSerializer, ListeSerializer, ReglageSerializer

logger = logging.getLogger(__name__)

JOURS_MAX_SUIVI = 31
JOURS_MAX_LISTE = 366


class VueHS(APIView):
    """Lecture : droit « Voir ». Toute modification : droit « Saisir »."""

    def get_permissions(self):
        droit = "read" if self.request.method in ("GET", "HEAD", "OPTIONS") else "write"
        return [require_perm(f"heures_sup_{droit}")()]


def lire_periode(params, jours_max):
    """(début, fin) ; par défaut aujourd'hui."""
    dates = []
    for nom in ("date_from", "date_to"):
        try:
            valeur = parse_date(params.get(nom) or timezone.localdate().isoformat())
        except ValueError:
            valeur = None
        if valeur is None:
            raise ValidationError({"detail": "Date invalide."})
        dates.append(valeur)
    debut, fin = dates
    if fin < debut:
        raise ValidationError({"detail": "La date de fin est avant la date de début."})
    if (fin - debut).days >= jours_max:
        raise ValidationError({"detail": f"La période est limitée à {jours_max} jours."})
    return debut, fin


def lire_suivi(debut, fin):
    try:
        return rapprocher(debut, fin)
    except requests.RequestException as exc:
        logger.error("Pointages indisponibles pour le contrôle des HS : %s", exc)
        return None


def indisponible():
    return Response({"detail": "Les pointages sont indisponibles pour le moment."}, status=503)


def details(autorisation):
    return {
        "id": autorisation.pk, "date": autorisation.date,
        "usine": autorisation.factory_id, "usine_nom": autorisation.factory.name,
        "heure_debut": f"{autorisation.heure_debut:%H:%M}", "heure_fin": f"{autorisation.heure_fin:%H:%M}",
        "commentaire": autorisation.commentaire, "saisi_par": autorisation.saisi_par,
        "modifie_le": autorisation.updated_at,
        "pages": [{"id": p.pk, "nom": p.nom} for p in autorisation.pages.all()],
    }


def resume_lignes(lignes):
    """{matricule: "16:30 – 18:30"} : sert à noter ce qui change dans l'historique."""
    return {x.matricule: f"{x.heure_debut:%H:%M} – {x.heure_fin:%H:%M}" for x in lignes}


class ReferentielView(VueHS):
    """Usines, départements et sections, pour les filtres et l'ajout d'une section."""

    def get(self, request):
        usines = Factory.objects.prefetch_related("departments__sections").order_by("name")
        return Response([
            {
                "id": u.pk, "nom": u.name,
                "departements": [
                    {
                        "id": d.pk, "nom": d.name,
                        "sections": [{"id": s.pk, "nom": s.name} for s in d.sections.all() if s.is_active],
                    }
                    for d in u.departments.all() if d.is_active
                ],
            }
            for u in usines
        ])


class SalariesView(VueHS):
    """GET ?departement=1 ou ?section=2 : matricules des salariés actifs, hors cadres."""

    def get(self, request):
        section, departement = request.query_params.get("section"), request.query_params.get("departement")
        if section and section.isdigit():
            filtre = Q(section_id=section)
        elif departement and departement.isdigit():
            filtre = Q(department_id=departement)
        else:
            return Response({"detail": "Choisissez un département ou une section."}, status=400)
        employes = Employee.objects.filter(filtre, status=Employee.Status.ACTIVE).exclude(
            classification__classe=CLASSE_CADRE
        )
        return Response(list(employes.values_list("employee_id", flat=True)))


class VerifierView(VueHS):
    """Retrouve nom et section des matricules saisis, sans rien enregistrer."""

    def post(self, request):
        autorisation = None
        if request.data.get("autorisation"):
            autorisation = get_object_or_404(AutorisationHS, pk=request.data["autorisation"])
        serializer = ListeSerializer(data=request.data, context={"autorisation": autorisation})
        serializer.is_valid(raise_exception=True)
        return Response([
            {
                **{c: x[c] for c in ("matricule", "nom", "departement", "section", "erreur", "avertissement")},
                "heure_debut": f"{x['heure_debut']:%H:%M}", "heure_fin": f"{x['heure_fin']:%H:%M}",
            }
            for x in serializer.validated_data["lignes"]
        ])


def enregistrer(request, autorisation=None):
    """Crée ou remplace une liste. Les lignes arrivent en JSON à côté des fichiers."""
    donnees = {c: request.data.get(c, "") for c in ("date", "usine", "heure_debut", "heure_fin", "commentaire")}
    try:
        donnees["lignes"] = json.loads(request.data.get("lignes") or "[]")
    except (TypeError, ValueError):
        raise ValidationError({"lignes": ["Liste illisible."]})
    donnees["fichiers"] = request.FILES.getlist("fichiers")
    serializer = AutorisationSerializer(data=donnees, context={"autorisation": autorisation})
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    auteur = getattr(request.user, "username", "") or ""

    champs = {
        "date": data["date"], "factory": data["usine"], "heure_debut": data["heure_debut"],
        "heure_fin": data["heure_fin"], "commentaire": data["commentaire"],
    }
    changements, avant = {}, {}
    if autorisation is None:
        action = "CREATE"
        autorisation = AutorisationHS.objects.create(saisi_par=auteur, **champs)
    else:
        action = "UPDATE"
        avant = resume_lignes(autorisation.lignes.all())
        for champ, valeur in champs.items():
            ancien = getattr(autorisation, champ)
            if ancien != valeur:
                changements[champ] = {"old": str(ancien), "new": str(valeur)}
            setattr(autorisation, champ, valeur)
        autorisation.save()
        autorisation.lignes.all().delete()

    lignes = LigneAutorisation.objects.bulk_create([
        LigneAutorisation(
            autorisation=autorisation, employee=x["employe"],
            **{c: x[c] for c in ("matricule", "nom", "departement", "section", "heure_debut", "heure_fin")},
        )
        for x in data["lignes"]
    ])
    for fichier in data["fichiers"]:
        PageAutorisation.objects.create(
            autorisation=autorisation, fichier=fichier, nom=fichier.name[:255], ajoute_par=auteur,
        )

    apres = resume_lignes(lignes)
    if action == "CREATE":
        changements["salaries"] = {"old": None, "new": len(apres)}
    ajoutes, retires = sorted(apres.keys() - avant.keys()), sorted(avant.keys() - apres.keys())
    horaires = {m: f"{avant[m]} → {apres[m]}" for m in avant.keys() & apres.keys() if avant[m] != apres[m]}
    if action == "UPDATE" and ajoutes:
        changements["salaries_ajoutes"] = {"old": None, "new": ", ".join(ajoutes)}
    if retires:
        changements["salaries_retires"] = {"old": ", ".join(retires), "new": None}
    if horaires:
        changements["horaires"] = {"old": None, "new": ", ".join(f"{m} : {h}" for m, h in sorted(horaires.items()))}
    if data["fichiers"]:
        changements["fichiers_ajoutes"] = {"old": None, "new": ", ".join(f.name for f in data["fichiers"])}
    if changements:
        log_action(request, autorisation, action, changements)
    return autorisation


class AutorisationsView(VueHS):
    """GET : archive (période, usine, département, matricule ou nom). POST : nouvelle liste."""

    def get(self, request):
        debut, fin = lire_periode(request.query_params, JOURS_MAX_LISTE)
        listes = AutorisationHS.objects.filter(date__range=(debut, fin))
        usine = request.query_params.get("usine", "")
        if usine.isdigit():
            listes = listes.filter(factory_id=usine)

        lignes = Q()
        departement = request.query_params.get("departement", "").strip()
        recherche = request.query_params.get("recherche", "").strip()
        if departement:
            lignes &= Q(departement=departement)
        for mot in recherche.split():
            lignes &= Q(matricule__icontains=mot) | Q(nom__icontains=mot)
        if lignes:
            trouvees = LigneAutorisation.objects.filter(lignes, autorisation__in=listes)
            listes = listes.filter(pk__in=trouvees.values("autorisation_id"))

        listes = listes.select_related("factory").prefetch_related("pages").annotate(nb=Count("lignes"))
        return Response([{**details(a), "nb_salaries": a.nb} for a in listes])

    @transaction.atomic
    def post(self, request):
        return Response({"id": enregistrer(request).pk}, status=201)


class AutorisationView(VueHS):
    def get(self, request, pk):
        autorisation = get_object_or_404(AutorisationHS.objects.select_related("factory"), pk=pk)
        return Response({
            **details(autorisation),
            "lignes": [
                {
                    "matricule": x.matricule, "nom": x.nom, "departement": x.departement, "section": x.section,
                    "heure_debut": f"{x.heure_debut:%H:%M}", "heure_fin": f"{x.heure_fin:%H:%M}",
                }
                for x in autorisation.lignes.all()
            ],
        })

    @transaction.atomic
    def put(self, request, pk):
        autorisation = get_object_or_404(AutorisationHS.objects.select_for_update(), pk=pk)
        return Response({"id": enregistrer(request, autorisation).pk})

    @transaction.atomic
    def delete(self, request, pk):
        autorisation = get_object_or_404(AutorisationHS, pk=pk)
        fichiers = [p.fichier for p in autorisation.pages.all()]
        matricules = ", ".join(sorted(resume_lignes(autorisation.lignes.all())))
        log_action(request, autorisation, "DELETE", {"salaries": {"old": matricules, "new": None}})
        autorisation.delete()
        transaction.on_commit(lambda: [f.delete(save=False) for f in fichiers])
        return Response(status=204)


class HistoriqueView(VueHS):
    """Qui a créé ou modifié la liste, quand, et ce qui a changé."""

    def get(self, request, pk):
        traces = AuditLog.objects.filter(app_label="heures_sup", model_name="autorisationhs", object_id=str(pk))
        return Response([
            {"id": t.pk, "date": t.timestamp, "auteur": t.username, "action": t.get_action_display(),
             "changements": t.changes}
            for t in traces.order_by("-timestamp")
        ])


class PageView(VueHS):
    """GET : ouvre le scan. DELETE : retire un fichier joint par erreur."""

    def get(self, request, pk):
        page = get_object_or_404(PageAutorisation.objects.select_related("autorisation__factory"), pk=pk)
        liste = page.autorisation
        return reponse_fichier(page.fichier, f"autorisation_hs_{liste.factory.name}_{liste.date}_{page.pk}")

    @transaction.atomic
    def delete(self, request, pk):
        page = get_object_or_404(PageAutorisation.objects.select_related("autorisation__factory"), pk=pk)
        if page.autorisation.pages.count() == 1:
            return Response(
                {"detail": "C'est la seule fiche jointe : ajoutez la bonne fiche avant de retirer celle-ci."},
                status=400,
            )
        log_action(request, page.autorisation, "UPDATE", {"fichier_retire": {"old": page.nom, "new": None}})
        fichier = page.fichier
        page.delete()
        transaction.on_commit(lambda: fichier.delete(save=False))
        return Response(status=204)


class ReglagesView(VueHS):
    """PUT {"marge": 30} : écart, en minutes, à partir duquel il y a une alerte."""

    @transaction.atomic
    def put(self, request):
        reglage = ReglageHS.lire()
        ancienne = reglage.marge
        serializer = ReglageSerializer(reglage, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if reglage.marge != ancienne:
            log_action(request, reglage, "UPDATE", {"marge": {"old": ancienne, "new": reglage.marge}})
        return Response(serializer.data)


class SuiviView(VueHS):
    """GET ?date_from&date_to&vue=jour|mois : HS autorisées, HS pointées et anomalies."""

    def get(self, request):
        debut, fin = lire_periode(request.query_params, JOURS_MAX_SUIVI)
        suivi = lire_suivi(debut, fin)
        if suivi is None:
            return indisponible()
        lignes, inconnus = suivi
        mois = request.query_params.get("vue") == "mois"
        return Response({
            "marge": ReglageHS.lire().marge, "libelles": LIBELLES, "inconnus": inconnus,
            "lignes": par_salarie(lignes) if mois else lignes,
        })


class ExportView(VueHS):
    """Excel du suivi, avec les mêmes filtres que l'écran."""

    def get(self, request):
        params = request.query_params
        debut, fin = lire_periode(params, JOURS_MAX_SUIVI)
        suivi = lire_suivi(debut, fin)
        if suivi is None:
            return indisponible()
        mots = params.get("recherche", "").lower().split()
        lignes = [
            x for x in suivi[0]
            if params.get("usine", "") in ("", x["usine"])
            and params.get("departement", "") in ("", x["departement"])
            and all(m in f"{x['matricule']} {x['nom']}".lower() for m in mots)
        ]
        reponse = HttpResponse(
            classeur(lignes),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        reponse["Content-Disposition"] = f'attachment; filename="suivi_hs_{debut}_{fin}.xlsx"'
        return reponse
