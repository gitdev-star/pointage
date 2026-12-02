from django.urls import path

from .views import ChauffeursView, EmployesView

urlpatterns = [
    path("chauffeurs/", ChauffeursView.as_view(), name="transport-chauffeurs"),
    path("employes/", EmployesView.as_view(), name="transport-employes"),
]
