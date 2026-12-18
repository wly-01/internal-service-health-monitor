from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from celery import shared_task
from django.db import OperationalError
from django.db.models import Count, Q
from django.utils import timezone

from .models import DailyHealthStat, HealthCheck, Service
from .tokens import generate_encrypted_token


@shared_task(autoretry_for=(OperationalError,), retry_backoff=True)
def rotate_tokens():
    now = timezone.now()
    local_now = timezone.localtime(now)
    window_start = local_now.replace(hour=(local_now.hour // 8) * 8, minute=0, second=0, microsecond=0)
    due_services = Service.objects.filter(token_rotated_at__lt=window_start)
    rotated = 0
    for service_id in list(due_services.values_list("id", flat=True)):
        rotated += due_services.filter(pk=service_id).update(
            encrypted_token=generate_encrypted_token(), token_rotated_at=now
        )
    return rotated


@shared_task(autoretry_for=(OperationalError,), retry_backoff=True)
def aggregate_daily_stats(report_date=None):
    day = (
        date.fromisoformat(report_date)
        if report_date is not None
        else timezone.localdate() - timedelta(days=1)
    )
    start = timezone.make_aware(datetime.combine(day, time.min))
    end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min))
    counts_by_service = {
        row["service_id"]: (row["total"], row["successes"])
        for row in HealthCheck.objects.filter(checked_at__gte=start, checked_at__lt=end)
        .values("service_id")
        .annotate(
            total=Count("id"), successes=Count("id", filter=Q(outcome=HealthCheck.Outcome.SUCCESS))
        )
        .order_by()
    }
    stats = []
    for service in Service.objects.select_related("environment", "team").iterator(chunk_size=500):
        total, successes = counts_by_service.get(service.id, (0, 0))
        rate = (Decimal(successes) / total).quantize(Decimal("0.000001"), ROUND_HALF_UP) if total else None
        stats.append(DailyHealthStat(
            service=service,
            report_date=day,
            environment_code=service.environment.code,
            team_name=service.team.name,
            successful_checks=successes,
            total_checks=total,
            health_rate=rate,
        ))
    DailyHealthStat.objects.bulk_create(
        stats,
        update_conflicts=True,
        update_fields=["environment_code", "team_name", "successful_checks", "total_checks", "health_rate"],
        unique_fields=["service", "report_date"],
    )
    return len(stats)
