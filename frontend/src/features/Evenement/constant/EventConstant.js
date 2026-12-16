// « Permission en heure » : PM à l'origine, PH dans la base de production
export const CODES_PERMISSION_HEURE = ["PM", "PH"];
// Permissions à saisir la veille (en heure ou en jour)
export const CODES_PERMISSION = [...CODES_PERMISSION_HEURE, "P", "PEJ"];

export const EMPTY_FORM = {
  employee: "",
  leave_type: "",
  start_date: "",
  end_date: "",
  days_requested: "",
  reason: "",
};