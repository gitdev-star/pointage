import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Table, TableBody, TableCell, TableContainer, TableHead,
  TablePagination, TableRow, ToggleButton, ToggleButtonGroup, Typography,
} from "@mui/material";
import { messageErreur } from "../../utils/fichierPrive";
import { Champ, Choix, nomsDepartements } from "./Filtres";
import MargeDialog from "./MargeDialog";
import { decaler, duree, isoDate } from "./format";
import { heuresSupApi } from "./heuresSupApi";

const PAR_PAGE = 50;
const ANOMALIES = ["SANS_POINTAGE", "ECART", "NON_AUTORISE"];
const A_COMPTER = [...ANOMALIES, "PERMISSION"];
const COULEURS = {
  CONFORME: "success", SANS_POINTAGE: "error", ECART: "warning", NON_AUTORISE: "error", PERMISSION: "info", A_VENIR: "default",
};

const COLONNES = {
  jour: ["Matricule", "Nom", "Usine", "Département / section", "Horaire autorisé", "Arrivée", "Sortie", "HS autorisées",
    "HS pointées", "Écart", "Situation"],
  mois: ["Matricule", "Nom", "Usine", "Département / section", "Jours autorisés", "HS autorisées", "HS pointées",
    "Sans pointage", "Écarts", "HS sans autorisation", "Permissions à vérifier"],
};

// "2026-12" → premier et dernier jour du mois
const bornesDuMois = (mois) => {
  const [annee, numero] = mois.split("-").map(Number);
  return [`${mois}-01`, isoDate(new Date(annee, numero, 0))];
};

// Nombre de lignes du jour, ou total des anomalies du mois, pour une situation
const compter = (lignes, vue, statut) =>
  vue === "jour" ? lignes.filter((l) => l.statut === statut).length : lignes.reduce((t, l) => t + l[statut], 0);

const somme = (lignes, champ) => lignes.reduce((t, l) => t + l[champ], 0);

export default function SuiviTab({ usines, peutSaisir }) {
  const [vue, setVue] = useState("jour");
  const [jour, setJour] = useState(() => decaler(-1)); // la veille : journée complète
  const [mois, setMois] = useState(() => decaler(0).slice(0, 7));
  const [filtres, setFiltres] = useState({ usine: "", departement: "", statut: "", recherche: "" });
  const [suivi, setSuivi] = useState(null);
  const [erreur, setErreur] = useState("");
  const [loading, setLoading] = useState(false);
  const [exportEnCours, setExportEnCours] = useState(false);
  const [page, setPage] = useState(0);
  const [margeOuverte, setMargeOuverte] = useState(false);
  const demande = useRef(0);

  const [debut, fin] = useMemo(
    () => (vue === "jour" ? [jour, jour] : mois ? bornesDuMois(mois) : ["", ""]),
    [vue, jour, mois]
  );

  const charger = useCallback(async () => {
    if (!debut) return;
    const numero = ++demande.current; // ignore la réponse d'une date quittée entre-temps
    setLoading(true);
    setSuivi(null);
    setErreur("");
    try {
      const data = await heuresSupApi.suivi({ date_from: debut, date_to: fin, vue });
      if (numero === demande.current) setSuivi({ ...data, vue });
    } catch (e) {
      if (numero === demande.current) setErreur(messageErreur(e, "Erreur de chargement."));
    } finally {
      if (numero === demande.current) setLoading(false);
    }
  }, [debut, fin, vue]);

  useEffect(() => { charger(); }, [charger]);
  useEffect(() => { setPage(0); }, [filtres, suivi]);

  const filtrer = (champ) => (valeur) =>
    setFiltres((f) => ({ ...f, [champ]: valeur, ...(champ === "usine" ? { departement: "" } : {}) }));

  // Tout sauf la situation : les compteurs restent visibles quand on clique sur l'un d'eux
  const perimetre = useMemo(() => {
    const mots = filtres.recherche.toLowerCase().split(/\s+/).filter(Boolean);
    return (suivi?.lignes || []).filter(
      (l) =>
        (!filtres.usine || l.usine === filtres.usine) &&
        (!filtres.departement || l.departement === filtres.departement) &&
        mots.every((m) => `${l.matricule} ${l.nom}`.toLowerCase().includes(m))
    );
  }, [suivi, filtres.usine, filtres.departement, filtres.recherche]);

  const statuts = vue === "jour" ? ["CONFORME", ...A_COMPTER, "A_VENIR"] : A_COMPTER;
  const statut = statuts.includes(filtres.statut) ? filtres.statut : "";
  const lignes = !statut
    ? perimetre
    : perimetre.filter((l) => (vue === "jour" ? l.statut === statut : l[statut] > 0));

  const exporter = async () => {
    setExportEnCours(true);
    setErreur("");
    try {
      const data = await heuresSupApi.exporter({
        date_from: debut, date_to: fin, usine: filtres.usine, departement: filtres.departement,
        recherche: filtres.recherche,
      });
      const lien = document.createElement("a");
      lien.href = URL.createObjectURL(data);
      lien.download = `suivi_hs_${debut}_${fin}.xlsx`;
      lien.click();
      setTimeout(() => URL.revokeObjectURL(lien.href), 60000);
    } catch {
      setErreur("L'export n'a pas pu être créé.");
    } finally {
      setExportEnCours(false);
    }
  };

  const usineId = usines.find((u) => u.nom === filtres.usine)?.id;

  return (
    <>
      <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap", alignItems: "center", mb: 2 }}>
        <ToggleButtonGroup size="small" exclusive value={vue} onChange={(_, v) => v && setVue(v)}>
          <ToggleButton value="jour">Jour</ToggleButton>
          <ToggleButton value="mois">Mois</ToggleButton>
        </ToggleButtonGroup>
        {vue === "jour" ? (
          <Champ type="date" label="Date" value={jour} onChange={(e) => setJour(e.target.value)} />
        ) : (
          <Champ type="month" label="Mois" value={mois} onChange={(e) => setMois(e.target.value)} />
        )}
        <Choix label="Usine" vide="Toutes" value={filtres.usine} onChange={filtrer("usine")}
          options={usines.map((u) => [u.nom, u.nom])} />
        <Choix label="Département" vide="Tous" largeur={200} value={filtres.departement}
          onChange={filtrer("departement")} options={nomsDepartements(usines, usineId)} />
        <Champ label="Nom ou matricule" value={filtres.recherche}
          onChange={(e) => filtrer("recherche")(e.target.value)} />
        <Button variant="outlined" sx={{ ml: "auto" }} disabled={!suivi || exportEnCours} onClick={exporter}>
          {exportEnCours ? "Export en cours..." : "Exporter en Excel"}
        </Button>
      </Box>

      {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}
      {loading && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 2, my: 4 }}>
          <CircularProgress size={24} />
          <Typography color="text.secondary">Comparaison avec les pointages, une vingtaine de secondes au plus...</Typography>
        </Box>
      )}

      {suivi && suivi.vue === vue && (
        <>
          <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "center", mb: 2 }}>
            <Typography variant="body2" sx={{ mr: 1 }}>
              HS autorisées : <strong>{duree(somme(perimetre, "autorise"))}</strong>, pointées :{" "}
              <strong>{duree(somme(perimetre, "pointe"))}</strong>
            </Typography>
            {statuts.map((s) => (
              <Chip key={s} label={`${suivi.libelles[s]} : ${compter(perimetre, vue, s)}`} color={COULEURS[s]}
                variant={statut === s ? "filled" : "outlined"}
                onClick={() => filtrer("statut")(statut === s ? "" : s)} />
            ))}
          </Box>

          <TableContainer component={Paper}>
            <Table size="small">
              <TableHead>
                <TableRow sx={{ backgroundColor: "#f5f5f5" }}>
                  {COLONNES[vue].map((c) => <TableCell key={c}><strong>{c}</strong></TableCell>)}
                </TableRow>
              </TableHead>
              <TableBody>
                {lignes.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={COLONNES[vue].length} align="center" sx={{ py: 4, color: "text.secondary" }}>
                      Aucune ligne pour ces filtres.
                    </TableCell>
                  </TableRow>
                ) : lignes.slice(page * PAR_PAGE, (page + 1) * PAR_PAGE).map((l) => (
                  <TableRow key={`${l.matricule}-${l.statut || ""}`} hover>
                    <TableCell>{l.matricule}</TableCell>
                    <TableCell>{l.nom}</TableCell>
                    <TableCell>{l.usine}</TableCell>
                    <TableCell>{[l.departement, l.section].filter(Boolean).join(" / ")}</TableCell>
                    {vue === "jour" ? (
                      <>
                        <TableCell>{l.horaire || "—"}</TableCell>
                        <TableCell>{l.arrivee || "—"}</TableCell>
                        <TableCell>{l.sortie || "—"}</TableCell>
                        <TableCell>{duree(l.autorise)}</TableCell>
                        <TableCell>{duree(l.pointe)}</TableCell>
                        <TableCell>{duree(l.ecart, true)}</TableCell>
                        <TableCell>
                          <Chip size="small" color={COULEURS[l.statut]} label={suivi.libelles[l.statut]} />
                          {l.permission && (
                            <Typography variant="caption" display="block">Permission : {l.permission}</Typography>
                          )}
                        </TableCell>
                      </>
                    ) : (
                      <>
                        <TableCell>{l.jours_autorises}</TableCell>
                        <TableCell>{duree(l.autorise)}</TableCell>
                        <TableCell>{duree(l.pointe)}</TableCell>
                        {A_COMPTER.map((a) => <TableCell key={a}>{l[a] || "—"}</TableCell>)}
                      </>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <TablePagination component="div" count={lignes.length} page={page} rowsPerPage={PAR_PAGE}
              rowsPerPageOptions={[PAR_PAGE]} onPageChange={(_, p) => setPage(p)}
              labelDisplayedRows={({ from, to, count }) => `${from}–${to} sur ${count}`} />
          </TableContainer>

          <Typography variant="caption" color="text.secondary" display="block" mt={1}>
            Un écart est signalé à partir de {suivi.marge} minutes, en plus ou en moins. La journée en cours n'est comparée
            que le lendemain, une fois toutes les sorties pointées. « Permission, à vérifier » : il manque des HS, mais la
            personne avait une permission en heure ce jour-là.
            {suivi.inconnus > 0 &&
              ` ${suivi.inconnus} personne(s) avec des HS ne sont pas reconnues dans la liste des employés.`}
          </Typography>
          {peutSaisir && (
            <Button size="small" onClick={() => setMargeOuverte(true)}>Modifier les {suivi.marge} minutes</Button>
          )}
          {margeOuverte && (
            <MargeDialog marge={suivi.marge} onClose={() => setMargeOuverte(false)}
              onChange={() => { setMargeOuverte(false); charger(); }} />
          )}
        </>
      )}
    </>
  );
}
