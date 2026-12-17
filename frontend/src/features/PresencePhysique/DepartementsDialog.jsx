import React, { useEffect, useState } from "react";
import {
  Alert, Box, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
  FormControlLabel, Typography,
} from "@mui/material";
import { messageErreur } from "../../utils/fichierPrive";
import { presencePhysiqueApi } from "./presencePhysiqueApi";

// Choix des départements qui doivent rendre une fiche chaque jour
export default function DepartementsDialog({ onClose, onSaved }) {
  const [departements, setDepartements] = useState(null);
  const [choisis, setChoisis] = useState(new Set());
  const [erreur, setErreur] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    presencePhysiqueApi
      .departements()
      .then((liste) => {
        setDepartements(liste);
        setChoisis(new Set(liste.filter((d) => d.suivi).map((d) => d.id)));
      })
      .catch((e) => {
        setDepartements([]);
        setErreur(messageErreur(e, "Erreur de chargement."));
      });
  }, []);

  const basculer = (id) =>
    setChoisis((avant) => {
      const suite = new Set(avant);
      if (!suite.delete(id)) suite.add(id);
      return suite;
    });

  const enregistrer = async () => {
    setSaving(true);
    try {
      await presencePhysiqueApi.choisirDepartements([...choisis]);
      await onSaved();
      onClose();
    } catch (e) {
      setErreur(messageErreur(e));
      setSaving(false);
    }
  };

  const usines = [...new Set((departements || []).map((d) => d.usine_nom))];

  return (
    <Dialog open onClose={saving ? undefined : onClose} maxWidth="md" fullWidth>
      <DialogTitle fontWeight={700}>Départements à contrôler</DialogTitle>
      <DialogContent dividers>
        <Typography variant="body2" color="text.secondary" mb={2}>
          Cochez les départements qui doivent rendre une fiche chaque jour. Laissez les bureaux administratifs décochés.
        </Typography>
        {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}
        {!departements ? (
          <CircularProgress size={24} />
        ) : (
          <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "repeat(3, 1fr)" }, gap: 2 }}>
            {usines.map((usine) => (
              <Box key={usine}>
                <Typography fontWeight={700}>{usine}</Typography>
                {departements.filter((d) => d.usine_nom === usine).map((d) => (
                  <FormControlLabel
                    key={d.id} sx={{ display: "flex" }} label={`${d.nom} (${d.effectif})`}
                    control={<Checkbox size="small" checked={choisis.has(d.id)} onChange={() => basculer(d.id)} />}
                  />
                ))}
              </Box>
            ))}
          </Box>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>Annuler</Button>
        <Button variant="contained" onClick={enregistrer} disabled={saving || !departements?.length}>
          {saving ? "Enregistrement..." : `Enregistrer (${choisis.size})`}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
