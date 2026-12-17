import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert, Box, Button, Chip, CircularProgress, FormControl, InputLabel, MenuItem, Paper, Select, Table, TableBody,
  TableCell, TableContainer, TableHead, TableRow, TextField, Typography,
} from "@mui/material";
import { useHRAuth } from "../../contexts/HRAuthContext";
import { messageErreur, ouvrirFichierPrive } from "../../utils/fichierPrive";
import DepartementsDialog from "./DepartementsDialog";
import FicheDialog from "./FicheDialog";
import { presencePhysiqueApi } from "./presencePhysiqueApi";

const aujourdhui = () => {
  const d = new Date();
  return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
};

const jointe = (ligne) => Boolean(ligne.fiche?.pages.length);

export default function PresencePhysiquePage() {
  const { can } = useHRAuth();
  const peutJoindre = can("presence_physique_write");

  const [date, setDate] = useState(aujourdhui);
  const [usine, setUsine] = useState("");
  const [etat, setEtat] = useState(null);
  const [erreur, setErreur] = useState("");
  const [loading, setLoading] = useState(false);
  const [ligneOuverte, setLigneOuverte] = useState(null);
  const [choixDepartements, setChoixDepartements] = useState(false);
  const demande = useRef(0);

  const charger = useCallback(async () => {
    if (!date) return;
    const numero = ++demande.current; // ignore la réponse d'une date quittée entre-temps
    setLoading(true);
    try {
      const data = await presencePhysiqueApi.jour(date);
      if (numero === demande.current) {
        setEtat(data);
        setErreur("");
      }
    } catch (e) {
      if (numero === demande.current) {
        setEtat(null);
        setErreur(messageErreur(e, "Erreur de chargement."));
      }
    } finally {
      if (numero === demande.current) setLoading(false);
    }
  }, [date]);

  useEffect(() => { charger(); }, [charger]);

  const toutes = etat?.departements ?? [];
  const usines = [...new Set([...toutes.map((l) => l.usine_nom), ...(usine ? [usine] : [])])];
  const lignes = toutes.filter((l) => !usine || l.usine_nom === usine);
  const nbJointes = lignes.filter(jointe).length;
  const nbEcarts = lignes.filter((l) => l.ecart).length;

  return (
    <Box sx={{ p: 3 }}>
      <Typography variant="h5" fontWeight={700}>Contrôle de présence physique</Typography>
      <Typography variant="body2" color="text.secondary" mb={3}>
        Fiches signées par les responsables, comparées aux pointages du jour.
      </Typography>

      <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap", alignItems: "center", mb: 2 }}>
        <TextField
          size="small" type="date" label="Date" value={date} onChange={(e) => setDate(e.target.value)}
          InputLabelProps={{ shrink: true }} inputProps={{ max: aujourdhui() }}
        />
        <FormControl size="small" sx={{ minWidth: 160 }}>
          <InputLabel>Usine</InputLabel>
          <Select label="Usine" value={usine} onChange={(e) => setUsine(e.target.value)}>
            <MenuItem value="">Toutes</MenuItem>
            {usines.map((u) => <MenuItem key={u} value={u}>{u}</MenuItem>)}
          </Select>
        </FormControl>
        <Button onClick={charger} disabled={loading}>Actualiser</Button>
        {peutJoindre && (
          <Button variant="outlined" onClick={() => setChoixDepartements(true)}>Départements à contrôler</Button>
        )}
        {etat && (
          <Box sx={{ display: "flex", gap: 1, ml: "auto" }}>
            <Chip label={`Jointes : ${nbJointes} / ${lignes.length}`}
              color={lignes.length && nbJointes === lignes.length ? "success" : "warning"} />
            <Chip label={`Écarts : ${nbEcarts}`} color={nbEcarts ? "error" : "default"} />
          </Box>
        )}
      </Box>

      {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}
      {etat && !etat.pointages_disponibles && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Les pointages sont indisponibles pour le moment. Vous pouvez quand même joindre les fiches : la comparaison
          se fera plus tard.
        </Alert>
      )}

      <TableContainer component={Paper}>
        <Table size="small">
          <TableHead>
            <TableRow sx={{ backgroundColor: "#f5f5f5" }}>
              {["Usine", "Département", "Effectif", "Présents sur la fiche", "Pointages", "Écart", "Fiche", ""].map(
                (titre, i) => <TableCell key={i}><strong>{titre}</strong></TableCell>
              )}
            </TableRow>
          </TableHead>
          <TableBody>
            {loading && !etat ? (
              <TableRow><TableCell colSpan={8} align="center"><CircularProgress size={24} /></TableCell></TableRow>
            ) : lignes.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} align="center" sx={{ py: 4, color: "text.secondary" }}>
                  Aucun département à contrôler.
                  {peutJoindre && " Choisissez-les avec « Départements à contrôler »."}
                </TableCell>
              </TableRow>
            ) : lignes.map((l) => (
              <TableRow key={l.departement} hover>
                <TableCell>{l.usine_nom}</TableCell>
                <TableCell><strong>{l.nom}</strong></TableCell>
                <TableCell>{l.effectif}</TableCell>
                <TableCell>{l.fiche?.nb_presents ?? "—"}</TableCell>
                <TableCell>{l.pointes ?? "—"}</TableCell>
                <TableCell>
                  {l.ecart === null ? "—" : l.ecart === 0 ? "0" : (
                    <Chip size="small" color="error" label={l.ecart > 0 ? `+${l.ecart}` : l.ecart} />
                  )}
                </TableCell>
                <TableCell>
                  {jointe(l) ? l.fiche.pages.map((p, i) => (
                    <Chip key={p.id} size="small" color="success" variant="outlined" sx={{ mr: 0.5 }}
                      label={l.fiche.pages.length > 1 ? `Voir ${i + 1}` : "Voir"} title={p.nom}
                      onClick={() => ouvrirFichierPrive(presencePhysiqueApi.urlPage(p.id))} />
                  )) : <Chip size="small" color="warning" label="Manquante" />}
                  {l.fiche?.saisi_par && (
                    <Typography variant="caption" color="text.secondary" display="block">par {l.fiche.saisi_par}</Typography>
                  )}
                </TableCell>
                <TableCell align="right">
                  {peutJoindre && (
                    <Button size="small" onClick={() => setLigneOuverte(l)}>{jointe(l) ? "Modifier" : "Joindre"}</Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>

      <Typography variant="caption" color="text.secondary" display="block" mt={1}>
        Écart = présents sur la fiche moins pointages. Un écart positif indique des personnes présentes qui n'ont pas
        pointé (oubli, pointeuse en panne).
      </Typography>

      {ligneOuverte && (
        <FicheDialog ligne={ligneOuverte} date={date} onChange={charger} onClose={() => setLigneOuverte(null)} />
      )}
      {choixDepartements && (
        <DepartementsDialog onSaved={charger} onClose={() => setChoixDepartements(false)} />
      )}
    </Box>
  );
}
