import ipaddress
import re
from urllib.parse import urlsplit

from rest_framework import serializers

from .models import DailyHealthStat, Environment, HealthCheck, Service, Team


class EnvironmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Environment
        fields = ("id", "code")


class TeamSerializer(serializers.ModelSerializer):
    class Meta:
        model = Team
        fields = ("id", "name")


class ServiceSerializer(serializers.ModelSerializer):
    base_url = serializers.CharField(max_length=255)

    class Meta:
        model = Service
        fields = ("id", "name", "environment", "team", "base_url", "health_path", "token_rotated_at")
        read_only_fields = ("token_rotated_at",)

    def validate_base_url(self, value):
        if not re.fullmatch(r"[!-~]+", value) or "\\" in value:
            raise serializers.ValidationError("请输入有效的 HTTP(S) 地址，域名请使用 ASCII 编码。")
        try:
            endpoint = urlsplit(value)
            port = endpoint.port
        except ValueError as exc:
            raise serializers.ValidationError("请输入有效的 HTTP(S) 地址和端口。") from exc
        if (
            endpoint.scheme not in {"http", "https"}
            or not endpoint.hostname
            or endpoint.username is not None
            or endpoint.path not in {"", "/"}
            or "?" in value
            or "#" in value
            or endpoint.netloc.endswith(":")
            or port == 0
        ):
            raise serializers.ValidationError("仅填写 HTTP(S) 协议、主机和可选端口。健康检查路径请单独填写。")
        host = endpoint.hostname.rstrip(".")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            labels = host.split(".")
            if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels):
                raise serializers.ValidationError("请输入有效的主机名或 IP 地址。")
        return value.rstrip("/")

    def validate_health_path(self, value):
        if (
            not value.startswith("/")
            or value.startswith("//")
            or not re.fullmatch(r"[!-~]+", value)
            or "#" in value
            or "\\" in value
        ):
            raise serializers.ValidationError("请输入以 / 开头的健康检查路径。非 ASCII 字符需使用 URL 编码。")
        return value


class HealthCheckSerializer(serializers.ModelSerializer):
    class Meta:
        model = HealthCheck
        fields = ("id", "service", "checked_at", "outcome", "status_code", "duration_ms")
        read_only_fields = fields


class DailyHealthStatSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyHealthStat
        fields = (
            "id", "service", "report_date", "environment_code", "team_name",
            "successful_checks", "total_checks", "health_rate",
        )
