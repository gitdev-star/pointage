import React, { useState } from "react";
import {
  Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, TextField, Tooltip, Typography,
} from "@mui/material";
import DeleteIcon from "@mui/icons-material/Delete";
import { FORMATS_ACCEPTES, erreurFichier, messageErreur, ouvrirFichierPrive } from "../../utils/fichierPrive";
import { presencePhysiqueApi } from "./presencePhysiqueApi";

// Fiche signée d'un département : scans et nombre de présents relevé dessus
export default function FicheDialog({ ligne, date, onClose, onChange }) {
  const [nbPresents, setNbPresents] = useState(ligne.fiche?.nb_presents ?? "");
  const [commentaire, setCommentaire] = useState(ligne.fiche?.commentaire ?? "");
  const [pages, setPages] = useState(ligne.fiche?.pages ?? []);
  const [fichiers, setFichiers] = useState([]);
  const [erreur, setErreur] = useState("");
  const [saving, setSaving] = useState(false);

  const choisir = (e) => {
    const choisis = [...e.target.files];
    const probleme = choisis.map(erreurFichier).find(Boolean);
    setErreur(probleme || "");
    setFichiers(probleme ? [] : choisis);
  };

  const enregistrer = async () => {
    if (!/^\d+$/.test(String(nbPresents))) return setErreur("Saisissez le nombre de présents de la fiche.");
    if (!pages.length && !fichiers.length) return setErreur("Joignez le scan de la fiche.");
    setSaving(true);
    try {
      await presencePhysiqueApi.enregistrer({
        departement: ligne.departement, date, nbPresents, commentaire, fichiers,
      });
      await onChange();
      onClose();
    } catch (error) {
      setErreur(messageErreur(error));
      setSaving(false);
    }
  };

  const retirer = async (page) => {
    if (!window.confirm(`Retirer « ${page.nom} » ?`)) return;
    try {
      await presencePhysiqueApi.retirerPage(page.id);
      setPages((avant) => avant.filter((p) => p.id !== page.id));
      onChange();
    } catch (error) {
      setErreur(messageErreur(error, "Le fichier n'a pas pu être retiré."));
    }
  };

  return (
    <Dialog open onClose={saving ? undefined : onClose} maxWidth="sm" fullWidth>
      <DialogTitle fontWeight={700}>
        Fiche de présence : {ligne.usine_nom} / {ligne.nom}
        <Typography variant="body2" color="text.secondary">{date.split("-").reverse().join("/")}</Typography>
      </DialogTitle>
      <DialogContent dividers>
        <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {erreur && <Alert severity="error">{erreur}</Alert>}

          <TextField
            size="small" type="number" label="Nombre de présents sur la fiche *" value={nbPresents}
            onChange={(e) => setNbPresents(e.target.value)} inputProps={{ min: 0, step: 1 }}
            helperText={`Effectif actif du département : ${ligne.effectif}`}
          />

          <Box>
            <Typography variant="body2" fontWeight={600} mb={0.5}>Scan de la fiche signée *</Typography>
            {pages.map((p) => (
              <Box key={p.id} sx={{ display: "flex", alignItems: "center" }}>
                <Button size="small" onClick={() => ouvrirFichierPrive(presencePhysiqueApi.urlPage(p.id))}
                  sx={{ textTransform: "none" }}>
                  {p.nom}
                </Button>
                <Tooltip title="Retirer ce fichier">
                  <IconButton size="small" color="error" aria-label={`Retirer ${p.nom}`} onClick={() => retirer(p)}>
                    <DeleteIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
              </Box>
            ))}
            <input type="file" multiple accept={FORMATS_ACCEPTES} onChange={choisir} aria-label="Scan de la fiche" />
            <Typography variant="caption" color="text.secondary" display="block" mt={0.5}>
              Un ou plusieurs fichiers PDF, JPG ou PNG, 10 Mo maximum chacun et 20 Mo au total par envoi.
            </Typography>
          </Box>

          <TextField
            size="small" multiline rows={2} label="Commentaire" value={commentaire}
            onChange={(e) => setCommentaire(e.target.value)} inputProps={{ maxLength: 1000 }}
          />
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>Fermer</Button>
        <Button variant="contained" onClick={enregistrer} disabled={saving}>
          {saving ? "Envoi..." : "Enregistrer"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
