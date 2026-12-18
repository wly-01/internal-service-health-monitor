from django.contrib.auth.views import LogoutView
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from inspection import views
from inspection.workbench import WorkbenchLoginView, workbench

router = DefaultRouter()
router.register("environments", views.EnvironmentViewSet)
router.register("teams", views.TeamViewSet)
router.register("services", views.ServiceViewSet)
router.register("checks", views.HealthCheckViewSet)
router.register("daily-stats", views.DailyHealthStatViewSet)

urlpatterns = [
    path("", workbench, name="workbench"),
    path("login/", WorkbenchLoginView.as_view(), name="workbench-login"),
    path("logout/", LogoutView.as_view(next_page="workbench-login"), name="workbench-logout"),
    path("api/", include(router.urls)),
    path("api-auth/", include("rest_framework.urls")),
]
