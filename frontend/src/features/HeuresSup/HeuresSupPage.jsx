import React, { useEffect, useState } from "react";
import { Alert, Box, Tab, Tabs, Typography } from "@mui/material";
import { useHRAuth } from "../../contexts/HRAuthContext";
import { messageErreur } from "../../utils/fichierPrive";
import ListesTab from "./ListesTab";
import SuiviTab from "./SuiviTab";
import { heuresSupApi } from "./heuresSupApi";

export default function HeuresSupPage() {
  const { can } = useHRAuth();
  const [onglet, setOnglet] = useState(0);
  const [usines, setUsines] = useState([]);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    heuresSupApi.referentiel().then(setUsines).catch((e) => setErreur(messageErreur(e, "Erreur de chargement.")));
  }, []);

  return (
    <Box sx={{ p: 3 }}>
      <Typography variant="h5" fontWeight={700}>Autorisations HS</Typography>
      <Typography variant="body2" color="text.secondary" mb={2}>
        Salariés autorisés à faire des heures supplémentaires, comparés aux pointages. Les cadres ne sont pas concernés.
      </Typography>
      {erreur && <Alert severity="error" sx={{ mb: 2 }}>{erreur}</Alert>}

      <Tabs value={onglet} onChange={(_, v) => setOnglet(v)} sx={{ mb: 2 }}>
        <Tab label="Listes d'autorisation" />
        <Tab label="Suivi" />
      </Tabs>

      {onglet === 0
        ? <ListesTab usines={usines} peutSaisir={can("heures_sup_write")} />
        : <SuiviTab usines={usines} peutSaisir={can("heures_sup_write")} />}
    </Box>
  );
}
