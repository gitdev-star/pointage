import React, {
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  BriefcaseBusiness,
  Building2,
  CalendarDays,
  FileSpreadsheet,
  TrendingUp,
  Users,
} from "lucide-react";

import recrutementApi from "../../../api/recrutementApi";
import ExplicationEcart from "./ExplicationEcart";


const TRIMESTRES = [
  {
    value: "1",
    label: "1er trimestre",
  },
  {
    value: "2",
    label: "2e trimestre",
  },
  {
    value: "3",
    label: "3e trimestre",
  },
  {
    value: "4",
    label: "4e trimestre",
  },
];


const NOMS_MOIS = [
  "janvier", "février", "mars", "avril", "mai", "juin",
  "juillet", "août", "septembre", "octobre", "novembre", "décembre",
];

// Badges de statut, mêmes couleurs que la liste des processus
const BADGES_STATUT = {
  "Pas commencé": "bg-slate-100 text-slate-700 ring-slate-200",
  "En cours": "bg-blue-50 text-blue-700 ring-blue-200",
  "En pause": "bg-amber-50 text-amber-700 ring-amber-200",
  "Clôturé": "bg-emerald-50 text-emerald-700 ring-emerald-200",
};

const INDICATEURS_SITE = [
  { champ: "ouvertures", libelle: "Ouvertures", couleur: "text-blue-700" },
  { champ: "effectif_en_cours", libelle: "Effectif visé en cours", couleur: "text-slate-900" },
  { champ: "reste_a_recruter", libelle: "Reste à recruter", couleur: "text-orange-600" },
  { champ: "volume_cloture", libelle: "Volume clôturé", couleur: "text-emerald-600" },
];

function CarteSite({ titre, valeurs, total = false }) {
  const enCours = Number(valeurs.effectif_en_cours) || 0;
  const reste = Number(valeurs.reste_a_recruter) || 0;
  // Avancement des recrutements en cours : postes déjà pourvus
  const avancement = enCours > 0
    ? Math.round(((enCours - reste) / enCours) * 100)
    : 0;

  return (
    <div
      className={`rounded-xl border p-4 shadow-sm ${
        total
          ? "border-[#1F2A44] bg-[#1F2A44] text-white"
          : "border-slate-200 bg-white"
      }`}
    >
      <div className="mb-3 flex items-center justify-between">
        <span className={`text-base font-bold ${total ? "text-white" : "text-slate-900"}`}>
          {titre}
        </span>
        {total && (
          <span className="rounded-full bg-white/15 px-2 py-0.5 text-xs">
            Tous les sites
          </span>
        )}
      </div>

      <dl className="space-y-1.5">
        {INDICATEURS_SITE.map((item) => (
          <div key={item.champ} className="flex items-baseline justify-between gap-3">
            <dt className={`text-sm ${total ? "text-slate-200" : "text-slate-500"}`}>
              {item.libelle}
            </dt>
            <dd className={`text-lg font-semibold ${total ? "text-white" : item.couleur}`}>
              {Number(valeurs[item.champ]) || 0}
            </dd>
          </div>
        ))}
      </dl>

      <div className="mt-3">
        <div className={`mb-1 flex justify-between text-xs ${total ? "text-slate-200" : "text-slate-500"}`}>
          <span>Avancement des recrutements en cours</span>
          <span className="font-semibold">{avancement} %</span>
        </div>
        <div className={`h-2 overflow-hidden rounded-full ${total ? "bg-white/20" : "bg-slate-100"}`}>
          <div
            className={`h-full rounded-full ${total ? "bg-emerald-300" : "bg-emerald-500"}`}
            style={{ width: `${avancement}%` }}
          />
        </div>
      </div>
    </div>
  );
}

function SyntheseParSite({ synthese, periode, onExporter, exportEnCours }) {
  const sites = synthese?.sites || [];

  const totaux = INDICATEURS_SITE.reduce((resultat, item) => ({
    ...resultat,
    [item.champ]: sites.reduce(
      (somme, site) => somme + (Number(site[item.champ]) || 0),
      0
    ),
  }), {});

  return (
    <div className="mb-6 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-4 flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div>
          <h2 className="font-semibold text-slate-900">Synthèse par site</h2>
          <p className="mt-1 text-sm text-slate-500">
            Ouvertures et volume clôturé {periode} ; effectif en cours et reste
            à recruter : tous les recrutements non clôturés à ce jour.
          </p>
        </div>

        <button
          type="button"
          onClick={onExporter}
          disabled={exportEnCours}
          title="Synthèse par site et postes ouverts, selon les filtres choisis"
          className="inline-flex shrink-0 items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <FileSpreadsheet size={16} />
          {exportEnCours ? "Export…" : "Exporter Excel"}
        </button>
      </div>

      {sites.length === 0 ? (
        <p className="text-sm text-slate-500">
          Aucune donnée pour la période sélectionnée.
        </p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {sites.map((site) => (
            <CarteSite key={site.site} titre={site.site} valeurs={site} />
          ))}
          <CarteSite titre="Total" valeurs={totaux} total />
        </div>
      )}
    </div>
  );
}

function PostesOuverts({ synthese, periode }) {
  const postes = synthese?.postes_ouverts || [];
  const effectifTotal = postes.reduce(
    (somme, item) => somme + (Number(item.effectif) || 0),
    0
  );
  const th = "sticky top-0 z-10 bg-[#1F2A44] px-3 py-2 text-xs font-semibold text-white";

  return (
    <div className="mt-6 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold text-slate-900">Postes ouverts {periode}</h2>
        <span className="text-sm text-slate-500">
          {postes.length} poste(s) — {effectifTotal} personne(s) visée(s)
        </span>
      </div>

      {postes.length === 0 ? (
        <p className="text-sm text-slate-500">
          Aucun poste ouvert sur la période sélectionnée.
        </p>
      ) : (
        <div className="max-h-[440px] overflow-y-auto rounded-lg border border-slate-200">
          <table className="w-full border-collapse">
            <thead>
              <tr>
                <th className={`${th} text-left`}>Site</th>
                <th className={`${th} text-left`}>Département</th>
                <th className={`${th} text-left`}>Poste</th>
                <th className={`${th} text-right`}>Effectif visé</th>
                <th className={`${th} text-left`}>Statut</th>
              </tr>
            </thead>

            <tbody>
              {postes.map((item, index) => (
                <tr
                  key={`${item.site}-${item.departement}-${item.poste}-${item.statut}`}
                  className={`${index % 2 === 0 ? "bg-white" : "bg-slate-50"} hover:bg-blue-50/50`}
                >
                  <td className="px-3 py-2 text-sm font-medium text-slate-900">{item.site}</td>
                  <td className="px-3 py-2 text-sm text-slate-600">{item.departement}</td>
                  <td className="px-3 py-2 text-sm text-slate-700">{item.poste}</td>
                  <td className="px-3 py-2 text-right text-sm font-semibold text-slate-900">
                    {item.effectif}
                  </td>
                  <td className="px-3 py-2">
                    <span
                      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ${
                        BADGES_STATUT[item.statut] || BADGES_STATUT["Pas commencé"]
                      }`}
                    >
                      {item.statut}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>

            <tfoot>
              <tr className="sticky bottom-0 bg-[#DCE6F1]">
                <td className="px-3 py-2 text-sm font-semibold text-slate-900">Total</td>
                <td />
                <td className="px-3 py-2 text-sm font-semibold text-slate-900">
                  {postes.length} poste(s)
                </td>
                <td className="px-3 py-2 text-right text-sm font-semibold text-slate-900">
                  {effectifTotal}
                </td>
                <td />
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  );
}


function StatCard({
  title,
  value,
  subtitle,
  icon: Icon,
  color,
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-slate-500">
            {title}
          </p>

          <p className="mt-2 text-3xl font-bold text-slate-900">
            {value}
          </p>

          <p className="mt-1 text-xs text-slate-500">
            {subtitle}
          </p>
        </div>

        <div className={`rounded-xl p-3 ${color}`}>
          <Icon size={22} />
        </div>
      </div>
    </div>
  );
}


function CustomTooltip({
  active,
  payload,
  label,
}) {
  if (!active || !payload?.length) {
    return null;
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-lg">
      <p className="mb-2 text-sm font-semibold text-slate-900">
        {label}
      </p>

      {payload.map((item) => (
        <div
          key={item.dataKey}
          className="flex min-w-[180px] items-center justify-between gap-5 text-sm"
        >
          <span
            style={{
              color: item.color,
            }}
          >
            {item.name}
          </span>

          <span className="font-semibold text-slate-900">
            {item.value}
          </span>
        </div>
      ))}
    </div>
  );
}


function GraphiqueVide({
  message = "Aucune donnée disponible pour cette période.",
}) {
  return (
    <div className="flex h-[340px] items-center justify-center rounded-lg bg-slate-50">
      <p className="text-center text-sm text-slate-500">
        {message}
      </p>
    </div>
  );
}


export default function DashboardRecrutement() {
  const maintenant = new Date();

  const anneeActuelle =
    maintenant.getFullYear();

  const trimestreActuel =
    Math.floor(
      maintenant.getMonth() / 3
    ) + 1;

  const [annee, setAnnee] = useState(
    String(anneeActuelle)
  );

  const [
    trimestre,
    setTrimestre,
  ] = useState(
    String(trimestreActuel)
  );

  // Mois facultatif dans le trimestre : "" = tout le trimestre
  const [mois, setMois] = useState("");

  const [
    donnees,
    setDonnees,
  ] = useState({
    mois: [],
    departements: [],
    indicateurs: {
      total_demandes: 0,
      total_personnes: 0,
      total_recrutes: 0,
      total_ecart: 0,
      total_departements: 0,
    },
  });

  const [
    chargement,
    setChargement,
  ] = useState(true);

  const [
    erreur,
    setErreur,
  ] = useState("");

  const [exportEnCours, setExportEnCours] = useState(false);

  const exporterSynthese = async () => {
    setExportEnCours(true);
    setErreur("");

    try {
      await recrutementApi.exporterSyntheseTableauDeBord({
        annee: Number(annee),
        trimestre: Number(trimestre),
        mois: mois ? Number(mois) : undefined,
      });
    } catch (error) {
      setErreur("Impossible d’exporter la synthèse.");
    } finally {
      setExportEnCours(false);
    }
  };


  useEffect(() => {
    let composantActif = true;

    const chargerTableauDeBord =
      async () => {
        setChargement(true);
        setErreur("");

        try {
          const resultat =
            await recrutementApi
              .obtenirTableauDeBord({
                annee: Number(annee),
                trimestre:
                  Number(trimestre),
                mois: mois ? Number(mois) : undefined,
              });

          if (composantActif) {
            setDonnees({
              mois:
                resultat?.mois || [],

              departements:
                resultat?.departements ||
                [],

              explicationEcart:
                resultat?.explication_ecart ||
                null,

              synthese:
                resultat?.synthese ||
                null,

              indicateurs: {
                total_demandes:
                  resultat
                    ?.indicateurs
                    ?.total_demandes ??
                  0,

                total_personnes:
                  resultat
                    ?.indicateurs
                    ?.total_personnes ??
                  0,

                total_recrutes:
                  resultat
                    ?.indicateurs
                    ?.total_recrutes ??
                  0,

                total_ecart:
                  resultat
                    ?.indicateurs
                    ?.total_ecart ??
                  0,

                total_departements:
                  resultat
                    ?.indicateurs
                    ?.total_departements ??
                  0,
              },
            });
          }
        } catch (error) {
          if (!composantActif) {
            return;
          }

          const message =
            typeof recrutementApi
              .extraireErreur ===
            "function"
              ? recrutementApi
                  .extraireErreur(error)
              : (
                  error?.response?.data
                    ?.detail ||
                  "Impossible de charger les statistiques."
                );

          setErreur(message);

          setDonnees({
            mois: [],
            departements: [],
            explicationEcart: null,
            synthese: null,
            indicateurs: {
              total_demandes: 0,
              total_personnes: 0,
              total_recrutes: 0,
              total_ecart: 0,
              total_departements: 0,
            },
          });
        } finally {
          if (composantActif) {
            setChargement(false);
          }
        }
      };

    chargerTableauDeBord();

    return () => {
      composantActif = false;
    };
  }, [annee, trimestre, mois]);


  const anneesDisponibles =
    useMemo(
      () =>
        Array.from(
          {
            length: 6,
          },
          (_, index) =>
            anneeActuelle - index
        ),
      [anneeActuelle]
    );


  const departementsAvecEcart =
    useMemo(
      () =>
        donnees.departements.map(
          (item) => {
            const demandes =
              Number(
                item.demandes
              ) || 0;

            const recrutes =
              Number(
                item.recrutes
              ) || 0;

            return {
              ...item,
              demandes,
              recrutes,
              ecart:
                item.ecart ??
                Math.max(
                  demandes - recrutes,
                  0
                ),
            };
          }
        ),
      [donnees.departements]
    );


  const indicateurs = useMemo(
    () => ({
      totalDemandes:
        donnees.indicateurs
          ?.total_demandes ?? 0,

      totalPersonnes:
        donnees.indicateurs
          ?.total_personnes ?? 0,

      totalRecrutes:
        donnees.indicateurs
          ?.total_recrutes ?? 0,

      totalEcart:
        donnees.indicateurs
          ?.total_ecart ?? 0,

      departements:
        donnees.indicateurs
          ?.total_departements ??
        donnees.departements.length,
    }),
    [
      donnees.indicateurs,
      donnees.departements.length,
    ]
  );


  // Les 3 mois du trimestre choisi, pour le filtre par mois
  const moisDuTrimestre = [0, 1, 2].map(
    (decalage) => (Number(trimestre) - 1) * 3 + 1 + decalage
  );

  const libelleTrimestre =
    TRIMESTRES.find((item) => item.value === trimestre)?.label || "";

  // « en novembre » ou « au 4e trimestre »
  const periodeSynthese = mois
    ? `en ${NOMS_MOIS[Number(mois) - 1]}`
    : `au ${libelleTrimestre}`;

  const moisAvecDonnees =
    donnees.mois.some(
      (item) =>
        Number(item.recrutes) > 0
    );

  const departementsAvecDonnees =
    departementsAvecEcart.length > 0;


  return (
    <div className="min-h-screen bg-slate-50 p-4 sm:p-6 lg:p-8">
      <div className="mb-6 flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Tableau de bord du recrutement
          </h1>

          <p className="mt-1 text-sm text-slate-500">
            Suivi trimestriel ou mensuel des besoins
            et des recrutements réalisés
          </p>
        </div>

        <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm sm:flex-row">
          <div className="flex items-center gap-2">
            <CalendarDays
              size={18}
              className="text-slate-500"
            />

            <select
              value={annee}
              onChange={(event) =>
                setAnnee(
                  event.target.value
                )
              }
              disabled={chargement}
              className="min-w-[120px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {anneesDisponibles.map(
                (item) => (
                  <option
                    key={item}
                    value={item}
                  >
                    Année {item}
                  </option>
                )
              )}
            </select>
          </div>

          <select
            value={trimestre}
            onChange={(event) => {
              setTrimestre(
                event.target.value
              );
              setMois("");
            }}
            disabled={chargement}
            className="min-w-[170px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {TRIMESTRES.map(
              (item) => (
                <option
                  key={item.value}
                  value={item.value}
                >
                  {item.label}
                </option>
              )
            )}
          </select>

          <select
            value={mois}
            onChange={(event) =>
              setMois(event.target.value)
            }
            disabled={chargement}
            className="min-w-[170px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <option value="">Tous les mois</option>
            {moisDuTrimestre.map((numero) => (
              <option key={numero} value={String(numero)}>
                {NOMS_MOIS[numero - 1].charAt(0).toUpperCase() +
                  NOMS_MOIS[numero - 1].slice(1)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {erreur && (
        <div className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {erreur}
        </div>
      )}

      {chargement && (
        <div className="mb-6 rounded-lg border border-blue-200 bg-blue-50 p-4 text-sm text-blue-700">
          Chargement des statistiques…
        </div>
      )}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        <StatCard
          title="Besoins exprimés"
          value={
            indicateurs.totalDemandes
          }
          subtitle="Demandes de recrutement"
          icon={BriefcaseBusiness}
          color="bg-blue-100 text-blue-700"
        />

        <StatCard
          title="Personnes à recruter"
          value={
            indicateurs.totalPersonnes
          }
          subtitle="Postes demandés (CDI + CDD)"
          icon={Users}
          color="bg-sky-100 text-sky-700"
        />

        <StatCard
          title="Personnes recrutées"
          value={
            indicateurs.totalRecrutes
          }
          subtitle="Recrutements réalisés"
          icon={TrendingUp}
          color="bg-emerald-100 text-emerald-700"
        />

        <StatCard
          title="Écart total"
          value={
            indicateurs.totalEcart
          }
          subtitle="Postes restant à pourvoir"
          icon={Building2}
          color="bg-orange-100 text-orange-700"
        />

        <StatCard
          title="Départements concernés"
          value={
            indicateurs.departements
          }
          subtitle="Départements demandeurs"
          icon={Building2}
          color="bg-violet-100 text-violet-700"
        />
      </div>

      {!chargement && (
        <SyntheseParSite
          synthese={donnees.synthese}
          periode={periodeSynthese}
          onExporter={exporterSynthese}
          exportEnCours={exportEnCours}
        />
      )}

      {!chargement && (
        <ExplicationEcart
          explication={
            donnees.explicationEcart
          }
          totalEcart={
            indicateurs.totalEcart
          }
        />
      )}

      <div className="grid gap-6 xl:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-5">
            <h2 className="font-semibold text-slate-900">
              Nombre de recrutements
              par mois
            </h2>

            <p className="mt-1 text-sm text-slate-500">
              Recrutements réalisés
              pendant la période
              sélectionnée
            </p>
          </div>

          {!chargement &&
          !moisAvecDonnees ? (
            <GraphiqueVide />
          ) : (
            <div className="h-[340px] w-full">
              <ResponsiveContainer
                width="100%"
                height="100%"
              >
                <BarChart
                  data={donnees.mois}
                  margin={{
                    top: 10,
                    right: 10,
                    left: -15,
                    bottom: 10,
                  }}
                >
                  <CartesianGrid
                    strokeDasharray="3 3"
                    vertical={false}
                    stroke="#e2e8f0"
                  />

                  <XAxis
                    dataKey="mois"
                    axisLine={false}
                    tickLine={false}
                    tick={{
                      fill: "#64748b",
                      fontSize: 12,
                    }}
                  />

                  <YAxis
                    allowDecimals={false}
                    axisLine={false}
                    tickLine={false}
                    tick={{
                      fill: "#64748b",
                      fontSize: 12,
                    }}
                  />

                  <Tooltip
                    content={
                      <CustomTooltip />
                    }
                    cursor={{
                      fill: "#f1f5f9",
                    }}
                  />

                  <Bar
                    dataKey="recrutes"
                    name="Personnes recrutées"
                    fill="#2563eb"
                    radius={[
                      6,
                      6,
                      0,
                      0,
                    ]}
                    maxBarSize={65}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-5">
            <h2 className="font-semibold text-slate-900">
              Écart par département
            </h2>

            <p className="mt-1 text-sm text-slate-500">
              Nombre demandé moins nombre
              recruté
            </p>
          </div>

          {!chargement &&
          !departementsAvecDonnees ? (
            <GraphiqueVide />
          ) : (
            <div className="h-[340px] w-full">
              <ResponsiveContainer
                width="100%"
                height="100%"
              >
                <BarChart
                  data={
                    departementsAvecEcart
                  }
                  margin={{
                    top: 10,
                    right: 10,
                    left: -15,
                    bottom: 45,
                  }}
                >
                  <CartesianGrid
                    strokeDasharray="3 3"
                    vertical={false}
                    stroke="#e2e8f0"
                  />

                  <XAxis
                    dataKey="departement"
                    axisLine={false}
                    tickLine={false}
                    interval={0}
                    angle={-20}
                    textAnchor="end"
                    height={70}
                    tick={{
                      fill: "#64748b",
                      fontSize: 11,
                    }}
                  />

                  <YAxis
                    allowDecimals={false}
                    axisLine={false}
                    tickLine={false}
                    tick={{
                      fill: "#64748b",
                      fontSize: 12,
                    }}
                  />

                  <Tooltip
                    content={
                      <CustomTooltip />
                    }
                    cursor={{
                      fill: "#f1f5f9",
                    }}
                  />

                  <Legend
                    verticalAlign="top"
                    align="right"
                    wrapperStyle={{
                      paddingBottom:
                        "20px",
                      fontSize: "12px",
                    }}
                  />

                  <Bar
                    dataKey="demandes"
                    name="Nombre demandé"
                    fill="#94a3b8"
                    radius={[
                      5,
                      5,
                      0,
                      0,
                    ]}
                    maxBarSize={32}
                  />

                  <Bar
                    dataKey="recrutes"
                    name="Nombre recruté"
                    fill="#16a34a"
                    radius={[
                      5,
                      5,
                      0,
                      0,
                    ]}
                    maxBarSize={32}
                  />

                  <Bar
                    dataKey="ecart"
                    name="Écart"
                    fill="#f97316"
                    radius={[
                      5,
                      5,
                      0,
                      0,
                    ]}
                    maxBarSize={32}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {!chargement && (
        <PostesOuverts
          synthese={donnees.synthese}
          periode={periodeSynthese}
        />
      )}
    </div>
  );
}