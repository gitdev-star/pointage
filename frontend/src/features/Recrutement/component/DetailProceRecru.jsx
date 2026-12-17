import React, {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useNavigate, useParams } from "react-router-dom";
import recrutementApi from "../../../api/recrutementApi";
import EtapeCreationOffre from "./CreationOffre";
import EtapePublicationOffre from "./PubOffre";
import EtapeSuiviCandidatures from "./SuiviCandidat";
import EtapeFicheTransparence from "./FicheTransparence";
import EtapeEmbauche from "./Embauche";
import EtapePreparationEmbaucheCadre from "./EtapePreparationEmbaucheCadre";
import SuiviCandidatCadre from "./SuiviCandidatureCadre";
import CompteRenduEntretienCadre from "./CompteRendu";
import { useHRAuth } from "../../../contexts/HRAuthContext";
import { BadgeConfidentiel, ModifierConfidentialite } from "./Confidentialite";

import {
  AlertCircle,
  ArrowLeft,
  BriefcaseBusiness,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Circle,
  ClipboardList,
  FileCheck2,
  Loader2,
  Megaphone,
  PauseCircle,
  Play,
  RefreshCw,
  ScanLine,
  UserMinus,
  UserRoundCheck,
  Users,
  X,
} from "lucide-react";

function dateDuJour() {
  return new Date().toISOString().split("T")[0];
}

function nomCandidatDepuisEmbauche(embauche) {
  return (
    embauche.candidat_nom_complet ||
    embauche.candidat_nom ||
    "Candidat"
  );
}

const ETAPES_OUVRIER = [
  {
    id: 1,
    titre: "Création et publication de l'offre",
    description:
      "Créer ou sélectionner l'offre, puis enregistrer sa publication.",
    icon: Megaphone,
  },
  {
    id: 2,
    titre: "Fiche de transparence",
    description:
      "Numériser et déposer la fiche de transparence.",
    icon: ScanLine,
  },
  {
    id: 3,
    titre: "Candidats favorables",
    description:
      "Ajouter les candidats, cocher les fiches de test et, si besoin, générer la liste des dossiers à fournir.",
    icon: Users,
  },
  {
    id: 4,
    titre: "Embauche et clôture",
    description:
      "Confirmer l'embauche et clôturer le recrutement.",
    icon: UserRoundCheck,
  },
];

const ETAPES_CADRE = [
  {
    id: 1,
    titre: "Création et publication de l'offre",
    description:
      "Créer ou sélectionner l'offre, puis enregistrer sa publication.",
    icon: Megaphone,
  },
  {
    id: 2,
    titre: "Candidatures et entretiens",
    description:
      "Ajouter les candidats, réaliser les entretiens et compléter les comptes rendus.",
    icon: Users,
  },
  {
    id: 3,
    titre: "Préparation de l'embauche",
    description:
      "Suivre les préparations IT, Comptabilité et RH.",
    icon: FileCheck2,
  },
  {
    id: 4,
    titre: "Embauche et onboarding",
    description:
      "Confirmer l'embauche et terminer l'intégration.",
    icon: UserRoundCheck,
  },
];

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
    ["CDI", demande.nombre_cdi],
    ["CDD", demande.nombre_cdd],
    ["Stage", demande.nombre_stage],
    ["Intérim", demande.nombre_interim],
    ["Consultant", demande.nombre_consultant],
    ["Autre", demande.nombre_autre],
  ];

  const valeurs = contrats
    .filter(([, nombre]) => Number(nombre || 0) > 0)
    .map(([libelle, nombre]) => `${libelle} (${Number(nombre)})`);

  return valeurs.length ? valeurs.join(", ") : "-";
}

function normaliserCandidat(candidat) {
  return {
    ...candidat,
    dateCandidature:
      candidat.date_candidature || candidat.dateCandidature || "",
    sourceCandidature:
      candidat.source_candidature || candidat.sourceCandidature || "",
    ficheTest: candidat.fiche_test || candidat.ficheTest || null,
    retenu:
      candidat.retenu ??
      Boolean(candidat.fiche_test || candidat.ficheTest),
  };
}

function normaliserProcessus(data) {
  const demande = data.demande_detail || data.demande || {};

  return {
    ...data,
    reference:
      data.reference || demande.reference || `PROCESSUS-${data.id}`,
    poste:
      demande.poste_nom ||
      demande.designation_poste ||
      "Poste non renseigné",
    departement:
      demande.departement_nom || "Département non renseigné",
    nombreARecruter: obtenirNombreTotal(demande),
    typeContrat: obtenirTypesContrats(demande),
    designationTaches: demande.designation_taches || "",
    profilDiplome: demande.profil_diplome || "",
    experiencesProfessionnelles:
      demande.experiences_professionnelles || "",
    competencesTechniques: demande.competences_techniques || "",
    autresCompetences: demande.autres_competences || "",
    savoirFaire: demande.savoir_faire || "",
    savoirEtre: demande.savoir_etre || "",
    datePrevueRecrutement:
      demande.date_prevue_recrutement || "",
    motifRecrutement: demande.motif_recrutement || "",
    motifRemplacement: demande.motif_remplacement || "",
    motifPause: data.motif_pause || "",
    etapeActuelle: Number(data.etape_actuelle || 1),
    etapesTerminees: Array.isArray(data.etapes_terminees)
      ? data.etapes_terminees.map(Number)
      : [],
    offre: data.offre || null,
    publications: Array.isArray(data.publications)
      ? data.publications
      : [],
    ficheTransparence: data.fiche_transparence || null,
    candidats: Array.isArray(data.candidats)
      ? data.candidats.map(normaliserCandidat)
      : [],
    typeRecrutement:
      String(
        data.type_recrutement ||
          demande.type_recrutement ||
          "OUVRIER"
      ).toUpperCase(),
  };
}

function formaterDateDemande(valeur, avecHeure = false) {
  if (!valeur) return "";

  const date = new Date(
    String(valeur).length === 10
      ? `${valeur}T00:00:00`
      : valeur
  );

  if (Number.isNaN(date.getTime())) {
    return String(valeur);
  }

  return new Intl.DateTimeFormat("fr-FR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    ...(avecHeure
      ? { hour: "2-digit", minute: "2-digit" }
      : {}),
  }).format(date);
}

function InfoDemande({ label, valeur, large = false }) {
  return (
    <div className={large ? "sm:col-span-2" : ""}>
      <p className="text-xs font-medium uppercase text-slate-500">
        {label}
      </p>

      <p className="mt-1 whitespace-pre-line text-sm text-slate-800">
        {valeur || valeur === 0 ? valeur : "-"}
      </p>
    </div>
  );
}

function BlocDemande({ titre, children }) {
  return (
    <div className="rounded-lg border border-slate-200 p-4">
      <h3 className="mb-3 text-sm font-semibold text-slate-900">
        {titre}
      </h3>

      <div className="grid gap-4 sm:grid-cols-2">
        {children}
      </div>
    </div>
  );
}

// Toutes les informations saisies dans la demande de
// recrutement, consultables depuis le processus.
function DetailsDemande({ demande }) {
  const [ouvert, setOuvert] = useState(false);

  if (!demande || !demande.id) {
    return null;
  }

  const contrats = [
    Number(demande.nombre_cdi || 0) > 0
      ? `CDI : ${demande.nombre_cdi}`
      : null,
    Number(demande.nombre_cdd || 0) > 0
      ? `CDD : ${demande.nombre_cdd}`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="mb-4 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <button
        type="button"
        onClick={() => setOuvert((valeur) => !valeur)}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-slate-50"
      >
        <span className="flex items-center gap-2 font-semibold text-slate-900">
          <ClipboardList size={18} className="text-blue-600" />
          Détails de la demande {demande.reference}
        </span>

        <ChevronDown
          size={18}
          className={`text-slate-500 transition ${
            ouvert ? "rotate-180" : ""
          }`}
        />
      </button>

      {ouvert && (
        <div className="grid gap-4 border-t border-slate-200 p-4 lg:grid-cols-2">
          <BlocDemande titre="Demandeur">
            <InfoDemande label="Nom et prénom" valeur={demande.nom_demandeur} />
            <InfoDemande label="Matricule" valeur={demande.matricule_demandeur} />
            <InfoDemande label="Poste" valeur={demande.poste_demandeur} />
            <InfoDemande label="Département" valeur={demande.departement_demandeur} />
            <InfoDemande
              label="Date de la demande"
              valeur={formaterDateDemande(demande.date_creation)}
            />
          </BlocDemande>

          <BlocDemande titre="Besoin">
            <InfoDemande
              label="Type de recrutement"
              valeur={
                demande.type_recrutement === "CADRE"
                  ? "Cadre"
                  : "Ouvrier"
              }
            />
            <InfoDemande label="Site" valeur={demande.factory_nom} />
            <InfoDemande label="Département concerné" valeur={demande.departement_nom} />
            <InfoDemande label="Poste à recruter" valeur={demande.poste_nom} />
            <InfoDemande
              label="Nombre à recruter"
              valeur={
                contrats
                  ? `${demande.nombre_total ?? ""} (${contrats})`
                  : demande.nombre_total
              }
            />
            <InfoDemande
              label="Date prévue du recrutement"
              valeur={formaterDateDemande(demande.date_prevue_recrutement)}
            />
            <InfoDemande label="Motif" valeur={demande.motif_libelle} />
            {demande.motif_remplacement && (
              <InfoDemande
                label="Motif du remplacement"
                valeur={demande.motif_remplacement_libelle}
              />
            )}
            <InfoDemande label="Remarque" valeur={demande.remarque} large />
            <InfoDemande
              label="Désignation des tâches"
              valeur={demande.designation_taches}
              large
            />
          </BlocDemande>

          <BlocDemande titre="Profil recherché">
            <InfoDemande label="Profil et diplôme" valeur={demande.profil_diplome} large />
            <InfoDemande
              label="Expérience professionnelle"
              valeur={demande.experience_professionnelle}
              large
            />
            <InfoDemande
              label="Compétences techniques"
              valeur={demande.competences_techniques}
              large
            />
            <InfoDemande label="Savoir-faire" valeur={demande.savoir_faire} large />
            <InfoDemande label="Savoir-être" valeur={demande.savoir_etre} large />
          </BlocDemande>

          <BlocDemande titre="Validations">
            <InfoDemande
              label="Validée par le directeur"
              valeur={demande.validateur_directeur_nom}
            />
            <InfoDemande
              label="Date de validation"
              valeur={formaterDateDemande(demande.date_decision, true)}
            />
            <InfoDemande
              label="Commentaire du directeur"
              valeur={demande.motif_decision}
              large
            />
            <InfoDemande
              label="Approuvée par le DRH"
              valeur={demande.approbateur_drh_nom}
            />
            <InfoDemande
              label="Date d'approbation"
              valeur={formaterDateDemande(demande.date_approbation_drh, true)}
            />
            <InfoDemande
              label="Commentaire du DRH"
              valeur={demande.commentaire_drh}
              large
            />
          </BlocDemande>
        </div>
      )}
    </div>
  );
}

function StepStatus({
  etapeId,
  etapesTerminees,
  etapeActuelle,
}) {
  if (etapesTerminees.includes(etapeId)) {
    return "TERMINEE";
  }

  if (etapeId === etapeActuelle) {
    return "EN_COURS";
  }

  return "A_FAIRE";
}

export default function DetailProcessusRecrutement() {
  const { id } = useParams();
  const { hrProfile } = useHRAuth();
  const navigate = useNavigate();

  const [processus, setProcessus] = useState(null);
  const [selectedStep, setSelectedStep] = useState(1);
  const [etapesTerminees, setEtapesTerminees] = useState([]);
  const [donneesEtapes, setDonneesEtapes] = useState({});
  const [chargement, setChargement] = useState(true);
  const [enregistrement, setEnregistrement] = useState(false);
  const [erreur, setErreur] = useState("");
  const [changementStatut, setChangementStatut] = useState(false);
  const [embauches, setEmbauches] = useState([]);

  const modifierStatutProcessus = async (nouveauStatut) => {
    let motif = "";
    if (nouveauStatut === "EN_PAUSE") {
      motif = window.prompt("Précisez la raison de la mise en pause :")?.trim() || "";
      if (!motif) return;
    }

    setChangementStatut(true);
    setErreur("");
    try {
      const processusActualise = await recrutementApi.changerStatutProcessus(
        processus.id,
        nouveauStatut,
        motif
      );
      setProcessus((precedent) => ({
        ...precedent,
        ...processusActualise,
        statut: processusActualise.statut,
        motifPause: processusActualise.motif_pause || "",
      }));
    } catch (error) {
      setErreur(error.response?.data?.detail || "Impossible de modifier le statut.");
    } finally {
      setChangementStatut(false);
    }
  };
  const [desistements, setDesistements] = useState([]);
  const [embaucheDesistement, setEmbaucheDesistement] =
    useState(null);
  const [envoiDesistement, setEnvoiDesistement] =
    useState(false);
  const [messageDesistement, setMessageDesistement] =
    useState("");

  // Fenêtre affichée quand le processus vient d'être terminé.
  const [dialogueCloture, setDialogueCloture] =
    useState(null);
  const [formulaireDesistement, setFormulaireDesistement] =
    useState({
      dateDesistement: dateDuJour(),
      motif: "",
      commentaire: "",
      relancerRecrutement: true,
      dateRepriseRecrutement: dateDuJour(),
    });
  const estCadre =
    processus?.typeRecrutement === "CADRE";

  const etapesProcessus = estCadre
    ? ETAPES_CADRE
    : ETAPES_OUVRIER;
  const [
    candidatCompteRendu,
    setCandidatCompteRendu,
  ] = useState(null);

  // Recharge seulement les embauches et désistements (section
  // « Suivi après embauche »), sans changer d'étape.
  const rechargerSuiviEmbauches = useCallback(async () => {
    if (!id) return;

    try {
      const [resultatEmbauches, resultatDesistements] =
        await Promise.all([
          recrutementApi.obtenirEmbauches({
            candidat__processus: id,
          }),
          recrutementApi.obtenirDesistements({
            embauche__candidat__processus: id,
          }),
        ]);

      setEmbauches(
        (resultatEmbauches.embauches || []).filter(
          (embauche) =>
            Boolean(
              embauche.confirmee ||
                embauche.date_confirmation
            )
        )
      );
      setDesistements(
        resultatDesistements.desistements || []
      );
    } catch (error) {
      console.error(
        "Erreur de rechargement du suivi après embauche :",
        error
      );
    }
  }, [id]);

  const chargerProcessus = useCallback(async () => {
    if (!id) {
      setErreur("L'identifiant du processus est manquant.");
      setChargement(false);
      return;
    }

    setChargement(true);
    setErreur("");

    try {
      const [
        resultat,
        resultatEmbauches,
        resultatDesistements,
      ] = await Promise.all([
        recrutementApi.obtenirProcessusParId(id),
        recrutementApi.obtenirEmbauches({
          candidat__processus: id,
        }),
        recrutementApi.obtenirDesistements({
          embauche__candidat__processus: id,
        }),
      ]);
      const valeur = normaliserProcessus(resultat);

      setEmbauches(
        (resultatEmbauches.embauches || []).filter(
          (embauche) =>
            Boolean(
              embauche.confirmee ||
                embauche.date_confirmation
            )
        )
      );
      setDesistements(
        resultatDesistements.desistements || []
      );

      setProcessus(valeur);
      setSelectedStep(valeur.etapeActuelle);
      setEtapesTerminees(valeur.etapesTerminees);
      setDonneesEtapes(
        valeur.typeRecrutement === "CADRE"
          ? {
              1: { offre: valeur.offre },
              2: { publications: valeur.publications },
              3: {
                suiviCandidatures: {
                  candidats: valeur.candidats,
                },
              },
            }
          : {
              1: { offre: valeur.offre },
              2: { publications: valeur.publications },
              3: {
                ficheTransparence:
                  valeur.ficheTransparence,
              },
              4: {
                suiviCandidatures: {
                  candidats: valeur.candidats,
                },
              },
            }
      );
    } catch (error) {
      console.error("Erreur de chargement du processus :", error);
      setErreur(
        error.response?.status === 404
          ? "Ce processus de recrutement n'existe pas."
          : error.response?.data?.detail ||
              "Impossible de charger le processus de recrutement."
      );
    } finally {
      setChargement(false);
    }
  }, [id]);

  useEffect(() => {
    chargerProcessus();
  }, [chargerProcessus]);

  const ouvrirDesistement = (embauche) => {
    setErreur("");
    setMessageDesistement("");
    setEmbaucheDesistement(embauche);
    setFormulaireDesistement({
      dateDesistement: dateDuJour(),
      motif: "",
      commentaire: "",
      relancerRecrutement: true,
      dateRepriseRecrutement: dateDuJour(),
    });
  };

  const fermerDesistement = () => {
    if (!envoiDesistement) {
      setEmbaucheDesistement(null);
    }
  };

  const enregistrerDesistement = async (event) => {
    event.preventDefault();
    setErreur("");

    if (
      formulaireDesistement.relancerRecrutement &&
      !formulaireDesistement.dateRepriseRecrutement
    ) {
      setErreur(
        "La date de reprise du recrutement est obligatoire."
      );
      return;
    }

        if (
      formulaireDesistement.relancerRecrutement &&
      formulaireDesistement.dateRepriseRecrutement <
        formulaireDesistement.dateDesistement
    ) {
      setErreur(
        "La date de reprise ne peut pas précéder la date du désistement."
      );
      return;
    }

    if (
      !formulaireDesistement
        .relancerRecrutement &&
      !formulaireDesistement
        .motif
        .trim()
    ) {
      setErreur(
        "Le motif est obligatoire si le recrutement n'est pas repris."
      );

      return;
    }

    setEnvoiDesistement(true);

    try {
      await recrutementApi.signalerDesistement({
        embaucheId: embaucheDesistement.id,
        ...formulaireDesistement,
      });

      setEmbaucheDesistement(null);
      setMessageDesistement(
        "Le désistement a été enregistré et le processus a été actualisé."
      );
      await chargerProcessus();
    } catch (error) {
      console.error(
        "Erreur pendant l'enregistrement du désistement :",
        error
      );
      setErreur(recrutementApi.extraireErreur(error));
    } finally {
      setEnvoiDesistement(false);
    }
  };

  const etapeSelectionnee = useMemo(
    () =>
      etapesProcessus.find(
        (etape) =>
          etape.id === selectedStep
      ) || etapesProcessus[0],
    [selectedStep, etapesProcessus]
  );

  const progression = Math.round(
    (etapesTerminees.length / etapesProcessus.length) * 100
  );

  const terminerEtape = async (numeroEtape, donnees) => {
    if (enregistrement || !processus) return;

    setEnregistrement(true);
    setErreur("");

    try {
      const resultat =
        await recrutementApi.terminerEtapeProcessus(
          processus.id,
          numeroEtape
        );

      const processusReponse =
        resultat?.processus || resultat;

      const processusActualise = normaliserProcessus(
        processusReponse
      );

      setDonneesEtapes((previous) => ({
        ...previous,
        [numeroEtape]: donnees,
      }));

      const nouvellesEtapes =
        processusActualise.etapesTerminees.length > 0
          ? processusActualise.etapesTerminees
          : Array.from(
              new Set([
                ...etapesTerminees,
                numeroEtape,
              ])
            );

      setEtapesTerminees(nouvellesEtapes);
      setProcessus((previous) => ({
        ...previous,
        ...processusActualise,
        etapeActuelle: Number(
          processusActualise.etapeActuelle ||
            Math.min(
              numeroEtape + 1,
              etapesProcessus.length
            )
        ),
        etapesTerminees: nouvellesEtapes,
      }));

      if (numeroEtape < etapesProcessus.length) {
        setSelectedStep(numeroEtape + 1);
      } else {
        await rechargerSuiviEmbauches();

        setDialogueCloture({
          nombreEmbauches:
            donnees?.embauche?.nombreEmbauche ?? null,
        });
      }
    } catch (error) {
      console.error("Erreur de validation de l' étape :", error);
      setErreur(
        error.response?.data?.detail ||
          error.response?.data?.message ||
          "Impossible de terminer cette étape."
      );
    } finally {
      setEnregistrement(false);
    }
  };

  const etapeActuelle =
    processus?.statut === "TERMINE"
      ? etapesProcessus.length
      : Math.min(
          Math.max(
            Number(processus?.etapeActuelle || 1),
            Math.max(0, ...etapesTerminees) + 1
          ),
          etapesProcessus.length
        );

  const allerEtapePrecedente = () => {
    setSelectedStep((previous) => Math.max(previous - 1, 1));
  };

  const allerEtapeSuivante = () => {
    setSelectedStep((previous) =>
      Math.min(previous + 1, etapesProcessus.length)
    );
  };

  if (chargement) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50">
        <div className="text-center">
          <Loader2
            size={34}
            className="mx-auto animate-spin text-blue-600"
          />
          <p className="mt-3 text-sm text-slate-500">
            Chargement du processus...
          </p>
        </div>
      </div>
    );
  }

  if (!processus) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 p-5">
        <div className="w-full max-w-lg rounded-xl border border-red-200 bg-white p-6 text-center shadow-sm">
          <AlertCircle size={35} className="mx-auto text-red-500" />
          <p className="mt-3 text-sm text-red-700">
            {erreur || "Processus introuvable."}
          </p>
          <div className="mt-5 flex justify-center gap-3">
            <button
              type="button"
              onClick={() => navigate("/hr/recrutement/processus")}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700"
            >
              Retour
            </button>
            <button
              type="button"
              onClick={chargerProcessus}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white"
            >
              <RefreshCw size={16} />
              Réessayer
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
        <div className="min-h-screen min-w-0 overflow-x-hidden bg-slate-50 p-4 sm:p-6 lg:p-8">
      <div className="mx-auto w-full min-w-0 max-w-none">
        {erreur && (
          <div className="mb-5 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            <AlertCircle size={18} className="mt-0.5 shrink-0" />
            <span>{erreur}</span>
          </div>
        )}

        {/* Retour */}
        <button
          type="button"
          onClick={() =>
            navigate("/hr/recrutement/processus")
          }
          className="
            mb-5 inline-flex items-center gap-2
            text-sm font-medium text-slate-600
            transition hover:text-blue-600
          "
        >
          <ArrowLeft size={17} />
          Retour aux processus
        </button>

        {/* Informations du recrutement */}
        <div className="mb-4 rounded-xl border border-slate-200 bg-white px-3 py-4 shadow-sm sm:px-4">
          <div className="flex flex-col justify-between gap-5 lg:flex-row lg:items-center">
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-blue-100 p-3 text-blue-700">
                <BriefcaseBusiness size={24} />
              </div>

              <div>
                <div className="flex flex-wrap items-center gap-3">
                  <h1 className="text-2xl font-bold text-slate-900">
                    {processus.poste}
                  </h1>

                  <span className="rounded-md bg-violet-50 px-2.5 py-1 text-xs font-semibold text-violet-700">
                    {processus.typeContrat}
                  </span>
                  <BadgeConfidentiel demande={processus.demande_detail} />
                </div>

                <p className="mt-1 text-sm text-slate-500">
                  {processus.reference}·{" "}
                  {processus.departement}·{" "}
                  {processus.nombreARecruter} personne(s) à recruter
                </p>

                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700">
                    {processus.statut === "PAS_COMMENCE" && "Pas commencé"}
                    {processus.statut === "EN_COURS" && "En cours"}
                    {processus.statut === "EN_PAUSE" && "En pause"}
                    {processus.statut === "CLOTURE" && "Clôturé"}
                    {processus.statut === "RELANCE_DESISTEMENT" && "Relancé suite à un désistement"}
                  </span>

                  {processus.statut === "EN_PAUSE" ? (
                    <button
                      type="button"
                      disabled={changementStatut}
                      onClick={() => modifierStatutProcessus("EN_COURS")}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      <Play size={14} /> Reprendre
                    </button>
                  ) : !["CLOTURE", "TERMINE"].includes(processus.statut) && (
                    <button
                      type="button"
                      disabled={changementStatut}
                      onClick={() => modifierStatutProcessus("EN_PAUSE")}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      <PauseCircle size={14} /> Mettre en pause
                    </button>
                  )}

                  {hrProfile?.is_director && processus.demande_detail && (
                    <ModifierConfidentialite
                      demande={processus.demande_detail}
                      onChange={chargerProcessus}
                    />
                  )}
                </div>

                {processus.statut === "EN_PAUSE" && processus.motifPause && (
                  <p className="mt-2 text-xs text-orange-700">
                    Motif : {processus.motifPause}
                  </p>
                )}
              </div>
            </div>

            <div className="w-full max-w-xs">
              <div className="mb-2 flex justify-between text-xs">
                <span className="font-medium text-slate-600">
                  Progression
                </span>

                <span className="font-semibold text-blue-700">
                  {progression} %
                </span>
              </div>

              <div className="h-2.5 overflow-hidden rounded-full bg-slate-200">
                <div
                  className="h-full rounded-full bg-blue-600"
                  style={{ width: `${progression}%` }}
                />
              </div>
            </div>
          </div>
        </div>

        <DetailsDemande
          demande={processus.demande_detail}
        />

        {messageDesistement && (
          <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-700">
            {messageDesistement}
          </div>
        )}

        {(["CLOTURE", "TERMINE", "RELANCE_DESISTEMENT"].includes(processus.statut) ||
          desistements.length > 0) &&
          embauches.length > 0 && (
            <section className="mb-4 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="border-b border-slate-200 px-4 py-3">
                <h2 className="font-semibold text-slate-900">
                  Suivi après embauche
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  Enregistrez ici un éventuel désistement après la clôture.
                </p>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px]">
                  <thead className="bg-slate-50 text-left text-xs font-semibold uppercase text-slate-600">
                    <tr>
                      <th className="px-4 py-3">Candidat</th>
                      <th className="px-4 py-3">Embauche</th>
                      <th className="px-4 py-3">Désistement</th>
                      <th className="px-4 py-3">Reprise</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {embauches.map((embauche) => {
                      const desistement = desistements.find(
                        (element) =>
                          Number(element.embauche) ===
                          Number(embauche.id)
                      );

                      return (
                        <tr key={embauche.id}>
                          <td className="px-4 py-3 text-sm font-semibold text-slate-800">
                            {nomCandidatDepuisEmbauche(embauche)}
                          </td>
                          <td className="px-4 py-3 text-sm text-emerald-700">
                            Confirmée
                          </td>
                          <td className="px-4 py-3 text-sm text-slate-600">
                            {desistement
                              ? desistement.date_desistement
                              : "-"}
                          </td>
                          <td className="px-4 py-3 text-sm text-slate-600">
                            {desistement?.relancer_recrutement
                              ? desistement.date_reprise_recrutement
                              : desistement
                                ? "Non demandé"
                                : "-"}
                          </td>
                          <td className="px-4 py-3 text-right">
                            {desistement ? (
                              <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-700">
                                Désistement enregistré
                              </span>
                            ) : [
                                "CLOTURE",
                                "TERMINE",
                                "RELANCE_DESISTEMENT",
                              ].includes(processus.statut) ? (
                              <button
                                type="button"
                                onClick={() => ouvrirDesistement(embauche)}
                                className="inline-flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-700 hover:bg-amber-100"
                              >
                                <UserMinus size={15} />
                                Signaler un désistement
                              </button>
                            ) : (
                              <span className="text-xs text-slate-400">-</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}

        <div className="grid min-w-0 items-start gap-4 xl:grid-cols-[280px_minmax(0,1fr)]">
          {/* Liste verticale des étapes */}
          <aside className="min-w-0 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <div className="border-b border-slate-200 px-3 py-3 sm:px-4">
              <h2 className="font-semibold text-slate-900">
                Etapes du processus
              </h2>
            </div>

            <div>
              {etapesProcessus.map((etape) => {
                const status = StepStatus({
                  etapeId: etape.id,
                  etapesTerminees,
                  etapeActuelle,
                });

                const isLocked = status === "A_FAIRE";

                const selected = selectedStep === etape.id;
                const Icon = etape.icon;

                return (
                    <button
                        key={etape.id}
                        type="button"
                        disabled={isLocked}
                        onClick={() => {
                          if (!isLocked) {
                            setSelectedStep(etape.id);
                          }
                        }}
                        className={`
                          flex w-full items-start gap-3 border-b
                          border-slate-100 px-3 py-3 text-left
                          transition last:border-b-0
                          ${
                            selected
                              ? "bg-blue-50"
                              : isLocked
                                ? "cursor-not-allowed bg-slate-50 opacity-60"
                                : "hover:bg-slate-50"
                          }
                        `}
                      >
                    <div
                      className={`
                        mt-0.5 flex h-8 w-8 shrink-0
                        items-center justify-center rounded-full
                        ${
                          status === "TERMINEE"
                            ? "bg-emerald-100 text-emerald-700"
                            : status === "EN_COURS"
                              ? "bg-blue-600 text-white"
                              : "bg-slate-100 text-slate-400"
                        }
                      `}
                    >
                      {status === "TERMINEE" ? (
                        <Check size={16} />
                      ) : status === "EN_COURS" ? (
                        <Icon size={16} />
                      ) : (
                        <Circle size={14} />
                      )}
                    </div>

                    <div className="min-w-0">
                      <p
                        className={`
                          text-sm font-semibold
                          ${
                            selected
                              ? "text-blue-700"
                              : "text-slate-800"
                          }
                        `}
                      >
                        {etape.id}. {etape.titre}
                      </p>

                      <p className="mt-1 text-xs text-slate-500">
                        {status === "TERMINEE" && "Terminée"}
                        {status === "EN_COURS" && "En cours"}
                        {status === "A_FAIRE" && "A faire"}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </aside>

          {/* Contenu de l'étape */}
          <div className="min-w-0 max-w-full">
            <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-slate-200 bg-white px-2 py-4 shadow-sm sm:px-3 lg:px-4">
              <div className="mb-4 px-1">
                <p className="text-sm font-medium text-blue-600">
                  Etape {etapeSelectionnee.id} sur {etapesProcessus.length}
                </p>

                <h2 className="mt-1 text-xl font-bold text-slate-900">
                  {etapeSelectionnee.titre}
                </h2>

                <p className="mt-1 text-sm text-slate-500">
                  {etapeSelectionnee.description}
                </p>
              </div>



{/* Étapes communes */}
{selectedStep === 1 && (
  <div className="space-y-8">
    <EtapeCreationOffre
      recrutement={processus}
      onComplete={({ offre }) =>
        setDonneesEtapes((previous) => ({
          ...previous,
          1: {
            ...previous[1],
            offre,
          },
        }))
      }
    />

    <div className="border-t border-slate-200 pt-6">
      <EtapePublicationOffre
        key={
          (donneesEtapes[1]?.offre ||
            processus.offre)?.id ||
          "sans-offre"
        }
        recrutement={processus}
        offre={
          donneesEtapes[1]?.offre ||
          processus.offre
        }
        onComplete={({ publications }) =>
          terminerEtape(1, {
            offre:
              donneesEtapes[1]?.offre ||
              processus.offre,
            publications,
          })
        }
      />
    </div>
  </div>
)}

{/* Étape 3 du parcours ouvrier */}
{!estCadre &&
  selectedStep === 2 && (
    <EtapeFicheTransparence
      recrutement={processus}
      onComplete={(resultat) =>
        terminerEtape(
          resultat.etape,
          {
            ficheTransparence:
              resultat.ficheTransparence,
          }
        )
      }
    />
  )}

{/* Étape 3 du parcours cadre */}
{estCadre &&
  selectedStep === 2 && (
    <SuiviCandidatCadre
      key={
        processus.candidats
          ?.map(
            (candidat) =>
              `${candidat.id}-${candidat.statut}`
          )
          .join("|")
      }
      recrutement={processus}
      onOuvrirCompteRendu={(
        candidat
      ) =>
        setCandidatCompteRendu(
          candidat
        )
      }
      onComplete={({
        etape,
        suiviCandidatures,
      }) =>
        terminerEtape(etape, {
          suiviCandidatures,
        })
      }
    />
  )}

{!estCadre &&
  selectedStep === 3 && (
    <EtapeSuiviCandidatures
      recrutement={{
        ...processus,
        numeroEtape: 3,
        publications:
          donneesEtapes[1]
            ?.publications || [],
        candidats:
          donneesEtapes[3]
            ?.suiviCandidatures
            ?.candidats ||
          processus.candidats ||
          [],
      }}
      onComplete={({
        etape,
        suiviCandidatures,
      }) =>
        terminerEtape(etape, {
          suiviCandidatures,
        })
      }
    />
  )}

{!estCadre &&
  selectedStep === 4 && (
    <EtapeEmbauche
      recrutement={processus}
      retourRH={null}
      onEmbaucheConfirmee={rechargerSuiviEmbauches}
      onComplete={({
        etape,
        embauche,
      }) =>
        terminerEtape(etape, {
          embauche,
        })
      }
    />
  )}

{/* Étapes 4 et 5 du parcours cadre */}
{estCadre &&
  selectedStep === 3 && (
    <EtapePreparationEmbaucheCadre
      recrutement={processus}
      onComplete={() =>
        chargerProcessus()
      }
    />
  )}

{estCadre &&
  selectedStep === 4 && (
    <EtapeEmbauche
      recrutement={processus}
      retourRH={null}
      onEmbaucheConfirmee={rechargerSuiviEmbauches}
      onComplete={({
        etape,
        embauche,
      }) =>
        terminerEtape(etape, {
          embauche,
        })
      }
    />
  )}

  {candidatCompteRendu && (
  <CompteRenduEntretienCadre
    candidat={
      candidatCompteRendu
    }
    onClose={() =>
      setCandidatCompteRendu(null)
    }
    onSaved={async () => {
      setCandidatCompteRendu(null);
      await chargerProcessus();
    }}
  />
)}

            </div>

            <div className="mt-5 flex justify-between gap-3">
              <button
                type="button"
                onClick={allerEtapePrecedente}
                disabled={selectedStep === 1}
                className="
                  inline-flex items-center gap-2 rounded-lg
                  border border-slate-300 bg-white px-4 py-2.5
                  text-sm font-semibold text-slate-700
                  hover:bg-slate-100 disabled:cursor-not-allowed
                  disabled:opacity-50
                "
              >
                <ChevronLeft size={17} />
                Etape précédente
              </button>

              {/* <button
                type="button"
                onClick={allerEtapeSuivante}
                disabled={selectedStep === etapesProcessus.length}
                className="
                  inline-flex items-center gap-2 rounded-lg
                  bg-blue-600 px-4 py-2.5 text-sm
                  font-semibold text-white hover:bg-blue-700
                  disabled:cursor-not-allowed disabled:opacity-50
                "
              >
                Etape suivante
                <ChevronRight size={17} />
              </button> */}
            </div>
          </div>
        </div>
      </div>

      {embaucheDesistement && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4">
          <form
            onSubmit={enregistrerDesistement}
            className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl bg-white shadow-2xl"
          >
            <div className="flex items-start justify-between border-b border-slate-200 px-5 py-4">
              <div>
                <h2 className="text-lg font-bold text-slate-900">
                  Signaler un désistement
                </h2>
                <p className="mt-1 text-sm text-slate-500">
                  {nomCandidatDepuisEmbauche(
                    embaucheDesistement
                  )}
                </p>
              </div>
              <button
                type="button"
                onClick={fermerDesistement}
                disabled={envoiDesistement}
                className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"
              >
                <X size={20} />
              </button>
            </div>

            <div className="space-y-4 p-5">
              <div>
                <label className="mb-1.5 block text-sm font-medium text-slate-700">
                  Date du désistement <span className="text-red-500">*</span>
                </label>
                <input
                  type="date"
                  required
                  max={dateDuJour()}
                  value={formulaireDesistement.dateDesistement}
                  onChange={(event) =>
                    setFormulaireDesistement((previous) => ({
                      ...previous,
                      dateDesistement: event.target.value,
                    }))
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm outline-none focus:border-blue-500"
                />
              </div>

              <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-blue-200 bg-blue-50 p-4">
                <input
                  type="checkbox"
                  checked={formulaireDesistement.relancerRecrutement}
                  onChange={(event) =>
                    setFormulaireDesistement((previous) => ({
                      ...previous,
                      relancerRecrutement: event.target.checked,
                    }))
                  }
                  className="mt-1 h-4 w-4"
                />
                <div>
                  <p className="text-sm font-semibold text-blue-900">
                    Reprendre ce recrutement
                  </p>
                  <p className="mt-1 text-xs text-blue-700">
                    Le même processus sera rouvert pour remplacer la personne.
                  </p>
                </div>
              </label>

              {formulaireDesistement.relancerRecrutement && (
                <div>
                  <label className="mb-1.5 block text-sm font-medium text-slate-700">
                    Date de reprise du recrutement <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="date"
                    required
                    min={formulaireDesistement.dateDesistement}
                    value={formulaireDesistement.dateRepriseRecrutement}
                    onChange={(event) =>
                      setFormulaireDesistement((previous) => ({
                        ...previous,
                        dateRepriseRecrutement: event.target.value,
                      }))
                    }
                    className="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm outline-none focus:border-blue-500"
                  />
                </div>
              )}

              <div>
                <label className="mb-1.5 block text-sm font-medium text-slate-700">
                  Motif

                  {!formulaireDesistement
                    .relancerRecrutement ? (
                    <span className="ml-1 text-red-500">
                      *
                    </span>
                  ) : (
                    <span className="ml-1 font-normal text-slate-400">
                      (facultatif)
                    </span>
                  )}
                </label>
                <input
                  value={
                    formulaireDesistement.motif
                  }
                  required={
                    !formulaireDesistement
                      .relancerRecrutement
                  }
                  onChange={(event) =>
                    setFormulaireDesistement(
                      (previous) => ({
                        ...previous,
                        motif: event.target.value,
                      })
                    )
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-sm font-medium text-slate-700">
                  Commentaire <span className="font-normal text-slate-400">(facultatif)</span>
                </label>
                <textarea
                  rows={3}
                  value={formulaireDesistement.commentaire}
                  onChange={(event) =>
                    setFormulaireDesistement((previous) => ({
                      ...previous,
                      commentaire: event.target.value,
                    }))
                  }
                  className="w-full resize-none rounded-lg border border-slate-300 px-3 py-2.5 text-sm outline-none focus:border-blue-500"
                />
              </div>
            </div>

            <div className="flex justify-end gap-3 border-t border-slate-200 px-5 py-4">
              <button
                type="button"
                onClick={fermerDesistement}
                disabled={envoiDesistement}
                className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-slate-700"
              >
                Annuler
              </button>
              <button
                type="submit"
                disabled={envoiDesistement}
                className="inline-flex items-center gap-2 rounded-lg bg-amber-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
              >
                {envoiDesistement && (
                  <Loader2 size={16} className="animate-spin" />
                )}
                Enregistrer le désistement
              </button>
            </div>
          </form>
        </div>
      )}

      {dialogueCloture && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="titre-cloture"
        >
          <div className="w-full max-w-md rounded-2xl bg-white p-8 text-center shadow-2xl">
            <div className="mx-auto mb-5 flex h-20 w-20 items-center justify-center rounded-full bg-emerald-100">
              <CheckCircle2 size={48} className="text-emerald-600" />
            </div>

            <h2 id="titre-cloture" className="text-xl font-bold text-slate-900">
              Processus de recrutement terminé
            </h2>

            <p className="mt-3 text-sm text-slate-600">
              {processus?.reference && (
                <span className="font-semibold text-slate-800">
                  {processus.reference}
                </span>
              )}
              {processus?.reference && " — "}
              Le recrutement est clôturé
              {dialogueCloture.nombreEmbauches !== null &&
                ` avec ${dialogueCloture.nombreEmbauches} embauche(s) confirmée(s)`}
              .
            </p>

            <p className="mt-2 text-xs text-slate-500">
              Un éventuel désistement pourra être signalé dans « Suivi après embauche ».
            </p>

            <div className="mt-7 flex flex-col-reverse gap-2 sm:flex-row sm:justify-center">
              <button
                type="button"
                onClick={() => setDialogueCloture(null)}
                className="rounded-lg border border-slate-300 px-5 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              >
                Rester sur ce processus
              </button>

              <button
                type="button"
                autoFocus
                onClick={() => navigate("/hr/recrutement/processus")}
                className="rounded-lg bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700"
              >
                Retour à la liste des processus
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
