import React, { useEffect, useState } from "react";
import { AlertCircle, Loader2, Lock, LockOpen } from "lucide-react";
import recrutementApi from "../../../api/recrutementApi";

export function BadgeConfidentiel({ demande }) {
  if (!demande?.confidentiel) return null;

  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-slate-800 px-2 py-0.5 text-xs font-semibold text-white">
      <Lock size={12} /> Confidentiel
    </span>
  );
}

const CHOIX = [
  {
    valeur: false,
    titre: "Normal",
    texte: "Visible comme d'habitude, selon les droits et le département.",
    Icone: LockOpen,
  },
  {
    valeur: true,
    titre: "Confidentiel",
    texte: "Visible seulement par les personnes autorisées et le demandeur.",
    Icone: Lock,
  },
];

// Choix du DRH, avec les personnes qui garderont l'accès. value : true, false, ou null si rien n'est choisi
export function ChoixConfidentialite({ demandeId, value, onChange, disabled }) {
  const [infos, setInfos] = useState(null);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    let actif = true;
    setInfos(null);
    setErreur("");
    recrutementApi
      .obtenirAccesConfidentiel(demandeId)
      .then((data) => actif && setInfos(data))
      .catch((e) => actif && setErreur(recrutementApi.extraireErreur(e)));
    return () => { actif = false; };
  }, [demandeId]);

  return (
    <div>
      <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Confidentialité du recrutement">
        {CHOIX.map(({ valeur, titre, texte, Icone }) => (
          <label
            key={titre}
            className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${
              value === valeur ? "border-blue-500 bg-blue-50" : "border-slate-300 bg-white"
            }`}
          >
            <input
              type="radio"
              name="confidentiel"
              className="mt-1"
              checked={value === valeur}
              disabled={disabled}
              onChange={() => onChange(valeur)}
            />
            <span>
              <span className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                <Icone size={15} /> {titre}
              </span>
              <span className="mt-0.5 block text-xs text-slate-500">{texte}</span>
            </span>
          </label>
        ))}
      </div>

      {value === true && (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
          {erreur && <p className="text-red-700">{erreur}</p>}
          {!infos && !erreur && <Loader2 size={16} className="animate-spin" />}
          {infos && (
            <>
              <p className="font-semibold text-slate-800">
                {infos.acces.length} personne(s) auront accès :
              </p>
              <ul className="mt-1 list-disc pl-5 text-slate-700">
                {infos.acces.map((p) => (
                  <li key={p.id}>{p.nom} <span className="text-slate-500">({p.motif})</span></li>
                ))}
              </ul>
              {infos.responsable_sans_acces && (
                <p className="mt-2 flex items-start gap-1.5 text-amber-700">
                  <AlertCircle size={16} className="mt-0.5 shrink-0" />
                  {infos.responsable_sans_acces}, responsable du recrutement, n'aura pas accès à ce dossier et ne
                  recevra pas le mail. Donnez-lui le droit dans « Utilisateurs RH » si besoin.
                </p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

// Pour le DRH, après l'approbation
export function ModifierConfidentialite({ demande, onChange }) {
  const [ouvert, setOuvert] = useState(false);
  const [valeur, setValeur] = useState(demande.confidentiel);
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState("");

  const ouvrir = () => {
    setValeur(demande.confidentiel);
    setErreur("");
    setOuvert(true);
  };

  const enregistrer = async () => {
    setEnvoi(true);
    setErreur("");
    try {
      await recrutementApi.modifierConfidentialite(demande.id, valeur);
      setOuvert(false);
      onChange();
    } catch (e) {
      setErreur(recrutementApi.extraireErreur(e));
    } finally {
      setEnvoi(false);
    }
  };

  if (!ouvert) {
    return (
      <button
        type="button"
        onClick={ouvrir}
        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
      >
        {demande.confidentiel ? <Lock size={14} /> : <LockOpen size={14} />} Confidentialité
      </button>
    );
  }

  return (
    <div className="mt-2 w-full rounded-xl border border-slate-200 bg-white p-4">
      <ChoixConfidentialite demandeId={demande.id} value={valeur} onChange={setValeur} disabled={envoi} />
      {erreur && <p className="mt-2 text-sm text-red-700">{erreur}</p>}
      <div className="mt-3 flex justify-end gap-2">
        <button
          type="button"
          disabled={envoi}
          onClick={() => setOuvert(false)}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700"
        >
          Annuler
        </button>
        <button
          type="button"
          disabled={envoi || valeur === demande.confidentiel}
          onClick={enregistrer}
          className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          Enregistrer
        </button>
      </div>
    </div>
  );
}
