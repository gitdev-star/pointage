from django.contrib import admin
from django.http import JsonResponse
from django.urls import path, include
from employees.internal_views import (
    ClassificationsView,
    EmployeeIdsByClassificationView,
    PermissionsEnHeureView,
    ResolveSchedulesView,
)
from django.conf import settings
from django.conf.urls.static import static
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

def health_check(request):
    return JsonResponse({"status": "healthy"})

urlpatterns = [
    path("health/", health_check),
    path("admin/", admin.site.urls),
    path("api/token/",         TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(),   name="token_refresh"),
    path("api/accounts/",  include("accounts.urls")),
    path("api/internal/schedules/resolve/", ResolveSchedulesView.as_view()),
    path("api/internal/permissions-heure/", PermissionsEnHeureView.as_view()),
    path("api/internal/employee-ids/", EmployeeIdsByClassificationView.as_view()),
    path("api/internal/classifications/", ClassificationsView.as_view()),
    path("api/employees/", include("employees.urls")),
    path("api/leaves/",    include("leaves.urls")),
    path("api/events/",    include("events.urls")),
    path("api/payroll/",   include("payroll.urls")),
    path("api/sanctions/", include("sanctions.urls")),
    path("api/hr-events/", include("hr_events.urls")),
    path("api/reports/",   include("reports.urls")),
    path("api/alerts/",    include("alerts.urls")),
    path("api/documents/", include("documents.urls")),
    path("api/audit/", include("audit_log.urls")),
    path( "api/recruitment/", include("recruitment.urls")),
    path("api/presence-physique/", include("presence_physique.urls")),
    path("api/heures-sup/", include("heures_sup.urls")),
    # Lu par l'application Transport (clé de service, lecture seule)
    path("api/transport/", include("transport_lecture.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
