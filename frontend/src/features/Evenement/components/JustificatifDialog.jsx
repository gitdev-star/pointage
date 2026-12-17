import React, { useEffect, useState } from "react";
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from "@mui/material";
import { FORMATS_ACCEPTES, erreurFichier, messageErreur } from "../../../utils/fichierPrive";

// Ajout (ou remplacement) du justificatif d'un événement déjà enregistré
export default function JustificatifDialog({ evenement, onClose, onSave }) {
  const [fichier, setFichier] = useState(null);
  const [erreur, setErreur] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setFichier(null);
    setErreur("");
  }, [evenement]);

  if (!evenement) return null;

  const choisir = (e) => {
    const choisi = e.target.files?.[0] || null;
    const probleme = choisi && erreurFichier(choisi);
    setErreur(probleme || "");
    setFichier(probleme ? null : choisi);
  };

  const enregistrer = async () => {
    setSaving(true);
    try {
      await onSave(evenement.id, { document: fichier });
    } catch (error) {
      setErreur(messageErreur(error));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onClose={saving ? undefined : onClose} maxWidth="xs" fullWidth>
      <DialogTitle fontWeight={700}>
        {evenement.justificatif_joint ? "Remplacer le justificatif" : "Joindre le justificatif"}
      </DialogTitle>
      <DialogContent dividers>
        <Typography fontWeight={600}>{evenement.employee_name}</Typography>
        <Typography variant="body2" color="text.secondary" mb={2}>
          {evenement.leave_type_name} du {evenement.start_date.split("-").reverse().join("/")}
        </Typography>
        {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}
        <input type="file" accept={FORMATS_ACCEPTES} onChange={choisir} aria-label="Justificatif" />
        <Typography variant="caption" color="text.secondary" display="block" mt={1}>
          PDF, JPG ou PNG, 10 Mo maximum.
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>Annuler</Button>
        <Button variant="contained" onClick={enregistrer} disabled={saving || !fichier}>
          {saving ? "Envoi..." : "Joindre"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
