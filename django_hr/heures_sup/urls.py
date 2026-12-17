from django.urls import path

from .views import (
    AutorisationsView, AutorisationView, ExportView, HistoriqueView, PageView, ReferentielView, ReglagesView,
    SalariesView, SuiviView, VerifierView,
)

urlpatterns = [
    path("referentiel/", ReferentielView.as_view()),
    path("salaries/", SalariesView.as_view()),
    path("verifier/", VerifierView.as_view()),
    path("autorisations/", AutorisationsView.as_view()),
    path("autorisations/<int:pk>/", AutorisationView.as_view()),
    path("autorisations/<int:pk>/historique/", HistoriqueView.as_view()),
    path("pages/<int:pk>/", PageView.as_view()),
    path("reglages/", ReglagesView.as_view()),
    path("suivi/", SuiviView.as_view()),
    path("export/", ExportView.as_view()),
]
