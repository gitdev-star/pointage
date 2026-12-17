from django.urls import path

from .views import DepartementsView, FicheView, JourView, PageView

urlpatterns = [
    path("jour/", JourView.as_view()),
    path("fiches/", FicheView.as_view()),
    path("pages/<int:pk>/", PageView.as_view()),
    path("departements/", DepartementsView.as_view()),
]
