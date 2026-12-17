import React from "react";
import { FormControl, InputLabel, MenuItem, Select, TextField } from "@mui/material";

export function Choix({ label, value, onChange, options, vide, largeur = 160, disabled }) {
  return (
    <FormControl size="small" sx={{ minWidth: largeur }} disabled={disabled}>
      <InputLabel shrink>{label}</InputLabel>
      <Select label={label} notched displayEmpty value={value} onChange={(e) => onChange(e.target.value)}>
        {vide !== undefined && <MenuItem value="">{vide}</MenuItem>}
        {options.map(([valeur, texte]) => <MenuItem key={valeur} value={valeur}>{texte}</MenuItem>)}
      </Select>
    </FormControl>
  );
}

export function Champ(props) {
  return <TextField size="small" InputLabelProps={{ shrink: true }} {...props} />;
}

// Noms de départements d'une usine, ou de toutes ; le même nom existe dans plusieurs usines
export const nomsDepartements = (usines, usineId) =>
  [...new Set(
    usines.filter((u) => !usineId || u.id === usineId).flatMap((u) => u.departements.map((d) => d.nom))
  )].sort().map((nom) => [nom, nom]);
