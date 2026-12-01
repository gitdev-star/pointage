// ─── ExplicationEcart.jsx ─────────────────────────────────────────────────────
// Tableau de bord du recrutement : pourquoi l'écart entre les postes demandés
// et les personnes recrutées (postes restants par cause, détail par demande).

import React, { useState } from "react";
import { ChevronDown, ChevronRight, HelpCircle } from "lucide-react";

const COULEURS = {
  PAS_COMMENCE: "bg-slate-100 text-slate-700",
  EN_COURS: "bg-blue-100 text-blue-700",
  EN_PAUSE: "bg-amber-100 text-amber-800",
  A_CONFIRMER: "bg-emerald-100 text-emerald-700",
  CONFIRME_APRES: "bg-violet-100 text-violet-700",
  CLOTURE: "bg-red-100 text-red-700",
};

const pluriel = (nombre, mot) => `${nombre} ${mot}${nombre > 1 ? "s" : ""}`;

function LigneCause({ cause }) {
  const [ouverte, setOuverte] = useState(false);
  const Chevron = ouverte ? ChevronDown : ChevronRight;

  return (
    <div className="border-b border-slate-100 last:border-b-0">
      <button
        type="button"
        onClick={() => setOuverte(!ouverte)}
        className="flex w-full items-center gap-3 py-2 text-left hover:bg-slate-50"
      >
        <Chevron size={16} className="shrink-0 text-slate-400" />
        <span
          className={`min-w-[44px] rounded-md px-2 py-0.5 text-center text-sm font-bold ${
            COULEURS[cause.code] || "bg-slate-100 text-slate-700"
          }`}
        >
          {cause.postes}
        </span>
        <span className="text-sm text-slate-800">{cause.libelle}</span>
        <span className="ml-auto text-xs text-slate-500">
          {pluriel(cause.demandes.length, "demande")}
        </span>
      </button>

      {ouverte && (
        <div className="mb-3 overflow-x-auto pl-7">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-slate-500">
                <th className="py-1 pr-4 font-medium">Référence</th>
                <th className="py-1 pr-4 font-medium">Département</th>
                <th className="py-1 pr-4 font-medium">Poste</th>
                <th className="py-1 pr-4 font-medium">Postes restants</th>
                <th className="py-1 font-medium">Précision</th>
              </tr>
            </thead>
            <tbody>
              {cause.demandes.map((d) => (
                <tr key={`${cause.code}-${d.demande_id}`} className="border-t border-slate-100">
                  <td className="py-1 pr-4 font-medium text-slate-800">{d.reference}</td>
                  <td className="py-1 pr-4 text-slate-600">{d.departement}</td>
                  <td className="py-1 pr-4 text-slate-600">{d.poste || "—"}</td>
                  <td className="py-1 pr-4 text-slate-600">
                    {d.postes} sur {d.postes_demandes}
                  </td>
                  <td className="py-1 text-slate-600">
                    {d.etape ? `Étape : ${d.etape}` : d.motif_pause || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function ExplicationEcart({ explication, totalEcart }) {
  const causes = explication?.causes || [];
  const compensation = explication?.compensation || 0;

  if (!totalEcart || !causes.length) {
    return null;
  }

  return (
    <div className="mb-6 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex items-start gap-3">
        <div className="rounded-xl bg-orange-100 p-2 text-orange-700">
          <HelpCircle size={20} />
        </div>
        <div>
          <h2 className="font-semibold text-slate-900">Pourquoi cet écart ?</h2>
          <p className="mt-1 text-sm text-slate-500">
            {pluriel(totalEcart, "poste")} restant à pourvoir sur le trimestre, par cause.
            Cliquez sur une ligne pour voir les recrutements concernés.
          </p>
        </div>
      </div>

      <div>
        {causes.map((cause) => (
          <LigneCause key={cause.code} cause={cause} />
        ))}
      </div>

      {compensation > 0 && (
        <div className="flex items-center gap-3 border-t border-slate-100 py-2 pl-7">
          <span className="min-w-[44px] rounded-md bg-emerald-50 px-2 py-0.5 text-center text-sm font-bold text-emerald-700">
            −{compensation}
          </span>
          <span className="text-sm text-slate-700">
            Compensés par d'autres embauches du trimestre dans le même département
            (demande plus ancienne ou embauches au-delà du nombre demandé)
          </span>
        </div>
      )}

      <div className="mt-1 flex items-center gap-3 border-t border-slate-200 pt-2 pl-7">
        <span className="min-w-[44px] rounded-md bg-orange-100 px-2 py-0.5 text-center text-sm font-bold text-orange-700">
          {totalEcart}
        </span>
        <span className="text-sm font-semibold text-slate-800">Écart total</span>
      </div>
    </div>
  );
}
