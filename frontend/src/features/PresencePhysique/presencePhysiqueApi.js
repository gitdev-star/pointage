import hrClient from "../../api/hrClient";

const BASE = "presence-physique";

export const presencePhysiqueApi = {
  jour: (date) => hrClient.get(`${BASE}/jour/`, { params: { date } }).then((r) => r.data),

  enregistrer: ({ departement, date, nbPresents, commentaire, fichiers }) => {
    const form = new FormData();
    form.append("departement", departement);
    form.append("date", date);
    form.append("nb_presents", nbPresents);
    form.append("commentaire", commentaire);
    fichiers.forEach((f) => form.append("fichiers", f));
    return hrClient.post(`${BASE}/fiches/`, form);
  },

  urlPage: (id) => `${BASE}/pages/${id}/`,
  retirerPage: (id) => hrClient.delete(`${BASE}/pages/${id}/`),

  departements: () => hrClient.get(`${BASE}/departements/`).then((r) => r.data),
  choisirDepartements: (ids) => hrClient.put(`${BASE}/departements/`, { departements: ids }),
};
