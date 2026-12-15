"""Generic HTTP client adapter for external analytics & workload query service (Service 4)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import socket
from typing import Any, Mapping
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)


class AnalyticsServiceError(Exception):
    """Typed failure from analytics service configuration, validation, or transport."""

    def __init__(
        self,
        status_code: int,
        error_code: str,
        message: str,
        *,
        upstream_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.upstream_status = upstream_status


def _is_valid_http_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class AnalyticsServiceConfig:
    base_url: str = ""
    api_key: str = ""
    timeout: float = 15.0

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and _is_valid_http_url(self.base_url))

    @classmethod
    def from_flask_config(cls, cfg: Mapping[str, Any]) -> "AnalyticsServiceConfig":
        raw_url = str(cfg.get("ANALYTICS_API_BASE_URL") or "").strip().rstrip("/")
        base_url = raw_url if _is_valid_http_url(raw_url) else ""
        api_key = str(cfg.get("ANALYTICS_API_KEY") or "").strip()
        try:
            raw_timeout = float(cfg.get("ANALYTICS_API_TIMEOUT") or 15.0)
        except (TypeError, ValueError):
            raw_timeout = 15.0
        timeout = max(1.0, min(60.0, raw_timeout))
        return cls(base_url=base_url, api_key=api_key, timeout=timeout)


class AnalyticsServiceClient:
    """Thin HTTP adapter forwarding LIMS user scope to Service 4."""

    def __init__(self, config: AnalyticsServiceConfig) -> None:
        self.config = config

    @classmethod
    def from_flask_config(cls, cfg: Mapping[str, Any]) -> "AnalyticsServiceClient":
        return cls(AnalyticsServiceConfig.from_flask_config(cfg))

    def _query(
        self,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.config.enabled:
            raise AnalyticsServiceError(
                503,
                "analytics_service_not_configured",
                "未配置外部统计分析服务（ANALYTICS_API_BASE_URL）",
            )
        query_items = []
        for k, v in (params or {}).items():
            if v is not None and str(v).strip() != "":
                query_items.append((str(k), str(v).strip()))
        qs = urllib.parse.urlencode(query_items)
        endpoint = f"{self.config.base_url}{path}" + (f"?{qs}" if qs else "")
        headers: dict[str, str] = {"Accept": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        if scope is not None:
            headers["X-LIMS-Scope"] = json.dumps(
                dict(scope), ensure_ascii=True, separators=(",", ":")
            )

        req = urllib.request.Request(endpoint, headers=headers, method="GET")
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
        )
        try:
            with opener.open(req, timeout=self.config.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            status = int(getattr(exc, "code", 502) or 502)
            logger.warning("Analytics service HTTP error status=%s", status)
            raise AnalyticsServiceError(
                502 if status in (401, 403) else status,
                f"upstream_http_{status}",
                f"外部统计服务返回异常（HTTP {status}）",
                upstream_status=status,
            ) from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            logger.warning("Analytics service transport failure: %s", type(exc).__name__)
            raise AnalyticsServiceError(
                504,
                "analytics_service_unavailable",
                "外部统计服务连接超时或不可达",
            ) from exc

        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise AnalyticsServiceError(
                502,
                "invalid_upstream_json",
                "外部统计服务响应不是有效 JSON",
            ) from exc

        if not isinstance(parsed, dict):
            raise AnalyticsServiceError(
                502,
                "invalid_upstream_payload",
                "外部统计服务响应格式异常",
            )
        if "data" in parsed and isinstance(parsed["data"], dict) and "items" not in parsed and "summary" not in parsed:
            parsed = parsed["data"]
        return parsed

    def report_summary(
        self,
        params: Mapping[str, Any] | None = None,
        scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._query("/api/analytics/reports/summary", params=params, scope=scope)

    def personnel_workload(
        self,
        params: Mapping[str, Any] | None = None,
        scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._query("/api/analytics/workload/personnel", params=params, scope=scope)

    def run_query(
        self,
        name: str,
        params: Mapping[str, Any] | None = None,
        scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        safe_name = urllib.parse.quote(str(name or "").strip(), safe="")
        return self._query(f"/api/analytics/queries/{safe_name}", params=params, scope=scope)
