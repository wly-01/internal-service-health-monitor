from django.db.models import ProtectedError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import DailyHealthStat, Environment, HealthCheck, Service, Team
from .probes import check_service
from .serializers import (
    DailyHealthStatSerializer,
    EnvironmentSerializer,
    HealthCheckSerializer,
    ServiceSerializer,
    TeamSerializer,
)


class RegistryViewSet(viewsets.ModelViewSet):
    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response({"detail": "此记录仍被服务引用。"}, status=status.HTTP_409_CONFLICT)


class EnvironmentViewSet(RegistryViewSet):
    queryset = Environment.objects.all()
    serializer_class = EnvironmentSerializer


class TeamViewSet(RegistryViewSet):
    queryset = Team.objects.all()
    serializer_class = TeamSerializer


class ServiceViewSet(viewsets.ModelViewSet):
    queryset = Service.objects.all()
    serializer_class = ServiceSerializer

    @action(detail=True, methods=["post"], serializer_class=HealthCheckSerializer)
    def check(self, request, pk=None):
        result = check_service(self.get_object())
        return Response(self.get_serializer(result).data, status=status.HTTP_201_CREATED)


class HealthCheckViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = HealthCheck.objects.all()
    serializer_class = HealthCheckSerializer


class DailyHealthStatViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = DailyHealthStat.objects.all()
    serializer_class = DailyHealthStatSerializer
