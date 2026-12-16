"""Permissions en heure : seuil de retard et repli si django_hr ne répond pas."""
from datetime import date, datetime, time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services.analysis_service import _analyze_day, _default_rules
from app.services.hr_event_repo import permissions_en_heure, seuil_retard

JOUR = date(2026, 12, 15)
DEBUT = time(7, 30)
JUSQU_A_11H = [(time(7, 30), time(11, 0))]


HABITUEL = datetime(2026, 12, 15, 7, 37)
JAMAIS = datetime(2026, 12, 16, 0, 0)


@pytest.mark.parametrize("permissions, attendu", [
    ([], HABITUEL),
    (JUSQU_A_11H, JAMAIS),                                  # permission d'arrivée tardive
    ([(time(14, 0), time(15, 0))], HABITUEL),               # permission l'après-midi
    ([(time(14, 0), time(15, 0))] + JUSQU_A_11H, JAMAIS),   # les deux
    ([(time(6, 0), time(7, 0))], HABITUEL),                 # finit avant l'horaire
])
def test_seuil_retard(permissions, attendu):
    assert seuil_retard(JOUR, DEBUT, permissions) == attendu


def _jour(heure_arrivee, depart=time(18, 0)):
    return SimpleNamespace(
        date=JOUR, punch_count=2,
        first_punch=datetime.combine(JOUR, heure_arrivee),
        last_punch=datetime.combine(JOUR, depart),
    )


@pytest.mark.parametrize("arrivee, permissions, en_retard", [
    (time(10, 50), JUSQU_A_11H, False),
    (time(11, 20), JUSQU_A_11H, False),                     # après l'heure prévue : pas un retard
    (time(15, 0), JUSQU_A_11H, False),
    (time(9, 0), [(time(14, 0), time(16, 30))], True),      # permission l'après-midi seulement
    (time(10, 50), [], True),
])
def test_analyse_jour(arrivee, permissions, en_retard):
    assert _analyze_day(_jour(arrivee), _default_rules(), permissions).is_late is en_retard


APRES_14H = [(time(14, 0), time(16, 30))]


@pytest.mark.parametrize("arrivee, depart, permissions, anticipe", [
    (time(7, 30), time(14, 5), [], True),                # sans permission
    (time(7, 30), time(14, 5), APRES_14H, False),        # départ autorisé à 14h
    (time(7, 30), time(13, 30), APRES_14H, True),        # parti avant la permission
    (time(8, 10), time(14, 5), APRES_14H, False),        # retard le matin, sortie autorisée
    (time(7, 30), time(14, 5), [(time(14, 0), time(15, 0))], True),  # devait revenir à 15h
    (time(7, 30), time(13, 5), [(time(13, 0), time(14, 0))] + APRES_14H, False),  # à la suite
    (time(10, 50), time(16, 30), JUSQU_A_11H, False),    # arrivée autorisée : pas de décalage
    (time(10, 50), time(16, 30), [], True),              # règle habituelle conservée
])
def test_depart_anticipe(arrivee, depart, permissions, anticipe):
    jour = _analyze_day(_jour(arrivee, depart), _default_rules(), permissions)
    assert jour.is_early_leave is anticipe


def test_permission_ne_change_pas_les_heures():
    sans = _analyze_day(_jour(time(10, 50)), _default_rules())
    avec = _analyze_day(_jour(time(10, 50)), _default_rules(), JUSQU_A_11H)
    assert (sans.hours_worked, sans.overtime_hours) == (avec.hours_worked, avec.overtime_hours)


def test_lecture_des_permissions():
    reponse = {"2026-12-15": {"79": [["07:30", "11:00"]]}}
    with patch("app.services.hr_event_repo.hr_client.call", return_value=reponse):
        assert permissions_en_heure(JOUR, JOUR) == {(79, JOUR): JUSQU_A_11H}


def test_django_hr_indisponible():
    with patch("app.services.hr_event_repo.hr_client.call", side_effect=OSError("hors service")):
        assert permissions_en_heure(JOUR, JOUR) == {}
