"""Permissions en heure saisies par les RH, lues dans django_hr par HTTP."""
import logging
from datetime import date, time, timedelta, datetime
from typing import Dict, List, Optional, Tuple

from app.services import hr_client

logger = logging.getLogger(__name__)

Permission = Tuple[time, time]
TOLERANCE_RETARD = timedelta(minutes=7)


def permissions_en_heure(date_from: date, date_to: date) -> Dict[Tuple[int, date], List[Permission]]:
    """{(device_user_id, jour): [(début, fin), …]}

    Si django_hr ne répond pas, renvoie {} : les retards sont alors calculés
    sur l'horaire habituel, comme avant, au lieu de bloquer l'indicateur.
    """
    try:
        data = hr_client.call(
            "GET", "/api/internal/permissions-heure/",
            params={"date_from": date_from.isoformat(), "date_to": date_to.isoformat()},
        )
        return {
            (int(uid), date.fromisoformat(jour)): [
                (time.fromisoformat(debut), time.fromisoformat(fin)) for debut, fin in plages
            ]
            for jour, par_employe in data.items()
            for uid, plages in par_employe.items()
        }
    except Exception as exc:
        logger.error("Permissions en heure indisponibles, retards calculés sans elles : %s", exc)
        return {}


def seuil_retard(jour: date, debut_horaire: time, permissions: List[Permission] = ()) -> datetime:
    """Heure à partir de laquelle l'arrivée est un retard : début d'horaire + 7 min.

    Règle des RH (16/12/2026) : si une permission couvre le début de la journée
    (ex. 07:30 – 11:00), l'arrivée n'est jamais un retard, quelle que soit
    l'heure. Le seuil renvoyé est alors le lendemain à minuit.
    """
    debut = datetime.combine(jour, debut_horaire.replace(tzinfo=None))
    for p_debut, p_fin in permissions or ():
        if datetime.combine(jour, p_debut) <= debut + TOLERANCE_RETARD and datetime.combine(jour, p_fin) > debut:
            return datetime.combine(jour + timedelta(days=1), time.min)
    return debut + TOLERANCE_RETARD


def limite_depart(
    jour: date, fin_horaire: time, limite: time, permissions: List[Permission] = (),
) -> Optional[datetime]:
    """Heure avant laquelle le départ est anticipé, si une permission couvre la
    fin de la journée (ex. 14:00 – 16:30). None si aucune ne la couvre.

    La marge habituelle est conservée (départ 16:27 admis pour une fin à 16:30,
    donc 13:57 pour une permission à partir de 14:00).
    """
    limite_dt = datetime.combine(jour, limite.replace(tzinfo=None))
    marge = max(datetime.combine(jour, fin_horaire.replace(tzinfo=None)) - limite_dt, timedelta(0))
    autorisee = None
    for p_debut, p_fin in sorted(permissions or (), reverse=True):
        if datetime.combine(jour, p_fin) >= (autorisee or limite_dt):
            debut = datetime.combine(jour, p_debut) - marge
            autorisee = min(autorisee or limite_dt, debut)
    return autorisee
