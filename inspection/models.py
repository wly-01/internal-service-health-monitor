from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from .tokens import generate_encrypted_token


class Environment(models.Model):
    class Code(models.TextChoices):
        DEV = "dev", "开发"
        TEST = "test", "测试"
        PROD = "prod", "生产"

    code = models.CharField(max_length=4, choices=Code.choices, unique=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class Team(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Service(models.Model):
    name = models.CharField(max_length=150)
    environment = models.ForeignKey(Environment, on_delete=models.PROTECT)
    team = models.ForeignKey(Team, on_delete=models.PROTECT)
    base_url = models.URLField(max_length=255)
    health_path = models.CharField(max_length=255, default="/health")
    encrypted_token = models.TextField(default=generate_encrypted_token, editable=False)
    token_rotated_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["environment", "name"], name="service_name_unique_per_environment"
            ),
        ]

    def __str__(self):
        return self.name


class HealthCheck(models.Model):
    class Outcome(models.TextChoices):
        SUCCESS = "success", "成功"
        HTTP_ERROR = "http_error", "HTTP 状态异常"
        TIMEOUT = "timeout", "超时"
        CONNECTION_ERROR = "connection_error", "连接失败"

    service = models.ForeignKey(Service, related_name="checks", on_delete=models.CASCADE)
    checked_at = models.DateTimeField(default=timezone.now)
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    status_code = models.PositiveSmallIntegerField(null=True)
    duration_ms = models.PositiveIntegerField()

    class Meta:
        ordering = ["-checked_at", "-id"]
        indexes = [models.Index(fields=["checked_at", "service"], name="checks_time_service_idx")]


class DailyHealthStat(models.Model):
    service = models.ForeignKey(Service, related_name="daily_stats", on_delete=models.CASCADE)
    report_date = models.DateField()
    environment_code = models.CharField(max_length=4)
    team_name = models.CharField(max_length=100)
    successful_checks = models.PositiveIntegerField()
    total_checks = models.PositiveIntegerField()
    health_rate = models.DecimalField(max_digits=7, decimal_places=6, null=True)

    class Meta:
        ordering = ["-report_date", "environment_code", "team_name", "service_id"]
        constraints = [
            models.UniqueConstraint(fields=["service", "report_date"], name="stat_unique_per_day"),
            models.CheckConstraint(
                condition=Q(successful_checks__lte=F("total_checks")),
                name="stat_successes_lte_total",
            ),
        ]
