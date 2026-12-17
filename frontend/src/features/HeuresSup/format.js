const deux = (n) => String(n).padStart(2, "0");

export const isoDate = (d) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;

export const decaler = (jours) => {
  const d = new Date();
  d.setDate(d.getDate() + jours);
  return isoDate(d);
};

export const frDate = (iso) => iso.split("-").reverse().join("/");

// Minutes → « 2 h 05 », avec le signe pour un écart
export const duree = (minutes, signe = false) => {
  if (minutes === null || minutes === undefined) return "—";
  const abs = Math.abs(minutes);
  const prefixe = minutes < 0 ? "−" : signe && minutes > 0 ? "+" : "";
  return `${prefixe}${Math.floor(abs / 60)} h ${deux(abs % 60)}`;
};
