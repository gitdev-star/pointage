import React, { useEffect, useState } from "react";
import {
  Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField, Typography,
} from "@mui/material";

// Correction des heures d'une permission, ex. l'heure de retour réelle
export default function HeuresPermissionDialog({ permission, onClose, onSave }) {
  const [debut, setDebut] = useState("");
  const [fin, setFin] = useState("");
  const [erreur, setErreur] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDebut(permission?.start_time?.slice(0, 5) || "");
    setFin(permission?.end_time?.slice(0, 5) || "");
    setErreur("");
  }, [permission]);

  if (!permission) return null;

  const enregistrer = async () => {
    if (!debut || !fin) return setErreur("Les deux heures sont requises.");
    if (fin <= debut) return setErreur("L’heure de retour doit être après l’heure de début.");
    setSaving(true);
    try {
      await onSave(permission.id, { start_time: debut, end_time: fin });
    } catch (error) {
      const data = error.response?.data;
      setErreur(
        data?.end_time?.[0] || data?.start_time?.[0] || data?.detail || "Erreur pendant l’enregistrement."
      );
    } finally {
      setSaving(false);
    }
  };

  const champ = { type: "time", size: "small", fullWidth: true, InputLabelProps: { shrink: true } };

  return (
    <Dialog open onClose={saving ? undefined : onClose} maxWidth="xs" fullWidth>
      <DialogTitle fontWeight={700}>Modifier les heures</DialogTitle>
      <DialogContent dividers>
        <Typography fontWeight={600}>{permission.employee_name}</Typography>
        <Typography variant="body2" color="text.secondary" mb={2}>
          {permission.leave_type_name} du {permission.start_date.split("-").reverse().join("/")}
        </Typography>
        {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}
        <Box sx={{ display: "flex", gap: 2 }}>
          <TextField {...champ} label="Heure de début" value={debut} onChange={(e) => setDebut(e.target.value)} />
          <TextField {...champ} label="Heure de retour" value={fin} onChange={(e) => setFin(e.target.value)} />
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>Annuler</Button>
        <Button variant="contained" onClick={enregistrer} disabled={saving}>
          {saving ? "Enregistrement..." : "Enregistrer"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
