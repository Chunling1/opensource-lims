"""Generic HTTP client adapter for external template management & rendering (Service 2)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import io
import zipfile
import json
import logging
import re
import socket
from typing import Any, Mapping
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)


def _check_output(blob, output_format, declared=None):
    digest = hashlib.sha256(blob).hexdigest()
    if declared is not None and declared != digest:
        raise TemplateServiceError(502, "digest_mismatch", "模板服务返回文件摘要不一致")
    valid = False
    if output_format == "pdf":
        valid = blob.startswith(b"%PDF-") and b"%%EOF" in blob[-1024:]
    if output_format == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                valid = {"[Content_Types].xml","word/document.xml"}.issubset(archive.namelist())
                valid = valid and sum(i.file_size for i in archive.infolist()) <= 128 * 1024**2
                valid = valid and archive.testzip() is None
        except (zipfile.BadZipFile, RuntimeError, OSError):
            valid = False
    if not valid:
        raise TemplateServiceError(502, "wrong_output_format", "模板服务返回文件类型错误或文件损坏")
    return digest


class TemplateServiceError(Exception):
    """Typed failure from external template service configuration or transport."""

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
class TemplateServiceConfig:
    base_url: str = ""
    api_key: str = ""
    timeout: float = 30.0

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and _is_valid_http_url(self.base_url))

    @classmethod
    def from_flask_config(cls, cfg: Mapping[str, Any]) -> "TemplateServiceConfig":
        raw_url = str(cfg.get("TEMPLATE_API_BASE_URL") or "").strip().rstrip("/")
        base_url = raw_url if _is_valid_http_url(raw_url) else ""
        api_key = str(cfg.get("TEMPLATE_API_KEY") or "").strip()
        try:
            raw_timeout = float(cfg.get("TEMPLATE_API_TIMEOUT") or 30.0)
        except (TypeError, ValueError):
            raw_timeout = 30.0
        timeout = max(1.0, min(120.0, raw_timeout))
        return cls(base_url=base_url, api_key=api_key, timeout=timeout)


class TemplateServiceClient:
    """Thin HTTP adapter for Service 2 (`/api/templates`, `/api/templates/render`)."""

    def __init__(self, config: TemplateServiceConfig) -> None:
        self.config = config

    @classmethod
    def from_flask_config(cls, cfg: Mapping[str, Any]) -> "TemplateServiceClient":
        return cls(TemplateServiceConfig.from_flask_config(cfg))

    def _request(
        self,
        path: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
    ) -> tuple[bytes, str]:
        if not self.config.enabled:
            raise TemplateServiceError(
                503,
                "template_service_not_configured",
                "未配置外部模板渲染服务（TEMPLATE_API_BASE_URL）",
            )
        endpoint = f"{self.config.base_url}{path}"
        headers: dict[str, str] = {"Accept": "application/json, application/octet-stream"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        req = urllib.request.Request(endpoint, data=body, headers=headers, method=method)
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
        )
        try:
            with opener.open(req, timeout=self.config.timeout) as resp:
                content_type = str(resp.headers.get("Content-Type") or "").lower()
                if path.startswith("/api/v1/document-forms/"):
                    raw = resp.read(20 * 1024**2 + 1)
                    if len(raw) > 20 * 1024**2:
                        raise TemplateServiceError(502, "oversize", "表单响应过大")
                    return raw, content_type
                return resp.read(), content_type
        except urllib.error.HTTPError as exc:
            status = int(getattr(exc, "code", 502) or 502)
            logger.warning("Template service HTTP error status=%s", status)
            if path.startswith("/api/v1/document-forms/") and status in (400,402,404,409,413,422):
                try:
                    detail = str(json.loads(exc.read(2048)).get("message") or "")[:240]
                except (ValueError, AttributeError):
                    detail = ""
                if detail:
                    raise TemplateServiceError(status, "form_request_failed", detail) from exc
            raise TemplateServiceError(
                502 if status in (401, 403) else status,
                f"upstream_http_{status}",
                f"外部模板服务返回异常（HTTP {status}）",
                upstream_status=status,
            ) from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            logger.warning("Template service transport failure: %s", type(exc).__name__)
            raise TemplateServiceError(
                504,
                "template_service_unavailable",
                "外部模板服务连接超时或不可达",
            ) from exc

    def resolve(self, entity, profile):
        raw, _ = self._request("/api/v1/templates/resolve", method="POST", payload={
            "entity": entity, "profile": {"filename": profile["filename"]},
        })
        try:
            meta = json.loads(raw)
            if not isinstance(meta, dict) or not meta.get("templateId") or not re.fullmatch("[0-9a-f]{64}", meta.get("sha256", "")):
                raise ValueError
            return {"templateId": str(meta["templateId"]), "sha256": meta["sha256"]}
        except (ValueError, TypeError) as exc:
            raise TemplateServiceError(502, "invalid_template_version", "模板未返回有效版本标识与摘要") from exc

    def list_templates(self) -> dict[str, Any]:
        raw, _content_type = self._request("/api/templates", method="GET")
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise TemplateServiceError(502, "invalid_upstream_json", "外部模板列表响应不是有效 JSON") from exc
        if not isinstance(parsed, dict):
            raise TemplateServiceError(502, "invalid_upstream_payload", "外部模板列表响应格式异常")
        if "data" in parsed and isinstance(parsed["data"], dict) and "templates" not in parsed:
            parsed = parsed["data"]
        return {
            "source": "remote",
            "templates": list(parsed.get("templates") or parsed.get("items") or []),
            "reports": list(parsed.get("reports") or []),
            "entrusts": list(parsed.get("entrusts") or []),
        }

    def render(
        self,
        entity: str,
        profile: Mapping[str, Any],
        context: Mapping[str, Any],
        *,
        output_format: str = "docx",
        conclusion: bytes | None = None,
    ) -> tuple[bytes, dict[str, Any]]:
        if urllib.parse.urlparse(self.config.base_url).hostname not in {"127.0.0.1", "::1", "localhost"}:
            raise TemplateServiceError(403, "local_render_required", "含业务数据的文档仅允许本机渲染")
        request_payload: dict[str, Any] = {
            "entity": entity,
            "profile": dict(profile),
            "context": dict(context),
            "outputFormat": output_format,
        }
        if conclusion is not None:
            request_payload["conclusionBase64"] = base64.b64encode(conclusion).decode("ascii")

        raw, content_type = self._request(
            "/api/templates/render",
            method="POST",
            payload=request_payload,
        )
        if "application/json" not in content_type and (raw[:2] == b"PK" or raw[:5] == b"%PDF-"):
            if profile.get("templateId"):
                raise TemplateServiceError(502, "missing_template_version", "无法核对返回文件的模板版本")
            return raw, {
                "sha256": _check_output(raw, output_format),
                "engine": "external-template-service",
                "operation": entity,
                "changedParts": [],
                "source": "remote",
            }
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise TemplateServiceError(502, "invalid_upstream_json", "外部模板渲染响应格式无效") from exc
        if not isinstance(parsed, dict):
            raise TemplateServiceError(502, "invalid_upstream_payload", "外部模板渲染响应格式异常")
        if "data" in parsed and isinstance(parsed["data"], dict) and "contentBase64" not in parsed:
            parsed = parsed["data"]
        b64 = parsed.get("contentBase64") or ""
        if not isinstance(b64, str) or not b64:
            raise TemplateServiceError(502, "missing_rendered_content", "外部模板服务未返回渲染文件")
        try:
            blob = base64.b64decode(b64, validate=True)
        except ValueError as exc:
            raise TemplateServiceError(502, "invalid_rendered_content", "外部模板渲染文件编码无效") from exc
        audit = dict(parsed.get("audit") or {})
        if profile.get("templateId") and (profile["templateId"] != parsed.get("templateId")
                or profile.get("templateSha256") != audit.get("templateSha256")):
            raise TemplateServiceError(502, "template_changed", "渲染模板版本与快照不一致")
        audit["sha256"] = _check_output(blob, output_format, audit.get("sha256"))
        audit.setdefault("engine", "external-template-service")
        audit.setdefault("operation", entity)
        audit.setdefault("changedParts", [])
        audit["source"] = "remote"
        if parsed.get("templateId"):
            audit["templateId"] = str(parsed["templateId"])
        return blob, audit
