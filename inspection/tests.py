from datetime import datetime, timedelta
from threading import Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import DailyHealthStat, Environment, HealthCheck, Service, Team
from .tasks import aggregate_daily_stats, rotate_tokens
from .tokens import decrypt_token


class ProbeTarget(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.received_token = self.headers.get("Authorization")
        status = {"/ready": 204, "/failed": 503, "/redirect": 302}.get(self.path, 404)
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/ready")
        self.end_headers()

    def log_message(self, format_string, *args):
        pass


class ServiceApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operator = get_user_model().objects.create_user(username="operator", is_staff=True)
        cls.environment = Environment.objects.create(code="test")
        cls.team = Team.objects.create(name="Platform")

    def test_crud_and_permissions(self):
        self.assertIn(self.client.get("/api/services/").status_code, (401, 403))
        self.client.force_authenticate(self.operator)
        self.assertEqual(self.client.post("/api/environments/", {"code": "prod"}).status_code, 201)
        self.assertEqual(self.client.post("/api/teams/", {"name": "Operations"}).status_code, 201)
        response = self.client.post("/api/services/", {
            "name": "internal",
            "environment": self.environment.pk,
            "team": self.team.pk,
            "base_url": "http://internal-service:9001",
        })
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("encrypted_token", response.data)
        self.assertNotIn("token", response.data)
        service_url = f"/api/services/{response.data['id']}/"
        self.assertEqual(self.client.get(service_url).status_code, 200)
        self.assertEqual(self.client.patch(service_url, {"health_path": "//bad.test"}).status_code, 400)
        self.assertEqual(self.client.patch(service_url, {"base_url": "http://user@localhost"}).status_code, 400)
        self.assertEqual(self.client.delete(f"/api/teams/{self.team.pk}/").status_code, 409)
        self.assertEqual(self.client.delete(service_url).status_code, 204)

    def test_probe_records_success_failure_and_redirect(self):
        self.client.force_authenticate(self.operator)
        with ThreadingHTTPServer(("127.0.0.1", 0), ProbeTarget) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                service = Service.objects.create(
                    name="Demo", environment=self.environment, team=self.team,
                    base_url=f"http://127.0.0.1:{server.server_port}",
                )
                for path, status_code, outcome in (
                    ("/ready", 204, "success"),
                    ("/failed", 503, "http_error"),
                    ("/redirect", 302, "http_error"),
                ):
                    with self.subTest(path=path):
                        service.health_path = path
                        service.save(update_fields=["health_path"])
                        response = self.client.post(f"/api/services/{service.id}/check/")
                        self.assertEqual(response.status_code, 201, response.data)
                        self.assertEqual(response.data["outcome"], outcome)
                        self.assertEqual(response.data["status_code"], status_code)
                        self.assertGreaterEqual(float(response["X-Request-Duration-Ms"]), 0)
                self.assertEqual(server.received_token, f"Bearer {decrypt_token(service.encrypted_token)}")
                self.assertEqual(HealthCheck.objects.count(), 3)
            finally:
                server.shutdown()
                thread.join()

    @override_settings(HEALTH_CHECK_TIMEOUT=0.1)
    def test_timeout_is_saved(self):
        self.client.force_authenticate(self.operator)
        service = Service.objects.create(
            name="Slow", environment=self.environment, team=self.team, base_url="http://localhost"
        )
        with patch("inspection.probes.HTTPConnection.request", side_effect=TimeoutError):
            response = self.client.post(f"/api/services/{service.id}/check/")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["outcome"], "timeout")
        self.assertIsNone(response.data["status_code"])


class ScheduledTaskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        environment = Environment.objects.create(code="dev")
        team = Team.objects.create(name="Platform")
        cls.service = Service.objects.create(
            name="API", environment=environment, team=team, base_url="http://localhost"
        )
        cls.idle_service = Service.objects.create(
            name="Idle", environment=environment, team=team, base_url="http://localhost"
        )

    def test_daily_stats_use_half_open_window_and_update_existing_rows(self):
        start = timezone.make_aware(datetime(2026, 1, 1))
        for checked_at, outcome in (
            (start - timedelta(seconds=1), "success"),
            (start, "success"),
            (start + timedelta(hours=3), "timeout"),
            (start + timedelta(days=1), "success"),
        ):
            HealthCheck.objects.create(service=self.service, checked_at=checked_at, outcome=outcome, duration_ms=2)
        self.assertEqual(aggregate_daily_stats("2026-01-01"), 2)
        stat = DailyHealthStat.objects.get(service=self.service)
        self.assertEqual((stat.successful_checks, stat.total_checks), (1, 2))
        self.assertEqual(str(stat.health_rate), "0.500000")
        self.assertEqual((stat.environment_code, stat.team_name), ("dev", "Platform"))
        self.assertIsNone(DailyHealthStat.objects.get(service=self.idle_service).health_rate)
        HealthCheck.objects.create(
            service=self.service, checked_at=start + timedelta(hours=5), outcome="success", duration_ms=2
        )
        aggregate_daily_stats("2026-01-01")
        stat.refresh_from_db()
        self.assertEqual(str(stat.health_rate), "0.666667")
        self.assertEqual(DailyHealthStat.objects.count(), 2)

    def test_tokens_are_encrypted_and_rotate_once_per_window(self):
        old_token = decrypt_token(self.service.encrypted_token)
        Service.objects.filter(pk=self.service.pk).update(token_rotated_at=timezone.now() - timedelta(days=1))
        self.assertEqual(rotate_tokens(), 1)
        self.service.refresh_from_db()
        self.assertNotEqual(decrypt_token(self.service.encrypted_token), old_token)
        self.assertNotIn(decrypt_token(self.service.encrypted_token), self.service.encrypted_token)
        self.assertEqual(rotate_tokens(), 0)
