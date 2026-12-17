import React, {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  BriefcaseBusiness,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CirclePlay,
  Clock3,
  FileSpreadsheet,
  Loader2,
  MessageSquarePlus,
  PauseCircle,
  Pencil,
  RefreshCw,
  RotateCcw,
  Search,
  X,
} from "lucide-react";

import recrutementApi from "../../../api/recrutementApi";
import { BadgeConfidentiel } from "./Confidentialite";

const NOMBRE_ETAPES = 4;
const TAILLES_PAGE = [20, 50, 100];

const STATUS_CONFIG = {
  PAS_COMMENCE: {
    label: "Pas commencé",
    className: "border-blue-200 bg-blue-50 text-blue-700",
    icon: CirclePlay,
  },
  EN_PAUSE: {
    label: "En pause",
    className: "border-orange-200 bg-orange-50 text-orange-700",
    icon: PauseCircle,
  },
  CLOTURE: {
    label: "Clôturé",
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
    icon: CheckCircle2,
  },
  RELANCE_DESISTEMENT: {
    label: "Relancé suite à un désistement",
    className: "border-violet-200 bg-violet-50 text-violet-700",
    icon: RotateCcw,
  },
  A_DEMARRER: {
    label: "A démarrer",
    className:
      "border-blue-200 bg-blue-50 text-blue-700",
    icon: CirclePlay,
  },

  EN_COURS: {
    label: "En cours",
    className:
      "border-amber-200 bg-amber-50 text-amber-700",
    icon: Clock3,
  },

  TERMINE: {
    label: "Terminé",
    className:
      "border-emerald-200 bg-emerald-50 text-emerald-700",
    icon: CheckCircle2,
  },
};

function formatDate(value) {
  if (!value) return "-";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "-";
  }

  return new Intl.DateTimeFormat("fr-FR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  }).format(date);
}

// Jour local au format AAAA-MM-JJ (comparaison avec les champs date).
function jourLocal(value) {
  if (!value) return "";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "";
  }

  const mois = String(date.getMonth() + 1).padStart(2, "0");
  const jour = String(date.getDate()).padStart(2, "0");

  return `${date.getFullYear()}-${mois}-${jour}`;
}

// ── Export Excel des résultats filtrés ──

const SITE_TOUS = "Tous sites";

// Regroupe par site / département / poste et additionne les effectifs
function regrouperParPoste(liste, champs) {
  const groupes = new Map();

  liste.forEach((item) => {
    const site = item.site || SITE_TOUS;
    const cle = [site, item.departement, item.poste].join("|");
    const groupe =
      groupes.get(cle) ||
      { site, departement: item.departement, poste: item.poste, valeurs: champs.map(() => 0) };

    champs.forEach((champ, index) => {
      groupe.valeurs[index] += Number(item[champ]) || 0;
    });
    groupes.set(cle, groupe);
  });

  // « Tous sites » en dernier, puis ordre alphabétique
  return [...groupes.values()].sort(
    (a, b) =>
      (a.site === SITE_TOUS) - (b.site === SITE_TOUS) ||
      a.site.localeCompare(b.site, "fr") ||
      a.departement.localeCompare(b.departement, "fr") ||
      a.poste.localeCompare(b.poste, "fr")
  );
}

function feuilleParPoste(titre, liste, entetesNombres, champs) {
  const groupes = regrouperParPoste(liste, champs);
  const totaux = champs.map((_, index) =>
    groupes.reduce((somme, groupe) => somme + groupe.valeurs[index], 0)
  );

  return {
    titre,
    entetes: ["Site", "Département", "Poste", ...entetesNombres],
    lignes: groupes.map((groupe) => [
      groupe.site,
      groupe.departement,
      groupe.poste,
      ...groupe.valeurs,
    ]),
    // Total : nombre de postes, puis la somme de chaque effectif
    total: ["Total", "", groupes.length, ...totaux],
    colonnes_nombres: champs.map((_, index) => 3 + index),
  };
}

function feuilleListe(liste) {
  return {
    titre: "Processus de recrutement",
    entetes: [
      "Référence", "Poste", "Département", "Contrat", "Site demandeur",
      "Besoin initial", "Recrutés", "Restant", "Validation", "Date de demande",
      "Clôture initiale", "Reprise", "Clôture après reprise", "Progression",
      "Statut", "Blocage",
    ],
    lignes: liste.map((item) => [
      item.reference,
      item.poste,
      item.departement,
      item.typeContrat,
      item.site || "—",
      item.nombreDemande,
      item.nombreRecrute,
      item.besoinRestant,
      formatDate(item.dateValidation),
      formatDate(item.dateDemande),
      formatDate(item.dateClotureInitiale),
      formatDate(item.dateRepriseRecrutement),
      formatDate(item.dateClotureApresDesistement),
      `${item.etapesTerminees}/${item.nombreEtapes} étapes`,
      STATUS_CONFIG[item.statut]?.label || item.statut,
      item.commentaireBlocage || "",
    ]),
    total: null,
    colonnes_nombres: [5, 6, 7],
  };
}

const EXPORTS = {
  en_cours: {
    libelle: "Recrutements en cours",
    fichier: "recrutements_en_cours",
    feuille: (liste) =>
      feuilleParPoste(
        "Recrutements en cours",
        liste.filter((item) => item.statut !== "CLOTURE"),
        ["Effectif visé", "Reste à recruter"],
        ["nombreDemande", "besoinRestant"]
      ),
  },
  clotures: {
    libelle: "Recrutements clôturés",
    fichier: "recrutements_clotures",
    feuille: (liste) =>
      feuilleParPoste(
        "Recrutements clôturés",
        liste.filter((item) => item.statut === "CLOTURE"),
        ["Effectif clôturé"],
        ["nombreRecrute"]
      ),
  },
  liste: {
    libelle: "Liste des processus",
    fichier: "processus_recrutement",
    feuille: feuilleListe,
  },
};

// Modèle d'export selon le filtre de statut : Clôturé → clôturés,
// Tous les statuts → la liste, autres statuts → recrutements en cours
function typeExport(statut) {
  if (statut === "CLOTURE") return "clotures";
  if (statut === "TOUS") return "liste";
  return "en_cours";
}

function obtenirNombreTotal(demande) {
  if (demande.nombre_total !== undefined) {
    return Number(demande.nombre_total) || 0;
  }

  return (
    Number(demande.nombre_cdi || 0) +
    Number(demande.nombre_cdd || 0) +
    Number(demande.nombre_stage || 0) +
    Number(demande.nombre_interim || 0) +
    Number(demande.nombre_consultant || 0) +
    Number(demande.nombre_autre || 0)
  );
}

function obtenirTypesContrats(demande) {
  const contrats = [
    {
      label: "CDI",
      nombre: Number(demande.nombre_cdi || 0),
    },
    {
      label: "CDD",
      nombre: Number(demande.nombre_cdd || 0),
    },
    {
      label: "Stage",
      nombre: Number(demande.nombre_stage || 0),
    },
    {
      label: "Intérim",
      nombre: Number(demande.nombre_interim || 0),
    },
    {
      label: "Consultant",
      nombre: Number(
        demande.nombre_consultant || 0
      ),
    },
    {
      label: "Autre",
      nombre: Number(demande.nombre_autre || 0),
    },
  ];

  const contratsActifs = contrats
    .filter((contrat) => contrat.nombre > 0)
    .map(
      (contrat) =>
        `${contrat.label} (${contrat.nombre})`
    );

  return contratsActifs.length > 0
    ? contratsActifs.join(", ")
    : "-";
}

function obtenirEtapesTerminees(processus) {
  if (Array.isArray(processus.etapes_terminees)) {
    return processus.etapes_terminees.length;
  }

  if (processus.statut === "PAS_COMMENCE") {
    return 0;
  }

  if (["CLOTURE", "TERMINE"].includes(processus.statut)) {
    return NOMBRE_ETAPES;
  }

  const etapeActuelle = Number(
    processus.etape_actuelle || 1
  );

  return Math.max(
    0,
    Math.min(etapeActuelle - 1, NOMBRE_ETAPES)
  );
}

function normaliserProcessus(processus) {
  const demande =
    processus.demande_detail ||
    processus.demande ||
    {};

  const etapesTerminees =
    obtenirEtapesTerminees(processus);

  const nombreDemande = Number(
    processus.nombre_demande ??
      obtenirNombreTotal(demande)
  ) || 0;

  const nombreRecrute = Number(
    processus.nombre_recrute ?? 0
  ) || 0;

  const besoinRestant = Math.max(
    Number(
      processus.besoin_restant ??
        nombreDemande - nombreRecrute
    ) || 0,
    0
  );


  return {
    id: processus.id,
    confidentiel: demande.confidentiel,

    reference:
      processus.reference ||
      demande.reference ||
      `PROCESSUS-${processus.id}`,

    poste:
      demande.poste_nom ||
      demande.designation_poste ||
      processus.poste_nom ||
      "Poste non renseigné",

    departement:
      demande.departement_nom ||
      processus.departement_nom ||
      "Non renseigné",

    site:
      demande.factory_nom ||
      processus.factory_nom ||
      "",

    nombreARecruter:
      nombreDemande,

    nombreDemande,

    nombreRecrute,

    besoinRestant,

    nombreCdiRecrute: Number(
      processus.nombre_cdi_recrute ?? 0
    ) || 0,

    nombreCddRecrute: Number(
      processus.nombre_cdd_recrute ?? 0
    ) || 0,

    besoinCdiRestant: Number(
      processus.besoin_cdi_restant ??
        demande.nombre_cdi ??
        0
    ) || 0,

    besoinCddRestant: Number(
      processus.besoin_cdd_restant ??
        demande.nombre_cdd ??
        0
    ) || 0,

    typeContrat:
      obtenirTypesContrats(demande),

    dateValidation:
      demande.date_decision ||
      demande.date_validation ||
      processus.date_creation ||
      processus.created_at,

    dateDemande:
      processus.date_demande ||
      demande.date_creation ||
      null,

    dateClotureInitiale:
      processus.date_cloture_initiale ||
      null,

    dateRepriseRecrutement:
      processus.date_reprise_recrutement ||
      null,

    dateClotureApresDesistement:
      processus
        .date_cloture_apres_desistement ||
      null,

    etapesTerminees,

    nombreEtapes: NOMBRE_ETAPES,

    commentaireBlocage:
      processus.commentaire_blocage || "",

    commentaireBlocageDate:
      processus.commentaire_blocage_date ||
      null,

    commentaireBlocageParNom:
      processus.commentaire_blocage_par_nom ||
      "",

    statut:
      processus.statut ||
      (etapesTerminees === 0
        ? "PAS_COMMENCE"
        : etapesTerminees >= NOMBRE_ETAPES
          ? "CLOTURE"
          : "EN_COURS"),
  };
}

function StatusBadge({ statut }) {
  const config =
    STATUS_CONFIG[statut] ||
    STATUS_CONFIG.EN_COURS;

  const Icon = config.icon;

  return (
    <span
      className={`
        inline-flex items-center gap-1.5
        rounded-full border px-2.5 py-1
        text-xs font-semibold
        ${config.className}
      `}
    >
      <Icon size={13} />
      {config.label}
    </span>
  );
}

function Progression({
  terminees,
  total,
}) {
  const nombreTerminees = Math.min(
    Math.max(Number(terminees) || 0, 0),
    total
  );

  const pourcentage =
    total > 0
      ? Math.round(
          (nombreTerminees / total) * 100
        )
      : 0;

  return (
    <div className="min-w-[170px]">
      <div className="mb-1.5 flex justify-between text-xs">
        <span className="font-medium text-slate-600">
          {nombreTerminees}/{total} étapes
        </span>

        <span className="text-slate-400">
          {pourcentage} %
        </span>
      </div>

      <div className="h-2 overflow-hidden rounded-full bg-slate-200">
        <div
          className={`
            h-full rounded-full transition-all
            ${
              nombreTerminees === total
                ? "bg-emerald-500"
                : "bg-blue-600"
            }
          `}
          style={{
            width: `${pourcentage}%`,
          }}
        />
      </div>
    </div>
  );
}

// Dernière colonne : commentaire de blocage. Le clic ne doit pas ouvrir
// le processus (la ligne entière est cliquable).
function CelluleCommentaire({ item, onModifier }) {
  const arreter = (event) => event.stopPropagation();

  return (
    <div
      className="flex min-w-[260px] max-w-[340px] items-start gap-2"
      onClick={arreter}
      onKeyDown={arreter}
    >
      {item.commentaireBlocage ? (
        <div className="flex-1">
          <p
            className="line-clamp-3 whitespace-pre-line text-sm text-slate-800"
            title={item.commentaireBlocage}
          >
            {item.commentaireBlocage}
          </p>

          <p className="mt-1 text-xs text-slate-400">
            {[
              item.commentaireBlocageParNom,
              item.commentaireBlocageDate
                ? `le ${formatDate(item.commentaireBlocageDate)}`
                : "",
            ]
              .filter(Boolean)
              .join(", ")}
          </p>
        </div>
      ) : (
        <span className="flex-1 text-sm text-slate-400">—</span>
      )}

      <button
        type="button"
        onClick={() => onModifier(item)}
        title={
          item.commentaireBlocage
            ? "Modifier le commentaire"
            : "Ajouter un commentaire de blocage"
        }
        className="shrink-0 rounded-md border border-slate-300 bg-white p-1.5 text-slate-600 hover:bg-slate-100"
      >
        {item.commentaireBlocage ? (
          <Pencil size={14} />
        ) : (
          <MessageSquarePlus size={14} />
        )}
      </button>
    </div>
  );
}

function FenetreCommentaire({
  edition,
  onChange,
  onFermer,
  onEnregistrer,
  enregistrement,
  erreur,
}) {
  if (!edition) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
      onClick={onFermer}
    >
      <div
        className="w-full max-w-lg rounded-xl bg-white p-5 shadow-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold text-slate-900">
              Commentaire de blocage
            </h2>
            <p className="text-sm text-slate-500">
              {edition.reference} · {edition.poste}
            </p>
          </div>

          <button
            type="button"
            onClick={onFermer}
            aria-label="Fermer"
            className="rounded-md p-1 text-slate-500 hover:bg-slate-100"
          >
            <X size={18} />
          </button>
        </div>

        <textarea
          value={edition.texte}
          onChange={(event) => onChange(event.target.value)}
          rows={5}
          maxLength={2000}
          autoFocus
          placeholder="Ce qui bloque le recrutement (ex. : pas de candidat retenu, attente de validation du budget...)"
          className="w-full rounded-lg border border-slate-300 p-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
        />

        <p className="mt-1 text-xs text-slate-400">
          Laissez vide et enregistrez pour effacer le commentaire.
        </p>

        {erreur && (
          <p className="mt-2 text-sm text-red-600">{erreur}</p>
        )}

        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onFermer}
            className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100"
          >
            Annuler
          </button>

          <button
            type="button"
            onClick={onEnregistrer}
            disabled={enregistrement}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
          >
            {enregistrement && (
              <Loader2 size={15} className="animate-spin" />
            )}
            Enregistrer
          </button>
        </div>
      </div>
    </div>
  );
}

// Colonnes d'identification figées à gauche sur grand écran, pour
// savoir de quel recrutement il s'agit jusqu'à la colonne « Statut ».
const FIGEE = "lg:sticky lg:z-10";
const COLONNES_FIGEES = {
  reference: `${FIGEE} lg:left-0 lg:w-[150px] lg:min-w-[150px]`,
  poste: `${FIGEE} lg:left-[150px] lg:w-[200px] lg:min-w-[200px]`,
  departement: `${FIGEE} lg:left-[350px] lg:w-[160px] lg:min-w-[160px]`,
  contrat: `${FIGEE} lg:left-[510px] lg:w-[120px] lg:min-w-[120px]`,
  site: `${FIGEE} lg:left-[630px] lg:w-[120px] lg:min-w-[120px] lg:border-r lg:border-slate-200`,
};
const FOND_TETE = "bg-slate-100";
const FOND_LIGNE = "bg-white group-hover:bg-slate-50";

export default function ProcessusRecrutement() {
  const navigate = useNavigate();

  const [processus, setProcessus] = useState([]);
  const [recherche, setRecherche] = useState("");
  const [statut, setStatut] = useState("TOUS");
  const [site, setSite] = useState("TOUS");
  const [dateDebut, setDateDebut] = useState("");
  const [dateFin, setDateFin] = useState("");
  const [page, setPage] = useState(1);
  const [taillePage, setTaillePage] = useState(TAILLES_PAGE[0]);


  const [chargement, setChargement] =
    useState(true);

  const [erreur, setErreur] = useState("");

  // Export Excel des résultats filtrés
  const [exportEnCours, setExportEnCours] = useState(false);

  // Commentaire de blocage en cours de modification
  const [edition, setEdition] = useState(null);
  const [enregistrementCommentaire, setEnregistrementCommentaire] =
    useState(false);
  const [erreurCommentaire, setErreurCommentaire] = useState("");

  const ouvrirCommentaire = (item) => {
    setErreurCommentaire("");
    setEdition({
      id: item.id,
      reference: item.reference,
      poste: item.poste,
      texte: item.commentaireBlocage,
    });
  };

  const enregistrerCommentaire = async () => {
    setEnregistrementCommentaire(true);
    setErreurCommentaire("");

    try {
      const resultat =
        await recrutementApi.enregistrerCommentaireBlocage(
          edition.id,
          edition.texte
        );

      setProcessus((liste) =>
        liste.map((item) =>
          item.id === edition.id
            ? normaliserProcessus(resultat)
            : item
        )
      );
      setEdition(null);
    } catch (error) {
      const data = error.response?.data;
      setErreurCommentaire(
        data?.commentaire_blocage ||
          data?.detail ||
          "Impossible d'enregistrer le commentaire."
      );
    } finally {
      setEnregistrementCommentaire(false);
    }
  };

const chargerProcessus = useCallback(async (
  texteRecherche = ""
) => {
  setChargement(true);
  setErreur("");

  try {
    const rechercheServeur = String(
      texteRecherche
    ).trim();

    const resultat =
      await recrutementApi.obtenirProcessus(
        rechercheServeur
          ? { search: rechercheServeur }
          : {}
      );

    const liste = Array.isArray(resultat)
      ? resultat
      : resultat?.processus || [];

    setProcessus(
      liste.map(normaliserProcessus)
    );
  } catch (error) {
    console.error(
      "Erreur de chargement des processus :",
      error
    );

    setErreur(
      error.response?.data?.detail ||
      error.response?.data?.message ||
      "Impossible de charger les processus de recrutement."
    );

    setProcessus([]);
  } finally {
    setChargement(false);
  }
}, []);

useEffect(() => {
  const temporisateur = window.setTimeout(
    () => {
      chargerProcessus(recherche);
    },
    350
  );

  return () => {
    window.clearTimeout(temporisateur);
  };
}, [chargerProcessus, recherche]);

  const processusFiltres = useMemo(() => {
    return processus.filter((item) => {
      const correspondStatut =
        statut === "TOUS" ||
        item.statut === statut;

      const correspondSite =
        site === "TOUS" ||
        item.site === site;

            // Filtre par date (bornes incluses) : date de clôture pour les
      // processus clôturés, date de demande pour les autres statuts
      const jour = jourLocal(
        statut === "CLOTURE"
          ? item.dateClotureApresDesistement || item.dateClotureInitiale
          : item.dateDemande
      );
      const correspondDate =
        (!dateDebut || (jour && jour >= dateDebut)) &&
        (!dateFin || (jour && jour <= dateFin));

      return correspondStatut && correspondSite && correspondDate;
    });
  }, [processus, statut, site, dateDebut, dateFin]);

  const nombrePages = Math.max(
    Math.ceil(processusFiltres.length / taillePage),
    1
  );
  const pageCourante = Math.min(page, nombrePages);

  const processusPage = useMemo(
    () =>
      processusFiltres.slice(
        (pageCourante - 1) * taillePage,
        pageCourante * taillePage
      ),
    [processusFiltres, pageCourante, taillePage]
  );

  // Retour à la première page quand les filtres changent
  useEffect(() => {
    setPage(1);
  }, [recherche, statut, site, dateDebut, dateFin, taillePage]);


  const sites = useMemo(
    () =>
      [...new Set(processus.map((item) => item.site).filter(Boolean))]
        .sort((a, b) => a.localeCompare(b, "fr")),
    [processus]
  );

  // Exporte les résultats du filtre ; le modèle dépend du statut choisi
  const exporter = async () => {
    const config = EXPORTS[typeExport(statut)];
    const feuille = config.feuille(processusFiltres);

    if (feuille.lignes.length === 0) {
      setErreur(`Aucun résultat à exporter pour « ${config.libelle} » avec ces filtres.`);
      return;
    }

    setExportEnCours(true);
    setErreur("");

    try {
      await recrutementApi.exporterProcessusExcel(
        `${config.fichier}_${jourLocal(new Date())}`,
        [feuille]
      );
    } catch (error) {
      setErreur("Impossible de générer le fichier Excel.");
    } finally {
      setExportEnCours(false);
    }
  };

  const ouvrirProcessus = (id) => {
    navigate(
      `/hr/recrutement/processus/${id}`
    );
  };

  function obtenirEtatBesoin(processus) {
  const nombreDemande = Number(
    processus.nombre_demande ??
    processus.demande_detail?.nombre_total ??
    0
  );

  const nombreRecrute = Number(
    processus.nombre_recrute ?? 0
  );

  const besoinRestant = Math.max(
    Number(
      processus.besoin_restant ??
      nombreDemande - nombreRecrute
    ),
    0
  );

  if (nombreDemande > 0 && besoinRestant === 0) {
    return {
      label: "Besoin satisfait",
      className:
        "border-emerald-200 bg-emerald-50 text-emerald-700",
    };
  }

  if (nombreRecrute > 0) {
    return {
      label: "Partiellement satisfait",
      className:
        "border-amber-200 bg-amber-50 text-amber-700",
    };
  }

  return {
    label: "Non satisfait",
    className:
      "border-red-200 bg-red-50 text-red-700",
  };
}

  return (
    <div className="min-h-screen bg-slate-50 p-4 sm:p-6 lg:p-8">
      <div className="w-full">
        {/* En-tête */}
        <div className="mb-6 flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div className="flex items-center gap-3">
            <div className="rounded-xl bg-blue-100 p-3 text-blue-700">
              <BriefcaseBusiness size={24} />
            </div>

            <div>
              <h1 className="text-2xl font-bold text-slate-900">
                Processus de recrutement
              </h1>

              <p className="text-sm text-slate-500">
                Suivez les différentes étapes des
                recrutements validés
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
          {/* Export Excel des résultats filtrés (modèle selon le statut) */}
          <button
            type="button"
            onClick={exporter}
            disabled={chargement || exportEnCours}
            title={`Exporter : ${EXPORTS[typeExport(statut)].libelle}`}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-emerald-600 bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {exportEnCours ? (
              <Loader2 size={17} className="animate-spin" />
            ) : (
              <FileSpreadsheet size={17} />
            )}
            Exporter Excel
          </button>

          <button
            type="button"
            onClick={() =>
              chargerProcessus(recherche)
            }
            disabled={chargement}
            className="
              inline-flex items-center justify-center
              gap-2 rounded-lg border
              border-slate-300 bg-white px-4
              py-2.5 text-sm font-semibold
              text-slate-700 transition
              hover:bg-slate-100
              disabled:cursor-not-allowed
              disabled:opacity-50
            "
          >
            <RefreshCw
              size={17}
              className={
                chargement
                  ? "animate-spin"
                  : ""
              }
            />

            Actualiser
          </button>
          </div>
        </div>

        {/* Erreur */}
        {erreur && (
          <div className="mb-5 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            <AlertCircle
              size={19}
              className="mt-0.5 shrink-0"
            />

            <div className="flex-1">
              <p>{erreur}</p>

              <button
                type="button"
                onClick={() =>
                  chargerProcessus(recherche)
                }
                className="mt-2 font-semibold underline"
              >
                Réessayer
              </button>
            </div>
          </div>
        )}

        {/* Filtres */}
        <div className="mb-5 grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-2 xl:grid-cols-[1fr_200px_180px_auto]">
          <div className="relative">
            <Search
              size={18}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              value={recherche}
              onChange={(event) =>
                setRecherche(
                  event.target.value
                )
              }
              placeholder="Rechercher par candidat, poste, référence ou département..."
              className="
                w-full rounded-lg border
                border-slate-300 py-2.5
                pl-10 pr-4 text-sm outline-none
                focus:border-blue-500
                focus:ring-2 focus:ring-blue-100
              "
            />
          </div>

          <select
            value={statut}
            onChange={(event) =>
              setStatut(event.target.value)
            }
            className="
              rounded-lg border border-slate-300
              bg-white px-3 py-2.5 text-sm
              outline-none focus:border-blue-500
              focus:ring-2 focus:ring-blue-100
            "
          >
            <option value="TOUS">
              Tous les statuts
            </option>

            <option value="PAS_COMMENCE">Pas commencé</option>

            <option value="PAS_COMMENCE_LEGACY" hidden>
              A démarrer
            </option>

            <option value="EN_COURS">
              En cours
            </option>

            <option value="EN_PAUSE">En pause</option>
            <option value="CLOTURE">Clôturé</option>
            <option value="RELANCE_DESISTEMENT">
              Relancé suite à un désistement
            </option>
          </select>

          <select
            value={site}
            onChange={(event) =>
              setSite(event.target.value)
            }
            className="
              rounded-lg border border-slate-300
              bg-white px-3 py-2.5 text-sm
              outline-none focus:border-blue-500
              focus:ring-2 focus:ring-blue-100
            "
          >
            <option value="TOUS">
              Tous les sites
            </option>

                        {sites.map((nom) => (
              <option key={nom} value={nom}>
                {nom}
              </option>
            ))}
          </select>

          {/* Date de clôture (statut Clôturé) ou de demande : du … au … */}
          <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
            <span className="text-xs font-medium text-slate-500">
              {statut === "CLOTURE" ? "Date de clôture" : "Date de demande"}
            </span>

            <label className="flex items-center gap-2">
              Du
              <input
                type="date"
                value={dateDebut}
                max={dateFin || undefined}
                onChange={(event) =>
                  setDateDebut(event.target.value)
                }
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
              />
            </label>

            <label className="flex items-center gap-2">
              au
              <input
                type="date"
                value={dateFin}
                min={dateDebut || undefined}
                onChange={(event) =>
                  setDateFin(event.target.value)
                }
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
              />
            </label>

            {(dateDebut || dateFin) && (
              <button
                type="button"
                onClick={() => {
                  setDateDebut("");
                  setDateFin("");
                }}
                className="text-xs font-semibold text-blue-700 hover:underline"
              >
                Effacer
              </button>
            )}
          </div>
        </div>


        {/* Tableau */}
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          {chargement ? (
            <div className="flex min-h-72 flex-col items-center justify-center gap-3 text-slate-500">
              <Loader2
                size={30}
                className="animate-spin text-blue-600"
              />

              <p className="text-sm">
                Chargement des processus...
              </p>
            </div>
          ) : (
            <>
              <div className="max-h-[70vh] overflow-auto">
                <table className="w-full min-w-[2300px] [&_th:nth-child(9)]:hidden [&_td:nth-child(9)]:hidden">
                  {/* En-tête figé en haut pendant le défilement vertical. */}
                  <thead className="sticky top-0 z-20 bg-slate-100 shadow-[0_1px_0_0_#e2e8f0]">
                    <tr className="text-left text-xs font-semibold uppercase tracking-wide text-slate-600">
                      <th className={`px-5 py-4 ${FOND_TETE} ${COLONNES_FIGEES.reference}`}>
                        Référence
                      </th>

                      <th className={`px-5 py-4 ${FOND_TETE} ${COLONNES_FIGEES.poste}`}>
                        Poste
                      </th>

                      <th className={`px-5 py-4 ${FOND_TETE} ${COLONNES_FIGEES.departement}`}>
                        Département
                      </th>

                      <th className={`px-5 py-4 ${FOND_TETE} ${COLONNES_FIGEES.contrat}`}>
                        Contrat
                      </th>

                      <th className={`px-5 py-4 ${FOND_TETE} ${COLONNES_FIGEES.site}`}>
                        Site demandeur
                      </th>

                      <th className="px-5 py-4 text-center">
                        Besoin initial
                      </th>

                      <th className="px-5 py-4 text-center">
                        Recrutés
                      </th>

                      <th className="px-5 py-4 text-center">
                        Restant
                      </th>

                      <th className="px-5 py-4">
                        Couverture
                      </th>

                      <th className="px-5 py-4">
                        Validation
                      </th>

                      <th className="px-5 py-4">
                        Date de demande
                      </th>

                      <th className="px-5 py-4">
                        Clôture initiale
                      </th>

                      <th className="px-5 py-4">
                        Reprise
                      </th>

                      <th className="px-5 py-4">
                        Clôture après reprise
                      </th>

                      <th className="px-5 py-4">
                        Progression
                      </th>

                      <th className="px-5 py-4">
                        Statut
                      </th>

                      <th className="px-5 py-4">
                        Blocage
                      </th>

                    </tr>
                  </thead>

                  <tbody className="divide-y divide-slate-200">
                    {processusPage.map(
                      (item) => {
                        const nombreDemande =
                          item.nombreDemande;

                        const nombreRecrute =
                          item.nombreRecrute;

                        const besoinRestant =
                          item.besoinRestant;

                        const etatBesoin =
                          obtenirEtatBesoin({
                            nombre_demande:
                              nombreDemande,
                            nombre_recrute:
                              nombreRecrute,
                            besoin_restant:
                              besoinRestant,
                          });

                        return (
                        <tr
                          key={item.id}
                          onClick={() =>
                            ouvrirProcessus(item.id)
                          }
                          onKeyDown={(event) => {
                            if (
                              event.key === "Enter" ||
                              event.key === " "
                            ) {
                              event.preventDefault();
                              ouvrirProcessus(item.id);
                            }
                          }}
                          tabIndex={0}
                          role="link"
                          title={`Ouvrir le processus ${item.reference}`}
                          className="group cursor-pointer transition hover:bg-slate-50 focus:bg-blue-50/60 focus:outline-none"
                        >
                          <td className={`whitespace-nowrap px-5 py-4 text-sm font-semibold text-blue-700 ${FOND_LIGNE} ${COLONNES_FIGEES.reference}`}>
                            {item.reference}
                            {item.confidentiel && <div className="mt-1"><BadgeConfidentiel demande={item} /></div>}
                          </td>

                          <td className={`px-5 py-4 text-sm font-semibold text-slate-900 ${FOND_LIGNE} ${COLONNES_FIGEES.poste}`}>
                            {item.poste}
                          </td>

                          <td className={`px-5 py-4 text-sm text-slate-700 ${FOND_LIGNE} ${COLONNES_FIGEES.departement}`}>
                            {item.departement}
                          </td>

                          <td className={`px-5 py-4 ${FOND_LIGNE} ${COLONNES_FIGEES.contrat}`}>
                            <span className="inline-flex rounded-md bg-violet-50 px-2.5 py-1 text-xs font-semibold text-violet-700">
                              {item.typeContrat}
                            </span>
                          </td>

                          <td className={`whitespace-nowrap px-5 py-4 text-sm text-slate-700 ${FOND_LIGNE} ${COLONNES_FIGEES.site}`}>
                            {item.site || "—"}
                          </td>

                          <td className="px-4 py-4 text-center">
                            <span className="text-sm font-semibold text-slate-900">
                              {nombreDemande}
                            </span>
                          </td>

                          <td className="px-4 py-4 text-center">
                            <span className="text-sm font-semibold text-blue-700">
                              {nombreRecrute}
                            </span>
                          </td>

                          <td className="px-4 py-4 text-center">
                            <span
                              className={`text-sm font-semibold ${
                                besoinRestant === 0
                                  ? "text-emerald-700"
                                  : "text-amber-700"
                              }`}
                            >
                              {besoinRestant}
                            </span>
                          </td>

                          <td className="px-4 py-4">
                            <span
                              className={`
                                inline-flex rounded-full border
                                px-2.5 py-1 text-xs font-semibold
                                ${etatBesoin.className}
                              `}
                            >
                              {etatBesoin.label}
                            </span>
                          </td>

                          <td className="whitespace-nowrap px-5 py-4 text-sm text-slate-600">
                            {formatDate(
                              item.dateValidation
                            )}
                          </td>

                          <td className="whitespace-nowrap px-5 py-4 text-sm text-slate-600">
                            {formatDate(
                              item.dateDemande
                            )}
                          </td>

                          <td className="whitespace-nowrap px-5 py-4 text-sm text-slate-600">
                            {formatDate(
                              item.dateClotureInitiale
                            )}
                          </td>

                          <td className="whitespace-nowrap px-5 py-4 text-sm text-slate-600">
                            {formatDate(
                              item.dateRepriseRecrutement
                            )}
                          </td>

                          <td className="whitespace-nowrap px-5 py-4 text-sm text-slate-600">
                            {formatDate(
                              item
                                .dateClotureApresDesistement
                            )}
                          </td>

                          <td className="px-5 py-4">
                            <Progression
                              terminees={
                                item.etapesTerminees
                              }
                              total={
                                item.nombreEtapes
                              }
                            />
                          </td>

                          <td className="px-5 py-4">
                            <StatusBadge
                              statut={
                                item.statut
                              }
                            />
                          </td>

                          <td className="px-5 py-4">
                            <CelluleCommentaire
                              item={item}
                              onModifier={ouvrirCommentaire}
                            />
                          </td>
                        </tr>
                        );
                      }
                    )}

                    {processusFiltres.length ===
                      0 && (
                      <tr>
                        <td
                          colSpan={17}
                          className="px-5 py-12 text-center text-sm text-slate-500"
                        >
                          Aucun processus de
                          recrutement trouvé.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-5 py-3 text-sm text-slate-500">
                <span>
                  {processusFiltres.length === 0
                    ? "0 processus"
                    : `${(pageCourante - 1) * taillePage + 1}–${Math.min(pageCourante * taillePage, processusFiltres.length)} sur ${processusFiltres.length} processus`}
                </span>

                <div className="flex items-center gap-3">
                  <label className="flex items-center gap-2">
                    Par page
                    <select
                      value={taillePage}
                      onChange={(event) =>
                        setTaillePage(Number(event.target.value))
                      }
                      className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
                    >
                      {TAILLES_PAGE.map((taille) => (
                        <option key={taille} value={taille}>
                          {taille}
                        </option>
                      ))}
                    </select>
                  </label>

                  <button
                    type="button"
                    onClick={() => setPage(pageCourante - 1)}
                    disabled={pageCourante <= 1}
                    aria-label="Page précédente"
                    className="rounded-md border border-slate-300 bg-white p-1.5 text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronLeft size={16} />
                  </button>

                  <span>
                    Page {pageCourante} / {nombrePages}
                  </span>

                  <button
                    type="button"
                    onClick={() => setPage(pageCourante + 1)}
                    disabled={pageCourante >= nombrePages}
                    aria-label="Page suivante"
                    className="rounded-md border border-slate-300 bg-white p-1.5 text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronRight size={16} />
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>

      <FenetreCommentaire
        edition={edition}
        onChange={(texte) =>
          setEdition((courant) => ({ ...courant, texte }))
        }
        onFermer={() => setEdition(null)}
        onEnregistrer={enregistrerCommentaire}
        enregistrement={enregistrementCommentaire}
        erreur={erreurCommentaire}
      />
    </div>
  );
}
