import React, { useEffect, useState } from "react";
import {
  Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Typography,
} from "@mui/material";
import { messageErreur } from "../../utils/fichierPrive";
import { frDate } from "./format";
import { heuresSupApi } from "./heuresSupApi";

const LIBELLES = {
  date: "Date", factory: "Usine", heure_debut: "Heure de début", heure_fin: "Heure de fin",
  commentaire: "Commentaire", salaries: "Nombre de salariés", salaries_ajoutes: "Salariés ajoutés",
  salaries_retires: "Salariés retirés", horaires: "Horaires modifiés", fichiers_ajoutes: "Fiche ajoutée",
  fichier_retire: "Fiche retirée",
};

const texte = ({ old: avant, new: apres }) =>
  avant !== null && apres !== null ? `${avant || "(vide)"} → ${apres || "(vide)"}` : String(apres ?? avant);

export default function HistoriqueDialog({ liste, onClose }) {
  const [traces, setTraces] = useState(null);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    heuresSupApi.historique(liste.id).then(setTraces).catch((e) => {
      setTraces([]);
      setErreur(messageErreur(e, "Erreur de chargement."));
    });
  }, [liste.id]);

  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle fontWeight={700}>Historique : {liste.usine_nom}, {frDate(liste.date)}</DialogTitle>
      <DialogContent dividers>
        {erreur && <Alert severity="error">{erreur}</Alert>}
        {!traces ? <CircularProgress size={24} /> : traces.map((t) => (
          <Box key={t.id} sx={{ mb: 2 }}>
            <Typography fontWeight={600}>
              {t.action} par {t.auteur || "—"}, le {new Date(t.date).toLocaleString("fr-FR")}
            </Typography>
            {Object.entries(t.changements).map(([champ, valeur]) => (
              <Typography key={champ} variant="body2" sx={{ wordBreak: "break-word" }}>
                {LIBELLES[champ] || champ} : {texte(valeur)}
              </Typography>
            ))}
          </Box>
        ))}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Fermer</Button></DialogActions>
    </Dialog>
  );
}
