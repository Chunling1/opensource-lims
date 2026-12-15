"""Generic read-only HTTP client adapter for external qualification scope lookup."""

from __future__ import annotations

import json
import logging
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date as _date
from typing import Any, Callable, Iterator, Mapping

logger = logging.getLogger(__name__)

VALID_CATEGORIES: tuple[str, ...] = (
    "cnas-testing",
    "cnas-inspection",
    "cnas-calibration",
    "cma-testing",
)
VALID_SEARCH_MODES: tuple[str, ...] = ("all", "standard", "parameter")
VALID_SEARCH_SCHEMES: tuple[str, ...] = ("all", "cma", "cnas", *VALID_CATEGORIES)
VALID_LOCALES: tuple[str, ...] = (
    "zh-CN",
    "en",
    "ja",
    "de",
    "fr",
    "ar",
    "ko",
    "ru",
    "es",
    "pt",
)
MIN_PAGE_SIZE = 1
MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 50
SEARCH_MAX_PAGE = 5
SEARCH_MAX_PAGE_SIZE = 50
EMPTY_PREVIEW_MAX_PAGE_SIZE = 20
DEFAULT_SEARCH_PAGE_SIZE = 20
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class QualificationLookupError(Exception):
    """Typed failure from validation, configuration, or upstream qualification HTTP API."""

    def __init__(
        self,
        status_code: int,
        error_code: str,
        message: str,
        *,
        upstream_status: int | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.upstream_status = upstream_status
        self.retry_after = retry_after


def parse_locations_config(raw: Any) -> list[dict[str, str]]:
    """Parse optional JSON array of `{id, label}` location choices without failing on blank input."""
    if not raw:
        return []
    parsed: Any = raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
        except ValueError:
            return []
    if not isinstance(parsed, list):
        return []
    locations: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in parsed:
        if not isinstance(entry, Mapping):
            continue
        loc_id = str(entry.get("id") or "").strip()
        label = str(entry.get("label") or entry.get("name") or loc_id).strip()
        if not loc_id or loc_id in seen:
            continue
        seen.add(loc_id)
        locations.append({"id": loc_id, "label": label})
    return locations


@dataclass(frozen=True)
class QualificationLookupConfig:
    base_url: str = ""
    api_key: str = ""
    timeout: float = 10.0
    locations: tuple[dict[str, str], ...] = field(default_factory=tuple)

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.api_key and _is_valid_http_url(self.base_url))

    @classmethod
    def from_flask_config(cls, cfg: Mapping[str, Any]) -> "QualificationLookupConfig":
        raw_url = str(cfg.get("QUALIFICATION_API_BASE_URL") or "").strip().rstrip("/")
        base_url = raw_url if _is_valid_http_url(raw_url) else ""
        api_key = str(cfg.get("QUALIFICATION_API_KEY") or "").strip()
        try:
            raw_timeout = float(cfg.get("QUALIFICATION_API_TIMEOUT") or 10.0)
        except (TypeError, ValueError):
            raw_timeout = 10.0
        timeout = max(1.0, min(60.0, raw_timeout))
        locations = tuple(parse_locations_config(cfg.get("QUALIFICATION_API_LOCATIONS")))
        return cls(base_url=base_url, api_key=api_key, timeout=timeout, locations=locations)


def _is_valid_http_url(value: str) -> bool:
    if not value:
        return False
    parsed = urllib.parse.urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _validate_iso_date(value: Any) -> str:
    text = str(value or "").strip()
    if not _ISO_DATE_RE.fullmatch(text):
        raise QualificationLookupError(400, "invalid_params", "date 须为 YYYY-MM-DD 格式")
    try:
        _date.fromisoformat(text)
    except ValueError as exc:
        raise QualificationLookupError(400, "invalid_params", "date 不是有效日历日期") from exc
    return text


def _validate_positive_int(value: Any, *, field_name: str, default: int, max_value: int | None = None) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise QualificationLookupError(400, "invalid_params", f"{field_name} 须为正整数")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise QualificationLookupError(400, "invalid_params", f"{field_name} 须为整数") from exc
    if parsed < 1 or (max_value is not None and parsed > max_value):
        bound = f"（1~{max_value}）" if max_value is not None else ""
        raise QualificationLookupError(400, "invalid_params", f"{field_name} 超出允许范围{bound}")
    return parsed


def _normalize_standard(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    return {
        "id": str(raw.get("id") or ""),
        "raw": str(raw.get("raw") or ""),
        "name": str(raw.get("name") or ""),
        "codeRaw": str(raw.get("code_raw") or ""),
        "codeNormalized": str(raw.get("code_normalized") or ""),
        "editionText": str(raw.get("edition_text") or ""),
        "clausesRaw": str(raw.get("clauses_raw") or ""),
    }


def _normalize_detail(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    standards = [
        item for item in (_normalize_standard(s) for s in (raw.get("standards") or [])) if item is not None
    ]
    segments = raw.get("calibration_segments")
    return {
        "id": str(raw.get("id") or ""),
        "effectiveDate": str(raw.get("effective_date") or ""),
        "restrictionText": str(raw.get("restriction_text") or ""),
        "note": str(raw.get("note") or ""),
        "restrictionFallback": bool(raw.get("restriction_fallback", False)),
        "standards": standards,
        "calibrationSegments": list(segments) if isinstance(segments, list) else [],
    }


def _normalize_item(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    details = [
        item for item in (_normalize_detail(d) for d in (raw.get("details") or [])) if item is not None
    ]
    category_path = raw.get("category_path")
    available_locales = raw.get("available_locales")
    return {
        "id": str(raw.get("id") or ""),
        "lockToken": raw.get("lock_token"),
        "objectNo": str(raw.get("object_no") or ""),
        "itemNo": str(raw.get("item_no") or ""),
        "onsiteAllowed": bool(raw.get("onsite_allowed", False)),
        "objectName": str(raw.get("object_name") or ""),
        "itemName": str(raw.get("item_name") or ""),
        "note": str(raw.get("note") or ""),
        "category": str(raw.get("category") or ""),
        "categoryPath": [str(x) for x in category_path] if isinstance(category_path, list) else [],
        "locale": str(raw.get("locale") or ""),
        "matchedLocale": raw.get("matched_locale"),
        "requestedLocale": str(raw.get("requested_locale") or ""),
        "fallback": bool(raw.get("fallback", False)),
        "availableLocales": [str(x) for x in available_locales] if isinstance(available_locales, list) else [],
        "details": details,
    }


def _safe_error_message(raw_body: bytes, default: str) -> str:
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        if isinstance(payload, Mapping):
            msg = str(payload.get("error") or payload.get("message") or "").strip()
            if msg:
                return msg
    except Exception:
        pass
    return default


def _is_timeout_exc(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, (TimeoutError, socket.timeout))


class QualificationLookupClient:
    """Read-only client for the configured external qualification lookup HTTP API."""

    def __init__(
        self,
        config: QualificationLookupConfig,
        *,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config
        self._opener = opener or urllib.request.urlopen

    @classmethod
    def from_flask_config(
        cls,
        cfg: Mapping[str, Any],
        *,
        opener: Callable[..., Any] | None = None,
    ) -> "QualificationLookupClient":
        return cls(QualificationLookupConfig.from_flask_config(cfg), opener=opener)

    def lookup(
        self,
        *,
        location_id: str,
        category: str,
        date: str,
        locale: str = "zh-CN",
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, Any]:
        clean_location = str(location_id or "").strip()
        if not clean_location:
            raise QualificationLookupError(400, "invalid_params", "location_id 不能为空")
        clean_category = str(category or "").strip()
        if clean_category not in VALID_CATEGORIES:
            raise QualificationLookupError(
                400,
                "invalid_params",
                f"category 不支持，允许值: {', '.join(VALID_CATEGORIES)}",
            )
        clean_date = _validate_iso_date(date)
        clean_locale = str(locale or "zh-CN").strip() or "zh-CN"
        if clean_locale not in VALID_LOCALES:
            raise QualificationLookupError(
                400,
                "invalid_params",
                f"locale 不支持，允许值: {', '.join(VALID_LOCALES)}",
            )
        clean_page = _validate_positive_int(page, field_name="page", default=1)
        clean_page_size = _validate_positive_int(
            page_size,
            field_name="page_size",
            default=DEFAULT_PAGE_SIZE,
            max_value=MAX_PAGE_SIZE,
        )

        if not self.config.enabled:
            raise QualificationLookupError(
                503,
                "not_configured",
                "外部资质库服务未配置，请设置 QUALIFICATION_API_BASE_URL 与 QUALIFICATION_API_KEY",
            )

        query = urllib.parse.urlencode(
            {
                "location_id": clean_location,
                "category": clean_category,
                "date": clean_date,
                "locale": clean_locale,
                "page": clean_page,
                "page_size": clean_page_size,
            }
        )
        url = f"{self.config.base_url}/api/qualification-lookup?{query}"
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Accept": "application/json",
            },
            method="GET",
        )

        try:
            with self._opener(req, timeout=self.config.timeout) as resp:
                raw_bytes = resp.read()
                status_code = getattr(resp, "status", 200)
        except urllib.error.HTTPError as exc:
            raw_err = exc.read()
            upstream_code = exc.code
            if upstream_code == 400:
                msg = _safe_error_message(raw_err, "查询参数不合法")
                logger.warning(
                    "qualification_lookup failed status=400 location_id=%s category=%s date=%s",
                    clean_location,
                    clean_category,
                    clean_date,
                )
                raise QualificationLookupError(400, "invalid_params", msg, upstream_status=400) from exc
            if upstream_code == 401:
                logger.warning(
                    "qualification_lookup failed status=401 location_id=%s category=%s",
                    clean_location,
                    clean_category,
                )
                raise QualificationLookupError(
                    401,
                    "authentication_required",
                    "外部资质服务认证失败，请核对服务端密钥配置",
                    upstream_status=401,
                ) from exc
            if upstream_code == 403:
                logger.warning(
                    "qualification_lookup failed status=403 location_id=%s category=%s",
                    clean_location,
                    clean_category,
                )
                raise QualificationLookupError(
                    403,
                    "insufficient_scope",
                    "外部资质服务密钥权限不足（仅允许只读查询）",
                    upstream_status=403,
                ) from exc
            if upstream_code == 404:
                logger.info(
                    "qualification_lookup empty status=404 location_id=%s category=%s date=%s",
                    clean_location,
                    clean_category,
                    clean_date,
                )
                raise QualificationLookupError(
                    404,
                    "qualification_not_found",
                    "所选地点与资质类别在指定业务日期无有效已发布资质",
                    upstream_status=404,
                ) from exc
            logger.warning(
                "qualification_lookup failed upstream_status=%s location_id=%s category=%s",
                upstream_code,
                clean_location,
                clean_category,
            )
            raise QualificationLookupError(
                502,
                "upstream_error",
                "外部资质服务返回异常状态",
                upstream_status=upstream_code,
            ) from exc
        except Exception as exc:
            if _is_timeout_exc(exc):
                logger.warning(
                    "qualification_lookup timeout location_id=%s category=%s date=%s",
                    clean_location,
                    clean_category,
                    clean_date,
                )
                raise QualificationLookupError(504, "upstream_timeout", "外部资质服务请求超时") from exc
            logger.warning(
                "qualification_lookup transport_error type=%s location_id=%s",
                type(exc).__name__,
                clean_location,
            )
            raise QualificationLookupError(502, "upstream_error", "外部资质服务连接失败") from exc

        if status_code != 200:
            raise QualificationLookupError(
                502,
                "upstream_error",
                "外部资质服务返回非 200 响应",
                upstream_status=status_code,
            )

        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            logger.warning("qualification_lookup invalid_json location_id=%s", clean_location)
            raise QualificationLookupError(502, "upstream_error", "外部资质服务响应格式无效") from exc

        if not isinstance(payload, Mapping):
            raise QualificationLookupError(502, "upstream_error", "外部资质服务响应结构异常")

        items = [
            item for item in (_normalize_item(entry) for entry in (payload.get("items") or [])) if item is not None
        ]
        try:
            total = int(payload.get("total") or 0)
        except (TypeError, ValueError):
            total = len(items)
        return {
            "libraryId": str(payload.get("library_id") or ""),
            "page": int(payload.get("page") or clean_page),
            "pageSize": int(payload.get("page_size") or clean_page_size),
            "total": total,
            "items": items,
        }

    def iter_pages(
        self,
        *,
        location_id: str,
        category: str,
        date: str,
        locale: str = "zh-CN",
        page_size: int = MAX_PAGE_SIZE,
        max_pages: int = 100,
    ) -> Iterator[dict[str, Any]]:
        """Iterate paginated results cleanly until exhausted or `max_pages` reached."""
        fetched = 0
        for page_no in range(1, max_pages + 1):
            result = self.lookup(
                location_id=location_id,
                category=category,
                date=date,
                locale=locale,
                page=page_no,
                page_size=page_size,
            )
            yield result
            items = result["items"]
            fetched += len(items)
            if not items or fetched >= result["total"]:
                break

    def _call_json(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        log_context: str = "scope_api",
    ) -> dict[str, Any]:
        if not self.config.enabled:
            raise QualificationLookupError(
                503,
                "not_configured",
                "外部资质库服务未配置，请设置 QUALIFICATION_API_BASE_URL 与 QUALIFICATION_API_KEY",
            )
        url = f"{self.config.base_url}{path}"
        if query:
            url = f"{url}?{urllib.parse.urlencode(query)}"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Accept": "application/json",
        }
        body_bytes = None
        if json_body is not None:
            body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method)
        try:
            with self._opener(req, timeout=self.config.timeout) as resp:
                raw_bytes = resp.read()
                status_code = getattr(resp, "status", 200)
        except urllib.error.HTTPError as exc:
            raw_err = exc.read()
            upstream_code = exc.code
            if upstream_code == 400:
                msg = _safe_error_message(raw_err, "查询参数不合法")
                logger.warning("%s failed status=400", log_context)
                raise QualificationLookupError(400, "invalid_params", msg, upstream_status=400) from exc
            if upstream_code == 401:
                logger.warning("%s failed status=401", log_context)
                raise QualificationLookupError(
                    401,
                    "authentication_required",
                    "外部资质服务认证失败，请核对服务端密钥配置",
                    upstream_status=401,
                ) from exc
            if upstream_code == 403:
                logger.warning("%s failed status=403", log_context)
                raise QualificationLookupError(
                    403,
                    "insufficient_scope",
                    "外部资质服务密钥权限不足",
                    upstream_status=403,
                ) from exc
            if upstream_code == 404:
                msg = _safe_error_message(raw_err, "未找到匹配的外部资质信息")
                raise QualificationLookupError(404, "qualification_not_found", msg, upstream_status=404) from exc
            if upstream_code == 429:
                retry_hdr = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    retry_after = int(retry_hdr) if retry_hdr else 60
                except (TypeError, ValueError):
                    retry_after = 60
                logger.warning("%s rate_limited status=429 retry_after=%s", log_context, retry_after)
                raise QualificationLookupError(
                    429,
                    "rate_limit_exceeded",
                    "外部资质检索请求过于频繁，请稍后重试",
                    upstream_status=429,
                    retry_after=retry_after,
                ) from exc
            logger.warning("%s failed upstream_status=%s", log_context, upstream_code)
            raise QualificationLookupError(
                502,
                "upstream_error",
                "外部资质服务返回异常状态",
                upstream_status=upstream_code,
            ) from exc
        except Exception as exc:
            if _is_timeout_exc(exc):
                logger.warning("%s timeout", log_context)
                raise QualificationLookupError(504, "upstream_timeout", "外部资质服务请求超时") from exc
            logger.warning("%s transport_error type=%s", log_context, type(exc).__name__)
            raise QualificationLookupError(502, "upstream_error", "外部资质服务连接失败") from exc

        if status_code != 200:
            raise QualificationLookupError(
                502,
                "upstream_error",
                "外部资质服务返回非 200 响应",
                upstream_status=status_code,
            )
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            logger.warning("%s invalid_json", log_context)
            raise QualificationLookupError(502, "upstream_error", "外部资质服务响应格式无效") from exc
        if not isinstance(payload, Mapping):
            raise QualificationLookupError(502, "upstream_error", "外部资质服务响应结构异常")
        return dict(payload)

    def facets(self, *, as_of: str = "") -> dict[str, Any]:
        query: dict[str, Any] = {}
        if str(as_of or "").strip():
            query["as_of"] = _validate_iso_date(as_of)
        payload = self._call_json("GET", "/api/scope/facets", query=query or None, log_context="qualification_facets")
        raw_locs = payload.get("locations") if isinstance(payload.get("locations"), list) else []
        locations = [
            {
                "id": str(loc.get("id") or ""),
                "label": str(loc.get("name") or loc.get("label") or loc.get("id") or ""),
                "address": str(loc.get("address") or ""),
                "activeCategories": [str(c) for c in (loc.get("active_categories") or [])],
                "hasCma": bool(loc.get("has_cma", False)),
                "hasCnas": bool(loc.get("has_cnas", False)),
            }
            for loc in raw_locs
            if isinstance(loc, Mapping) and str(loc.get("id") or "").strip()
        ]
        raw_yy = payload.get("active_yidan_yiku") if isinstance(payload.get("active_yidan_yiku"), Mapping) else {}
        raw_rules = payload.get("search_rules") if isinstance(payload.get("search_rules"), Mapping) else {}
        return {
            "asOf": str(payload.get("as_of") or ""),
            "locations": locations,
            "categories": [str(c) for c in (payload.get("categories") or [])],
            "supportedSchemes": [str(s) for s in (payload.get("supported_schemes") or VALID_SEARCH_SCHEMES)],
            "activeCatalog": {
                "configured": bool(raw_yy.get("configured", False)),
                "id": raw_yy.get("id"),
                "catalogMonth": raw_yy.get("catalog_month"),
                "effectiveDate": raw_yy.get("effective_date"),
                "entryCount": int(raw_yy.get("entry_count") or 0),
            },
            "searchRules": {
                "minEffectiveQueryChars": int(raw_rules.get("min_effective_query_chars") or 2),
                "emptyPreviewMaxPageSize": int(raw_rules.get("empty_preview_max_page_size") or EMPTY_PREVIEW_MAX_PAGE_SIZE),
                "maxPage": int(raw_rules.get("max_page") or SEARCH_MAX_PAGE),
                "maxPageSize": int(raw_rules.get("max_page_size") or SEARCH_MAX_PAGE_SIZE),
            },
        }

    def search(
        self,
        *,
        query: str = "",
        mode: str = "all",
        location_id: str = "",
        as_of: str = "",
        scheme: str = "all",
        yidan_yiku_only: bool = False,
        cma_seal_only: bool = False,
        locale: str = "zh-CN",
        page: int = 1,
        page_size: int = DEFAULT_SEARCH_PAGE_SIZE,
    ) -> dict[str, Any]:
        clean_mode = str(mode or "all").strip().lower()
        if clean_mode not in VALID_SEARCH_MODES:
            raise QualificationLookupError(400, "invalid_params", f"mode 不支持，允许值: {', '.join(VALID_SEARCH_MODES)}")
        clean_scheme = str(scheme or "all").strip().lower()
        if clean_scheme not in VALID_SEARCH_SCHEMES:
            raise QualificationLookupError(400, "invalid_params", "scheme 参数无效")
        clean_locale = str(locale or "zh-CN").strip() or "zh-CN"
        if clean_locale not in VALID_LOCALES:
            raise QualificationLookupError(400, "invalid_params", f"locale 不支持，允许值: {', '.join(VALID_LOCALES)}")
        clean_q = str(query or "").strip()
        eff_len = len(re.sub(r"\s+", "", clean_q))
        clean_page = _validate_positive_int(page, field_name="page", default=1, max_value=SEARCH_MAX_PAGE)
        clean_page_size = _validate_positive_int(
            page_size,
            field_name="page_size",
            default=DEFAULT_SEARCH_PAGE_SIZE,
            max_value=SEARCH_MAX_PAGE_SIZE,
        )
        if eff_len == 0:
            if clean_page > 1:
                raise QualificationLookupError(400, "invalid_params", "无搜索词时仅支持查看第 1 页预览，请输入至少 2 个有效字符再翻页")
            if clean_page_size > EMPTY_PREVIEW_MAX_PAGE_SIZE:
                raise QualificationLookupError(400, "invalid_params", f"无搜索词预览每页最多 {EMPTY_PREVIEW_MAX_PAGE_SIZE} 条")
        elif eff_len < 2:
            raise QualificationLookupError(400, "invalid_params", "搜索词须至少包含 2 个有效字符（不含空格）")

        params: dict[str, Any] = {
            "q": clean_q,
            "mode": clean_mode,
            "scheme": clean_scheme,
            "locale": clean_locale,
            "page": clean_page,
            "page_size": clean_page_size,
        }
        if str(location_id or "").strip():
            params["location_id"] = str(location_id).strip()
        if str(as_of or "").strip():
            params["as_of"] = _validate_iso_date(as_of)
        if yidan_yiku_only:
            params["yidan_yiku_only"] = "1"
        if cma_seal_only:
            params["cma_seal_only"] = "1"

        payload = self._call_json("GET", "/api/scope/search", query=params, log_context="qualification_search")
        items = [
            item for item in (_normalize_search_item(raw) for raw in (payload.get("items") or [])) if item is not None
        ]
        raw_yy = payload.get("yidan_yiku") if isinstance(payload.get("yidan_yiku"), Mapping) else {}
        return {
            "asOf": str(payload.get("as_of") or ""),
            "query": str(payload.get("query") or clean_q),
            "mode": str(payload.get("mode") or clean_mode),
            "previewOnly": bool(payload.get("preview_only", eff_len == 0)),
            "page": int(payload.get("page") or clean_page),
            "pageSize": int(payload.get("page_size") or clean_page_size),
            "maxPage": int(payload.get("max_page") or SEARCH_MAX_PAGE),
            "total": int(payload.get("total") or len(items)),
            "hasMore": bool(payload.get("has_more", False)),
            "catalogMeta": {
                "configured": bool(raw_yy.get("configured", False)),
                "catalogMonth": raw_yy.get("catalog_month"),
                "effectiveDate": raw_yy.get("effective_date"),
            },
            "items": items,
        }

    def verify(
        self,
        *,
        items: list[Mapping[str, Any]],
        as_of: str = "",
        locale: str = "zh-CN",
        business_version: str = "",
    ) -> dict[str, Any]:
        if not isinstance(items, list) or not (1 <= len(items) <= 100):
            raise QualificationLookupError(400, "invalid_params", "items 须为 1 至 100 条的列表")
        clean_locale = str(locale or "zh-CN").strip() or "zh-CN"
        if clean_locale not in VALID_LOCALES:
            raise QualificationLookupError(400, "invalid_params", "locale 不支持")
        body: dict[str, Any] = {"items": [dict(x) for x in items], "locale": clean_locale}
        if business_version:
            body["businessVersion"] = business_version
        if str(as_of or "").strip():
            body["as_of"] = _validate_iso_date(as_of)
        payload = self._call_json("POST", "/api/scope/verify", json_body=body, log_context="qualification_verify")
        raw_yy = payload.get("yidan_yiku") if isinstance(payload.get("yidan_yiku"), Mapping) else {}
        results = [
            {
                "index": int(r.get("index") or 0),
                "locationId": str(r.get("location_id") or ""),
                "locationName": str(r.get("location_name") or ""),
                "standardCode": str(r.get("standard_code") or ""),
                "codeNormalized": str(r.get("code_normalized") or ""),
                "standardName": str(r.get("standard_name") or ""),
                "objectName": str(r.get("object_name") or ""),
                "itemName": str(r.get("item_name") or ""),
                "matched": bool(r.get("matched", False)),
                "passed": bool(r.get("passed", False)),
                "hasCma": bool(r.get("has_cma", False)),
                "hasCnas": bool(r.get("has_cnas", False)),
                "inYidanYiku": bool(r.get("in_yidan_yiku", False)),
                "yidanYikuVersionMismatch": bool(r.get("yidan_yiku_version_mismatch", False)),
                "yidanYikuCatalogEditions": [str(e) for e in (r.get("yidan_yiku_catalog_editions") or [])],
                "cmaSealEligible": bool(r.get("cma_seal_eligible", False)),
                "cnasSealEligible": bool(r.get("cnas_seal_eligible", False)),
                "badges": [str(b) for b in (r.get("badges") or [])],
                "reasons": [str(x) for x in (r.get("reasons") or [])],
                "warnings": [str(w) for w in (r.get("warnings") or [])],
                "schemes": _normalize_schemes(r.get("schemes")),
            }
            for r in (payload.get("results") or [])
            if isinstance(r, Mapping)
        ]
        return {
            "asOf": str(payload.get("as_of") or ""),
            "catalogMeta": {
                "configured": bool(raw_yy.get("configured", False)),
                "catalogMonth": raw_yy.get("catalog_month"),
                "effectiveDate": raw_yy.get("effective_date"),
            },
            "allPassed": bool(payload.get("all_passed", False)),
            "results": results,
        }


def _normalize_scheme_slot(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    return {
        "active": bool(raw.get("active", True)),
        "qualificationCategory": str(raw.get("qualification_category") or ""),
        "certificateNumber": str(raw.get("certificate_number") or ""),
        "libraryId": str(raw.get("library_id") or ""),
        "capabilityId": str(raw.get("capability_id") or ""),
        "detailId": str(raw.get("detail_id") or ""),
        "effectiveDate": str(raw.get("effective_date") or ""),
        "expiryDate": str(raw.get("expiry_date") or ""),
        "detailEffectiveDate": raw.get("detail_effective_date"),
        "clausesRaw": str(raw.get("clauses_raw") or ""),
        "editionText": str(raw.get("edition_text") or ""),
        "restrictionText": str(raw.get("restriction_text") or ""),
        "restrictionFallback": bool(raw.get("restriction_fallback", False)),
        "note": str(raw.get("note") or ""),
        "onsiteAllowed": bool(raw.get("onsite_allowed", False)),
    }


def _normalize_schemes(raw: Any) -> dict[str, dict[str, Any] | None]:
    if not isinstance(raw, Mapping):
        return {"cma": None, "cnas": None}
    return {
        "cma": _normalize_scheme_slot(raw.get("cma")),
        "cnas": _normalize_scheme_slot(raw.get("cnas")),
    }


def _normalize_search_item(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    return {
        "matchKey": str(raw.get("match_key") or ""),
        "locationId": str(raw.get("location_id") or ""),
        "locationName": str(raw.get("location_name") or ""),
        "objectName": str(raw.get("object_name") or ""),
        "itemName": str(raw.get("item_name") or ""),
        "category": str(raw.get("category") or ""),
        "categoryPath": [str(x) for x in (raw.get("category_path") or [])],
        "standardCode": str(raw.get("standard_code") or ""),
        "codeNormalized": str(raw.get("code_normalized") or ""),
        "standardName": str(raw.get("standard_name") or ""),
        "locale": str(raw.get("locale") or ""),
        "requestedLocale": str(raw.get("requested_locale") or ""),
        "fallback": bool(raw.get("fallback", False)),
        "hasCma": bool(raw.get("has_cma", False)),
        "hasCnas": bool(raw.get("has_cnas", False)),
        "inYidanYiku": bool(raw.get("in_yidan_yiku", False)),
        "yidanYikuVersionMismatch": bool(raw.get("yidan_yiku_version_mismatch", False)),
        "yidanYikuCatalogMonth": raw.get("yidan_yiku_catalog_month"),
        "yidanYikuCatalogEditions": [str(e) for e in (raw.get("yidan_yiku_catalog_editions") or [])],
        "cmaSealEligible": bool(raw.get("cma_seal_eligible", False)),
        "cnasSealEligible": bool(raw.get("cnas_seal_eligible", False)),
        "badges": [str(b) for b in (raw.get("badges") or [])],
        "hasRestriction": bool(raw.get("has_restriction", False)),
        "schemes": _normalize_schemes(raw.get("schemes")),
    }
