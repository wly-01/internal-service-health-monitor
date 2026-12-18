from http.client import HTTPConnection, HTTPException, HTTPSConnection
from time import perf_counter
from urllib.parse import urlsplit

from django.conf import settings

from .models import HealthCheck
from .tokens import decrypt_token


def check_service(service):
    endpoint = urlsplit(service.base_url)
    connection_type = HTTPSConnection if endpoint.scheme == "https" else HTTPConnection
    connection = connection_type(endpoint.hostname, endpoint.port, timeout=settings.HEALTH_CHECK_TIMEOUT)
    headers = {"Authorization": f"Bearer {decrypt_token(service.encrypted_token)}"}

    started = perf_counter()
    status_code = None
    try:
        connection.request("GET", service.health_path, headers=headers)
        with connection.getresponse() as response:
            status_code = response.status
        outcome = (
            HealthCheck.Outcome.SUCCESS if 200 <= status_code < 300 else HealthCheck.Outcome.HTTP_ERROR
        )
    except TimeoutError:
        outcome = HealthCheck.Outcome.TIMEOUT
    except (HTTPException, OSError):
        outcome = HealthCheck.Outcome.CONNECTION_ERROR
    finally:
        connection.close()

    return HealthCheck.objects.create(
        service=service,
        outcome=outcome,
        status_code=status_code,
        duration_ms=round((perf_counter() - started) * 1000),
    )
