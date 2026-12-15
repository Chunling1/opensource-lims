"""Read-only proxy blueprint for external qualification lookup integration."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from ..adapters.integrations.qualification_lookup import (
    DEFAULT_PAGE_SIZE,
    DEFAULT_SEARCH_PAGE_SIZE,
    VALID_CATEGORIES,
    VALID_LOCALES,
    QualificationLookupClient,
    QualificationLookupConfig,
    QualificationLookupError,
)
from ..security import require_auth

bp = Blueprint(
    "qualification_lookup",
    __name__,
    url_prefix="/api/integrations/qualification",
)

_CATEGORY_LABELS = {
    "cnas-testing": "CNAS 检测能力",
    "cnas-inspection": "CNAS 检验能力",
    "cnas-calibration": "CNAS 校准能力",
    "cma-testing": "CMA 资质认定检测能力",
}


def _error_response(exc: QualificationLookupError):
    # Upstream 401/403 reflects plugin bearer-key config rather than the
    # logged-in LIMS user's JWT; translate to 502 so client auth state stays intact.
    if exc.status_code in (401, 403):
        return (
            jsonify(
                {
                    "code": 502,
                    "error": f"upstream_{exc.error_code}",
                    "upstreamStatus": exc.status_code,
                    "message": exc.message,
                    "data": None,
                }
            ),
            502,
        )
    resp = jsonify(
        {
            "code": exc.status_code,
            "error": exc.error_code,
            "message": exc.message,
            "data": None,
        }
    )
    if exc.status_code == 429 and exc.retry_after:
        return resp, 429, {"Retry-After": str(exc.retry_after)}
    return resp, exc.status_code


@bp.get("/status")
@require_auth
def status():
    cfg = QualificationLookupConfig.from_flask_config(current_app.config)
    return jsonify(
        {
            "code": 0,
            "message": "ok",
            "data": {
                "enabled": cfg.enabled,
                "supportsSearch": True,
                "categories": [
                    {"value": code, "label": _CATEGORY_LABELS.get(code, code)}
                    for code in VALID_CATEGORIES
                ],
                "locales": list(VALID_LOCALES),
                "locations": list(cfg.locations),
                "timeoutSeconds": cfg.timeout,
            },
        }
    )


@bp.get("/facets")
@require_auth
def facets():
    client = QualificationLookupClient.from_flask_config(current_app.config)
    as_of = request.args.get("as_of") or request.args.get("date") or ""
    try:
        result = client.facets(as_of=as_of)
    except QualificationLookupError as exc:
        return _error_response(exc)
    return jsonify({"code": 0, "message": "ok", "data": result})


@bp.get("/search")
@require_auth
def search():
    client = QualificationLookupClient.from_flask_config(current_app.config)
    try:
        result = client.search(
            query=request.args.get("q", ""),
            mode=request.args.get("mode", "all"),
            location_id=request.args.get("location_id", ""),
            as_of=request.args.get("as_of") or request.args.get("date") or "",
            scheme=request.args.get("scheme", "all"),
            yidan_yiku_only=str(request.args.get("yidan_yiku_only", "")).lower() in ("1", "true", "yes"),
            cma_seal_only=str(request.args.get("cma_seal_only", "")).lower() in ("1", "true", "yes"),
            locale=request.args.get("locale", "zh-CN"),
            page=request.args.get("page", "1"),
            page_size=request.args.get("page_size", str(DEFAULT_SEARCH_PAGE_SIZE)),
        )
    except QualificationLookupError as exc:
        return _error_response(exc)
    return jsonify({"code": 0, "message": "ok", "data": result})


@bp.post("/verify")
@require_auth
def verify():
    client = QualificationLookupClient.from_flask_config(current_app.config)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"code": 400, "error": "invalid_params", "message": "请求体须为 JSON 对象", "data": None}), 400
    raw_items = body.get("items")
    normalized_items = []
    if isinstance(raw_items, list):
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            normalized_items.append(
                {
                    "location_id": it.get("location_id") or it.get("locationId") or "",
                    "standard_code": it.get("standard_code") or it.get("standardCode") or it.get("codeNormalized") or "",
                    "object_name": it.get("object_name") or it.get("objectName") or "",
                    "item_name": it.get("item_name") or it.get("itemName") or "",
                    "require_cma_seal": bool(it.get("require_cma_seal", it.get("requireCmaSeal", False))),
                    "require_cnas_seal": bool(it.get("require_cnas_seal", it.get("requireCnasSeal", False))),
                }
            )
    try:
        result = client.verify(
            items=normalized_items,
            as_of=str(body.get("as_of") or body.get("asOf") or body.get("date") or ""),
            locale=str(body.get("locale") or "zh-CN"),
        )
    except QualificationLookupError as exc:
        return _error_response(exc)
    return jsonify({"code": 0, "message": "ok", "data": result})


@bp.get("/lookup")
@require_auth
def lookup():
    client = QualificationLookupClient.from_flask_config(current_app.config)
    location_id = request.args.get("location_id", "")
    category = request.args.get("category", "")
    date = request.args.get("date", "")
    locale = request.args.get("locale", "zh-CN")
    page = request.args.get("page", "1")
    page_size = request.args.get("page_size", str(DEFAULT_PAGE_SIZE))

    try:
        result = client.lookup(
            location_id=location_id,
            category=category,
            date=date,
            locale=locale,
            page=page,
            page_size=page_size,
        )
    except QualificationLookupError as exc:
        return _error_response(exc)

    return jsonify({"code": 0, "message": "ok", "data": result})
