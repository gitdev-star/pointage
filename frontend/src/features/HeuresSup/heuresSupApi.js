import hrClient from "../../api/hrClient";

const BASE = "heures-sup";
const donnees = (r) => r.data;

const formulaire = ({ date, usine, heureDebut, heureFin, commentaire, lignes, fichiers }) => {
  const form = new FormData();
  form.append("date", date);
  form.append("usine", usine);
  form.append("heure_debut", heureDebut);
  form.append("heure_fin", heureFin);
  form.append("commentaire", commentaire);
  form.append("lignes", JSON.stringify(lignes));
  fichiers.forEach((f) => form.append("fichiers", f));
  return form;
};

export const heuresSupApi = {
  referentiel: () => hrClient.get(`${BASE}/referentiel/`).then(donnees),
  salaries: (params) => hrClient.get(`${BASE}/salaries/`, { params }).then(donnees),
  verifier: (corps) => hrClient.post(`${BASE}/verifier/`, corps).then(donnees),

  listes: (params) => hrClient.get(`${BASE}/autorisations/`, { params }).then(donnees),
  liste: (id) => hrClient.get(`${BASE}/autorisations/${id}/`).then(donnees),
  historique: (id) => hrClient.get(`${BASE}/autorisations/${id}/historique/`).then(donnees),
  enregistrer: (id, liste) =>
    id
      ? hrClient.put(`${BASE}/autorisations/${id}/`, formulaire(liste))
      : hrClient.post(`${BASE}/autorisations/`, formulaire(liste)),
  supprimer: (id) => hrClient.delete(`${BASE}/autorisations/${id}/`),

  urlPage: (id) => `${BASE}/pages/${id}/`,
  retirerPage: (id) => hrClient.delete(`${BASE}/pages/${id}/`),

  changerMarge: (marge) => hrClient.put(`${BASE}/reglages/`, { marge }),
  suivi: (params) => hrClient.get(`${BASE}/suivi/`, { params }).then(donnees),
  exporter: (params) => hrClient.get(`${BASE}/export/`, { params, responseType: "blob" }).then(donnees),
};
