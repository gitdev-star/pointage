import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  Typography,
} from "@mui/material";
import { messageErreur, ouvrirFichierPrive } from "../../utils/fichierPrive";
import { Champ, Choix, nomsDepartements } from "./Filtres";
import HistoriqueDialog from "./HistoriqueDialog";
import ListeDialog from "./ListeDialog";
import { decaler, frDate, isoDate } from "./format";
import { heuresSupApi } from "./heuresSupApi";

const COLONNES = ["Date", "Usine", "Horaire", "Salariés", "Fiche signée", "Saisi par", ""];

export default function ListesTab({ usines, peutSaisir }) {
  const [filtres, setFiltres] = useState({
    date_from: decaler(-30), date_to: decaler(31), usine: "", departement: "", recherche: "",
  });
  const [listes, setListes] = useState(null);
  const [erreur, setErreur] = useState("");
  const [edition, setEdition] = useState(null); // liste à modifier, à reprendre, ou {} pour une nouvelle
  const [historique, setHistorique] = useState(null);
  const demande = useRef(0);

  const charger = useCallback(async () => {
    const numero = ++demande.current; // ignore les réponses dépassées
    try {
      const data = await heuresSupApi.listes(filtres);
      if (numero !== demande.current) return;
      setListes(data);
      setErreur("");
    } catch (e) {
      if (numero !== demande.current) return;
      setListes([]);
      setErreur(messageErreur(e, "Erreur de chargement."));
    }
  }, [filtres]);

  useEffect(() => {
    const attente = setTimeout(charger, 300); // évite un appel par lettre tapée
    return () => clearTimeout(attente);
  }, [charger]);

  const filtrer = (champ) => (valeur) =>
    setFiltres((f) => ({ ...f, [champ]: valeur, ...(champ === "usine" ? { departement: "" } : {}) }));

  const ouvrir = async (id, reprise) => {
    try {
      const liste = await heuresSupApi.liste(id);
      setEdition(reprise ? { ...liste, id: null, date: isoDate(new Date()), pages: [], commentaire: "" } : liste);
    } catch (e) {
      setErreur(messageErreur(e, "Erreur de chargement."));
    }
  };

  const supprimer = async (l) => {
    if (!window.confirm(`Supprimer la liste de ${l.usine_nom} du ${frDate(l.date)} et sa fiche ?`)) return;
    try {
      await heuresSupApi.supprimer(l.id);
      charger();
    } catch (e) {
      setErreur(messageErreur(e, "La liste n'a pas pu être supprimée."));
    }
  };

  return (
    <>
      <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap", alignItems: "center", mb: 2 }}>
        <Champ type="date" label="Du" value={filtres.date_from} onChange={(e) => filtrer("date_from")(e.target.value)} />
        <Champ type="date" label="Au" value={filtres.date_to} onChange={(e) => filtrer("date_to")(e.target.value)} />
        <Choix label="Usine" vide="Toutes" value={filtres.usine} onChange={filtrer("usine")}
          options={usines.map((u) => [u.id, u.nom])} />
        <Choix label="Département" vide="Tous" largeur={200} value={filtres.departement}
          onChange={filtrer("departement")} options={nomsDepartements(usines, filtres.usine)} />
        <Champ label="Nom ou matricule" value={filtres.recherche}
          onChange={(e) => filtrer("recherche")(e.target.value)} />
        {peutSaisir && (
          <Button variant="contained" sx={{ ml: "auto" }} onClick={() => setEdition({})}>Nouvelle liste</Button>
        )}
      </Box>

      {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}

      <TableContainer component={Paper}>
        <Table size="small">
          <TableHead>
            <TableRow sx={{ backgroundColor: "#f5f5f5" }}>
              {COLONNES.map((c) => <TableCell key={c}><strong>{c}</strong></TableCell>)}
            </TableRow>
          </TableHead>
          <TableBody>
            {!listes ? (
              <TableRow><TableCell colSpan={7} align="center"><CircularProgress size={24} /></TableCell></TableRow>
            ) : listes.length === 0 ? (
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ py: 4, color: "text.secondary" }}>
                  Aucune liste pour ces filtres.
                </TableCell>
              </TableRow>
            ) : listes.map((l) => (
              <TableRow key={l.id} hover>
                <TableCell>{frDate(l.date)}</TableCell>
                <TableCell><strong>{l.usine_nom}</strong></TableCell>
                <TableCell>{l.heure_debut} – {l.heure_fin}</TableCell>
                <TableCell>{l.nb_salaries}</TableCell>
                <TableCell>
                  {l.pages.map((p, i) => (
                    <Chip key={p.id} size="small" color="success" variant="outlined" sx={{ mr: 0.5 }} title={p.nom}
                      label={l.pages.length > 1 ? `Voir ${i + 1}` : "Voir"}
                      onClick={() => ouvrirFichierPrive(heuresSupApi.urlPage(p.id))} />
                  ))}
                </TableCell>
                <TableCell>
                  {l.saisi_par || "—"}
                  {l.commentaire && (
                    <Typography variant="caption" color="text.secondary" display="block">{l.commentaire}</Typography>
                  )}
                </TableCell>
                <TableCell align="right">
                  <Button size="small" onClick={() => ouvrir(l.id)}>{peutSaisir ? "Modifier" : "Ouvrir"}</Button>
                  {peutSaisir && <Button size="small" onClick={() => ouvrir(l.id, true)}>Reprendre</Button>}
                  <Button size="small" onClick={() => setHistorique(l)}>Historique</Button>
                  {peutSaisir && <Button size="small" color="error" onClick={() => supprimer(l)}>Supprimer</Button>}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      <Typography variant="caption" color="text.secondary" display="block" mt={1}>
        « Reprendre » crée une nouvelle liste avec les mêmes salariés : il reste à vérifier la date et à joindre la
        nouvelle fiche.
      </Typography>

      {edition && (
        <ListeDialog liste={edition} usines={usines} lectureSeule={!peutSaisir} onChange={charger}
          onClose={() => setEdition(null)} />
      )}
      {historique && <HistoriqueDialog liste={historique} onClose={() => setHistorique(null)} />}
    </>
  );
}
