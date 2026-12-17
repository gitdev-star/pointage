import React, { useState } from "react";
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from "@mui/material";
import { messageErreur } from "../../utils/fichierPrive";
import { Champ } from "./Filtres";
import { heuresSupApi } from "./heuresSupApi";

const MIN = 1;
const MAX = 240;

export default function MargeDialog({ marge, onClose, onChange }) {
  const [valeur, setValeur] = useState(String(marge));
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const minutes = Number(valeur);
  const valide = Number.isInteger(minutes) && minutes >= MIN && minutes <= MAX;

  const enregistrer = async () => {
    setEnvoi(true);
    setErreur("");
    try {
      await heuresSupApi.changerMarge(minutes);
      onChange();
    } catch (e) {
      setErreur(messageErreur(e, "La marge n'a pas pu être enregistrée."));
      setEnvoi(false);
    }
  };

  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle fontWeight={700}>Marge d'alerte</DialogTitle>
      <DialogContent dividers>
        {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}
        <Typography variant="body2" mb={2}>
          Un écart est signalé à partir de ce nombre de minutes entre les HS autorisées et les HS pointées. Le réglage
          vaut pour toutes les usines et toutes les dates, y compris les jours passés.
        </Typography>
        <Champ type="number" label="Minutes" value={valeur} onChange={(e) => setValeur(e.target.value)}
          error={!valide} helperText={`Entre ${MIN} et ${MAX}`} inputProps={{ min: MIN, max: MAX }} autoFocus />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Annuler</Button>
        <Button variant="contained" disabled={!valide || envoi || minutes === marge} onClick={enregistrer}>
          Enregistrer
        </Button>
      </DialogActions>
    </Dialog>
  );
}
