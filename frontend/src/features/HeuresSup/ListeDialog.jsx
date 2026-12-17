import React, { useMemo, useState } from "react";
import {
  Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Paper, Table, TableBody,
  TableCell, TableContainer, TableHead, TablePagination, TableRow, TextField, Tooltip, Typography,
} from "@mui/material";
import DeleteIcon from "@mui/icons-material/Delete";
import { FORMATS_ACCEPTES, erreurFichier, messageErreur, ouvrirFichierPrive } from "../../utils/fichierPrive";
import { Champ, Choix } from "./Filtres";
import { isoDate } from "./format";
import { heuresSupApi } from "./heuresSupApi";

const PAR_PAGE = 50;

// Collage depuis Excel : on garde la première colonne ; ailleurs, espace, virgule ou point-virgule séparent
const lireMatricules = (texte) =>
  texte.split(/\r?\n/).flatMap((ligne) => ligne.split("\t")[0].split(/[\s,;]+/)).filter(Boolean);

const cle = (matricule) => matricule.toUpperCase().replace(/^0+(?=\d+$)/, "");

// Une ligne sans horaire propre suit l'horaire de la liste (null)
const lignesInitiales = (liste) =>
  (liste.lignes || []).map((l) => ({
    ...l,
    heure_debut: l.heure_debut === liste.heure_debut ? null : l.heure_debut,
    heure_fin: l.heure_fin === liste.heure_fin ? null : l.heure_fin,
  }));

export default function ListeDialog({ liste, usines, lectureSeule, onClose, onChange }) {
  const [entete, setEntete] = useState({
    date: liste.date || isoDate(new Date()), usine: liste.usine || "",
    heureDebut: liste.heure_debut || "16:30", heureFin: liste.heure_fin || "18:30",
    commentaire: liste.commentaire || "",
  });
  const [lignes, setLignes] = useState(() => lignesInitiales(liste));
  const [pages, setPages] = useState(liste.pages || []);
  const [fichiers, setFichiers] = useState([]);
  const [saisie, setSaisie] = useState("");
  const [departement, setDepartement] = useState("");
  const [section, setSection] = useState("");
  const [page, setPage] = useState(0);
  const [erreur, setErreur] = useState("");
  const [occupe, setOccupe] = useState(false);

  const departements = usines.find((u) => u.id === entete.usine)?.departements || [];
  const sections = departements.find((d) => d.id === departement)?.sections || [];
  const nbErreurs = lignes.filter((l) => l.erreur).length;
  // Les lignes à corriger d'abord
  const triees = useMemo(
    () => lignes.map((l, i) => ({ ...l, i })).sort((a, b) => Boolean(b.erreur) - Boolean(a.erreur)),
    [lignes]
  );
  const pageVisible = Math.min(page, Math.max(0, Math.ceil(lignes.length / PAR_PAGE) - 1));

  const changer = (champ) => (valeur) => {
    setEntete((e) => ({ ...e, [champ]: valeur }));
    if (champ === "usine") {
      setDepartement("");
      setSection("");
    }
  };

  const modifierLigne = (i, champ, valeur) =>
    setLignes((avant) => avant.map((l, n) => (n === i ? { ...l, [champ]: valeur || null } : l)));

  // Complète nom et section, et signale les erreurs. Renvoie les lignes vérifiées.
  const verifier = async (aVerifier) => {
    const reponse = await heuresSupApi.verifier({
      date: entete.date, usine: entete.usine, heure_debut: entete.heureDebut, heure_fin: entete.heureFin,
      autorisation: liste.id || null,
      lignes: aVerifier.map(({ matricule, heure_debut, heure_fin }) => ({ matricule, heure_debut, heure_fin })),
    });
    const verifiees = reponse.map((r, i) => ({
      ...r, heure_debut: aVerifier[i].heure_debut, heure_fin: aVerifier[i].heure_fin,
    }));
    setLignes(verifiees);
    return verifiees;
  };

  const executer = async (action, messageDefaut) => {
    if (!entete.usine) return setErreur("Choisissez d'abord l'usine.");
    setErreur("");
    setOccupe(true);
    try {
      await action();
    } catch (e) {
      setErreur(messageErreur(e, messageDefaut));
    } finally {
      setOccupe(false);
    }
  };

  const ajouter = async (matricules) => {
    const presents = new Set(lignes.map((l) => cle(l.matricule)));
    const nouveaux = matricules.filter((m) => !presents.has(cle(m)) && presents.add(cle(m)));
    if (!nouveaux.length) return setErreur("Aucun nouveau salarié à ajouter.");
    return verifier([...lignes, ...nouveaux.map((matricule) => ({ matricule, heure_debut: null, heure_fin: null }))]);
  };

  const ajouterSaisie = () =>
    executer(async () => {
      await ajouter(lireMatricules(saisie));
      setSaisie("");
    }, "Les matricules n'ont pas pu être vérifiés.");

  const ajouterSection = () =>
    executer(
      async () => ajouter(await heuresSupApi.salaries(section ? { section } : { departement })),
      "Les salariés n'ont pas pu être ajoutés."
    );

  const choisirFichiers = (e) => {
    const choisis = [...e.target.files];
    const probleme = choisis.map(erreurFichier).find(Boolean);
    setErreur(probleme || "");
    setFichiers(probleme ? [] : choisis);
  };

  const retirerPage = async (p) => {
    if (!window.confirm(`Retirer « ${p.nom} » ?`)) return;
    try {
      await heuresSupApi.retirerPage(p.id);
      setPages((avant) => avant.filter((x) => x.id !== p.id));
      onChange();
    } catch (e) {
      setErreur(messageErreur(e, "Le fichier n'a pas pu être retiré."));
    }
  };

  const enregistrer = () => {
    if (!lignes.length) return setErreur("Ajoutez au moins un salarié.");
    if (!pages.length && !fichiers.length) return setErreur("Joignez la fiche d'autorisation signée.");
    return executer(async () => {
      const verifiees = await verifier(lignes);
      const aCorriger = verifiees.filter((l) => l.erreur).length;
      if (aCorriger) {
        setPage(0);
        setErreur(`${aCorriger} ligne(s) à corriger ou à retirer avant d'enregistrer.`);
        return;
      }
      await heuresSupApi.enregistrer(liste.id, {
        ...entete, fichiers,
        lignes: verifiees.map(({ matricule, heure_debut, heure_fin }) => ({ matricule, heure_debut, heure_fin })),
      });
      onChange();
      onClose();
    });
  };

  const titre = lectureSeule ? "Liste d'autorisation HS" : liste.id ? "Modifier la liste" : "Nouvelle liste d'autorisation HS";

  return (
    <Dialog open onClose={occupe ? undefined : onClose} maxWidth="lg" fullWidth>
      <DialogTitle fontWeight={700}>{titre}</DialogTitle>
      <DialogContent dividers>
        <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {erreur && <Alert severity="error">{erreur}</Alert>}

          <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap", pt: 1 }}>
            <Champ type="date" label="Date" value={entete.date} disabled={lectureSeule}
              onChange={(e) => changer("date")(e.target.value)} />
            <Choix label="Usine" value={entete.usine} onChange={changer("usine")} disabled={lectureSeule}
              options={usines.map((u) => [u.id, u.nom])} />
            <Champ type="time" label="HS de" value={entete.heureDebut} disabled={lectureSeule}
              onChange={(e) => changer("heureDebut")(e.target.value)} />
            <Champ type="time" label="à" value={entete.heureFin} disabled={lectureSeule}
              onChange={(e) => changer("heureFin")(e.target.value)} />
            <Champ label="Commentaire" value={entete.commentaire} disabled={lectureSeule} sx={{ flex: 1, minWidth: 200 }}
              onChange={(e) => changer("commentaire")(e.target.value)} inputProps={{ maxLength: 1000 }} />
          </Box>

          <Box>
            <Typography variant="body2" fontWeight={600} mb={0.5}>Fiche d'autorisation signée *</Typography>
            {pages.map((p) => (
              <Box key={p.id} sx={{ display: "flex", alignItems: "center" }}>
                <Button size="small" sx={{ textTransform: "none" }}
                  onClick={() => ouvrirFichierPrive(heuresSupApi.urlPage(p.id))}>
                  {p.nom}
                </Button>
                {!lectureSeule && (
                  <Tooltip title="Retirer ce fichier">
                    <IconButton size="small" color="error" aria-label={`Retirer ${p.nom}`} onClick={() => retirerPage(p)}>
                      <DeleteIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                )}
              </Box>
            ))}
            {!lectureSeule && (
              <>
                <input type="file" multiple accept={FORMATS_ACCEPTES} onChange={choisirFichiers}
                  aria-label="Fiche d'autorisation signée" />
                <Typography variant="caption" color="text.secondary" display="block">
                  Un ou plusieurs fichiers PDF, JPG ou PNG, 10 Mo maximum chacun et 20 Mo au total par envoi.
                </Typography>
              </>
            )}
          </Box>

          {!lectureSeule && (
            <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" }, gap: 2 }}>
              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="body2" fontWeight={600} mb={1}>Ajouter des matricules</Typography>
                <TextField
                  fullWidth multiline minRows={2} maxRows={5} size="small" value={saisie}
                  onChange={(e) => setSaisie(e.target.value)}
                  placeholder="Tapez les matricules, ou collez une colonne Excel"
                />
                <Button size="small" variant="outlined" sx={{ mt: 1 }} disabled={occupe || !saisie.trim()}
                  onClick={ajouterSaisie}>
                  Ajouter
                </Button>
              </Paper>
              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="body2" fontWeight={600} mb={2}>Ajouter tout un département ou une section</Typography>
                <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
                  <Choix label="Département" value={departement} disabled={!entete.usine} vide="Choisir"
                    onChange={(v) => { setDepartement(v); setSection(""); }}
                    options={departements.map((d) => [d.id, d.nom])} />
                  <Choix label="Section" value={section} disabled={!departement} vide="Toutes" onChange={setSection}
                    options={sections.map((s) => [s.id, s.nom])} />
                </Box>
                <Button size="small" variant="outlined" sx={{ mt: 1 }} disabled={occupe || !departement}
                  onClick={ajouterSection}>
                  Ajouter
                </Button>
              </Paper>
            </Box>
          )}

          <Box sx={{ display: "flex", alignItems: "center", gap: 2 }}>
            <Typography fontWeight={600}>{lignes.length} salarié(s)</Typography>
            {nbErreurs > 0 && (
              <>
                <Typography color="error">{nbErreurs} à corriger</Typography>
                <Button size="small" color="error" onClick={() => setLignes((l) => l.filter((x) => !x.erreur))}>
                  Retirer ces lignes
                </Button>
              </>
            )}
          </Box>

          {lignes.length > 0 && (
            <TableContainer component={Paper} variant="outlined">
              <Table size="small">
                <TableHead>
                  <TableRow sx={{ backgroundColor: "#f5f5f5" }}>
                    {["Matricule", "Nom", "Département / section", "De", "À", ""].map((t, i) => (
                      <TableCell key={i}><strong>{t}</strong></TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {triees.slice(pageVisible * PAR_PAGE, (pageVisible + 1) * PAR_PAGE).map((l) => (
                    <TableRow key={l.i} sx={l.erreur ? { backgroundColor: "#fdecea" } : undefined}>
                      <TableCell>{l.matricule}</TableCell>
                      <TableCell>
                        {l.nom}
                        {(l.erreur || l.avertissement) && (
                          <Typography variant="caption" display="block" color={l.erreur ? "error" : "warning.main"}>
                            {l.erreur || l.avertissement}
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell>{[l.departement, l.section].filter(Boolean).join(" / ")}</TableCell>
                      {[["heure_debut", entete.heureDebut], ["heure_fin", entete.heureFin]].map(([champ, defaut]) => (
                        <TableCell key={champ}>
                          <input type="time" value={l[champ] ?? defaut} disabled={lectureSeule}
                            aria-label={`${champ === "heure_debut" ? "Début" : "Fin"} des HS de ${l.nom || l.matricule}`}
                            onChange={(e) => modifierLigne(l.i, champ, e.target.value)} />
                        </TableCell>
                      ))}
                      <TableCell align="right">
                        {!lectureSeule && (
                          <IconButton size="small" color="error" aria-label={`Retirer ${l.nom || l.matricule}`}
                            onClick={() => setLignes((avant) => avant.filter((_, n) => n !== l.i))}>
                            <DeleteIcon fontSize="small" />
                          </IconButton>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {lignes.length > PAR_PAGE && (
                <TablePagination component="div" count={lignes.length} page={pageVisible} rowsPerPage={PAR_PAGE}
                  rowsPerPageOptions={[PAR_PAGE]} onPageChange={(_, p) => setPage(p)}
                  labelDisplayedRows={({ from, to, count }) => `${from}–${to} sur ${count}`} />
              )}
            </TableContainer>
          )}
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={occupe}>Fermer</Button>
        {!lectureSeule && (
          <Button variant="contained" onClick={enregistrer} disabled={occupe}>
            {occupe ? "Patientez..." : "Enregistrer"}
          </Button>
        )}
      </DialogActions>
    </Dialog>
  );
}
