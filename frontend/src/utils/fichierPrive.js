import hrClient from "../api/hrClient";

export const FORMATS_ACCEPTES = ".pdf,.jpg,.jpeg,.png";
const TAILLE_MAX = 10 * 1024 * 1024;

// Message d'erreur, ou null si le fichier convient (le serveur vérifie aussi)
export function erreurFichier(fichier) {
  if (!/\.(pdf|jpe?g|png)$/i.test(fichier.name)) return `${fichier.name} : formats autorisés PDF, JPG ou PNG.`;
  if (fichier.size > TAILLE_MAX) return `${fichier.name} dépasse 10 Mo.`;
  return null;
}

// Ouvre un fichier protégé : il faut le jeton de connexion, un lien simple ne suffit pas
export async function ouvrirFichierPrive(url) {
  const onglet = window.open("", "_blank"); // avant l'appel, sinon le navigateur bloque l'onglet
  try {
    const { data } = await hrClient.get(url, { responseType: "blob" });
    const lien = URL.createObjectURL(data);
    if (onglet) onglet.location = lien;
    else window.location.assign(lien);
    setTimeout(() => URL.revokeObjectURL(lien), 60000);
  } catch {
    onglet?.close();
    alert("Le fichier n'a pas pu être ouvert.");
  }
}

// Premier message utile d'une erreur de l'API
export function messageErreur(error, defaut = "Erreur pendant l’enregistrement.") {
  const chercher = (v) =>
    typeof v === "string" ? v : v && typeof v === "object" ? Object.values(v).map(chercher).find(Boolean) : null;
  const data = error.response?.data;
  return (data && !(data instanceof Blob) && typeof data === "object" && chercher(data)) || defaut;
}
