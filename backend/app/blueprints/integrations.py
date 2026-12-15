"""Unified Open-Core integration proxies and read-only sync feed blueprint."""

from __future__ import annotations

from datetime import datetime
import hmac

import jwt
from flask import Blueprint, current_app, g, jsonify, request

from ..adapters.integrations.analytics_service import (
    AnalyticsServiceClient,
    AnalyticsServiceConfig,
    AnalyticsServiceError,
)
from ..adapters.integrations.compliance_guard import ComplianceGuardConfig
from ..adapters.integrations.qualification_lookup import QualificationLookupConfig
from ..adapters.integrations.template_service import (
    TemplateServiceClient,
    TemplateServiceConfig,
    TemplateServiceError,
)
from ..applications.report_lifecycle import compliance_stage_access_error, scoped_report_query
from ..compliance import STAGES, build_compliance_preflight
from ..docparser_field_only import default_center_prefix
from ..document_template_catalog import template_catalog
from ..docx_pdf import pdf_converter_status
from ..report_scope import report_seal
from ..models import OperationAudit, Report
from ..platform.identity import has_org_wide_business_scope
from ..security import decode_token, require_auth, token_user

bp = Blueprint(
    "integrations",
    __name__,
    url_prefix="/api/integrations",
)

DEFAULT_FEED_LIMIT = 50
MAX_FEED_LIMIT = 200


def _user_scope(user) -> dict:
    dept_name = str(getattr(getattr(user, "department", None), "name", "") or "").strip()
    org_wide = bool(has_org_wide_business_scope(user))
    return {
        "userId": getattr(user, "id", None),
        "account": getattr(user, "account", ""),
        "orgWide": org_wide,
        "departments": [] if org_wide else ([dept_name] if dept_name else []),
    }


def _analytics_error(exc: AnalyticsServiceError):
    if exc.status_code in (401, 403):
        return (
            jsonify(
                {
                    "code": 502,
                    "error": exc.error_code,
                    "upstreamStatus": exc.status_code,
                    "message": exc.message,
                    "data": None,
                }
            ),
            502,
        )
    return (
        jsonify(
            {
                "code": exc.status_code,
                "error": exc.error_code,
                "message": exc.message,
                "data": None,
            }
        ),
        exc.status_code,
    )


def _template_error(exc: TemplateServiceError):
    return (
        jsonify(
            {
                "code": 502 if exc.status_code in (401, 403) else exc.status_code,
                "error": exc.error_code,
                "message": exc.message,
                "data": None,
            }
        ),
        502 if exc.status_code in (401, 403) else exc.status_code,
    )


@bp.get("/status")
@require_auth
def status():
    from .document_forms import can_manage, provider
    cfg = current_app.config
    qual = QualificationLookupConfig.from_flask_config(cfg)
    tpl = TemplateServiceConfig.from_flask_config(cfg)
    comp = ComplianceGuardConfig.from_flask_config(cfg)
    ana = AnalyticsServiceConfig.from_flask_config(cfg)
    sync_key = str(cfg.get("SYNC_FEED_API_KEY") or "").strip()
    local_tpl = template_catalog()
    return jsonify(
        {
            "code": 0,
            "message": "ok",
            "data": {
                "qualification": {
                    "enabled": qual.enabled,
                    "locationsCount": len(qual.locations),
                },
                "template": {
                    "enabled": tpl.enabled,
                    "source": "remote" if tpl.enabled else "local",
                    "localTemplatesCount": len(local_tpl["reports"]) + len(local_tpl["entrusts"]),
                },
                "documentForms": {"enabled": provider() is not None, "canManage": can_manage(g.current_user)},
                "compliance": {
                    "enabled": comp.enabled,
                    "mode": "remote" if comp.enabled else "disabled",
                    "failureMode": comp.failure_mode,
                },
                "analytics": {
                    "enabled": ana.enabled,
                    "syncFeedEnabled": True,
                    "syncFeedKeyConfigured": bool(sync_key),
                },
                "lab": {
                    "defaultCenterPrefix": default_center_prefix(),
                },
                "pdfConverter": pdf_converter_status(),
            },
        }
    )


@bp.get("/templates")
@require_auth
def list_templates():
    cfg = TemplateServiceConfig.from_flask_config(current_app.config)
    if cfg.enabled:
        try:
            data = TemplateServiceClient(cfg).list_templates()
        except TemplateServiceError as exc:
            return _template_error(exc)
        return jsonify({"code": 0, "message": "ok", "data": data})
    local = template_catalog()
    items = [
        {"entity": "report", **row} for row in local["reports"]
    ] + [
        {"entity": "entrust", **row} for row in local["entrusts"]
    ]
    return jsonify(
        {
            "code": 0,
            "message": "ok",
            "data": {
                "source": "local",
                "templates": items,
                "reports": local["reports"],
                "entrusts": local["entrusts"],
            },
        }
    )


@bp.post("/compliance/evaluate")
@require_auth
def evaluate_compliance():
    body = request.get_json(silent=True) or {}
    report_no = str(body.get("reportNo") or "").strip()
    stage = str(body.get("stage") or "contract_review").strip()
    if not report_no:
        return jsonify({"code": 1, "message": "reportNo 不能为空", "data": None}), 400
    report = Report.query.filter_by(report_no=report_no).first()
    if not report:
        return jsonify({"code": 1, "message": "报告不存在", "data": None}), 404
    if stage not in STAGES:
        return jsonify({"code": 1, "message": "未知合规确认节点", "data": None}), 400
    user = g.current_user
    scoped_hit = scoped_report_query(Report.query.filter_by(report_no=report_no), user).first()
    if not scoped_hit:
        return jsonify({"code": 403, "message": "无权访问该报告", "data": None}), 403
    access_err = compliance_stage_access_error(user, report, stage)
    if access_err:
        return jsonify({"code": 403, "message": access_err, "data": None}), 403
    try:
        result = build_compliance_preflight(report, stage)
    except ValueError as exc:
        return jsonify({"code": 1, "message": str(exc), "data": None}), 400
    return jsonify({"code": 0, "message": "ok", "data": result})


@bp.get("/analytics/reports/summary")
@require_auth
def analytics_report_summary():
    cfg = AnalyticsServiceConfig.from_flask_config(current_app.config)
    if not cfg.enabled:
        return jsonify(
            {
                "code": 0,
                "message": "ok",
                "data": {"enabled": False, "source": "disabled", "summary": {}, "items": []},
            }
        )
    try:
        data = AnalyticsServiceClient(cfg).report_summary(
            params=request.args.to_dict(flat=True),
            scope=_user_scope(g.current_user),
        )
    except AnalyticsServiceError as exc:
        return _analytics_error(exc)
    return jsonify({"code": 0, "message": "ok", "data": {"enabled": True, "source": "remote", **data}})


@bp.get("/analytics/workload/personnel")
@require_auth
def analytics_personnel_workload():
    cfg = AnalyticsServiceConfig.from_flask_config(current_app.config)
    if not cfg.enabled:
        return jsonify(
            {
                "code": 0,
                "message": "ok",
                "data": {"enabled": False, "source": "disabled", "items": []},
            }
        )
    try:
        data = AnalyticsServiceClient(cfg).personnel_workload(
            params=request.args.to_dict(flat=True),
            scope=_user_scope(g.current_user),
        )
    except AnalyticsServiceError as exc:
        return _analytics_error(exc)
    return jsonify({"code": 0, "message": "ok", "data": {"enabled": True, "source": "remote", **data}})


def _authenticate_sync_feed() -> tuple[bool, tuple[dict, int] | None]:
    """Authenticate Service 4 sync-feed via SYNC_FEED_API_KEY or admin/global-sync JWT."""
    auth = request.headers.get("Authorization", "").strip()
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not token:
        return False, ({"code": 401, "error": "unauthorized", "message": "缺少同步访问令牌"}, 401)

    configured_key = str(current_app.config.get("SYNC_FEED_API_KEY") or "").strip()
    if configured_key and hmac.compare_digest(token, configured_key):
        return True, None

    try:
        payload = decode_token(token)
    except jwt.InvalidTokenError:
        return False, ({"code": 401, "error": "unauthorized", "message": "同步令牌无效或已过期"}, 401)

    user = token_user(payload)
    if not user:
        return False, ({"code": 401, "error": "unauthorized", "message": "用户不存在、已禁用或凭证已失效"}, 401)

    has_sync_perm = any(
        getattr(perm, "code", "") == "system.sync_feed.read"
        for perm in (getattr(user, "permissions", None) or ())
    )
    if (
        getattr(user, "role_key", "") == "admin"
        or has_org_wide_business_scope(user)
        or has_sync_perm
    ):
        return True, None

    return False, ({"code": 403, "error": "forbidden", "message": "无统计同步全局只读权限"}, 403)


def _report_sync_row(
    report: Report,
    return_counts: dict[str, int],
    audits_by_report: dict[str, list[OperationAudit]] | None = None,
) -> dict:
    detail = dict(report.detail or {})
    raw = dict(detail.get("rawSample") or {})
    check_input = dict(detail.get("checkInput") or {})
    people = dict(check_input.get("people") or {})
    review = dict(detail.get("contractReview") or {})
    workflow_dates = dict(detail.get("workflowDates") or {})
    for key, fallback in (
        ("entrustDate", raw.get("entrustDate") or ""),
        ("receiveDate", raw.get("sendDate") or ""),
        ("testStartDate", check_input.get("testStartDate") or ""),
        ("testDate", check_input.get("testDate") or ""),
        ("reviewDate", review.get("reviewedAt") or ""),
    ):
        if not workflow_dates.get(key) and fallback:
            workflow_dates[key] = fallback
    standards = list(check_input.get("standards") or raw.get("testBases") or [])
    if not standards and (check_input.get("standard") or raw.get("testBasis")):
        standards = [str(check_input.get("standard") or raw.get("testBasis") or "").strip()]
    report_audits = (audits_by_report or {}).get(report.report_no, [])
    workflow_events = [
        {
            "id": audit.id,
            "action": audit.action,
            "actorAccount": audit.account or "",
            "actorName": audit.user_name or "",
            "createdAt": audit.created_at.isoformat() if audit.created_at else "",
            "message": audit.message or "",
            "success": bool(audit.success),
            "afterData": audit.after_data,
        }
        for audit in report_audits
    ]
    latest_event_at = (
        report_audits[-1].created_at.isoformat()
        if report_audits and report_audits[-1].created_at
        else ""
    )
    created_at = report.created_at.isoformat() if report.created_at else ""
    return {
        "id": report.id,
        "reportNo": report.report_no,
        "entrustNo": report.entrust_no or "",
        "sampleNo": report.sample_no or "",
        "department": report.department or "",
        "project": report.project or "",
        "projectName": report.project_name or "",
        "client": report.client or "",
        "status": report.status or "",
        "sampleStatus": report.sample_status or "",
        "archiveState": report.archive_state or "",
        "stamped": bool(report.stamped),
        "voided": bool(report.voided),
        "seal": report_seal(detail),
        "standards": standards,
        "returnCount": return_counts.get(report.report_no, 0),
        "createdAt": created_at,
        "updatedAt": latest_event_at or created_at,
        "workflowDates": workflow_dates,
        "workflowEvents": workflow_events,
        "actors": {
            "owner": report.owner or "",
            "contractReviewer": review.get("reviewerAccount") or "",
            "tester": (people.get("primaryTester1") or {}).get("code") or "",
            "tester2": (people.get("primaryTester2") or {}).get("code") or "",
            "reviewer": (people.get("reviewer") or {}).get("code") or "",
            "approver": (people.get("approver") or {}).get("code") or "",
        },
    }


@bp.get("/sync-feed/reports")
def sync_feed_reports():
    ok, err = _authenticate_sync_feed()
    if not ok:
        payload, status_code = err  # type: ignore[misc]
        return jsonify(payload), status_code

    raw_cursor = str(request.args.get("cursor") or "0").strip()
    raw_limit = str(request.args.get("limit") or str(DEFAULT_FEED_LIMIT)).strip()
    raw_since = str(request.args.get("created_since") or "").strip()
    try:
        cursor = max(0, int(raw_cursor))
    except ValueError:
        return jsonify({"code": 400, "error": "invalid_cursor", "message": "cursor 必须为非负整数"}), 400
    try:
        limit = int(raw_limit)
    except ValueError:
        return jsonify({"code": 400, "error": "invalid_limit", "message": "limit 必须为整数"}), 400
    if limit < 1 or limit > MAX_FEED_LIMIT:
        return jsonify({"code": 400, "error": "invalid_limit", "message": f"limit 范围 1~{MAX_FEED_LIMIT}"}), 400

    query = Report.query.filter(Report.id > cursor)
    if raw_since:
        try:
            since_dt = datetime.fromisoformat(raw_since)
        except ValueError:
            return jsonify({"code": 400, "error": "invalid_created_since", "message": "created_since 格式无效"}), 400
        query = query.filter(Report.created_at >= since_dt)

    rows = query.order_by(Report.id.asc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    report_nos = [row.report_no for row in page_rows]
    return_counts: dict[str, int] = {}
    audits_by_report: dict[str, list[OperationAudit]] = {}
    if report_nos:
        audits = (
            OperationAudit.query.filter(
                OperationAudit.object_type == "report",
                OperationAudit.object_id.in_(report_nos),
            )
            .order_by(OperationAudit.id.asc())
            .all()
        )
        for audit in audits:
            audits_by_report.setdefault(audit.object_id, []).append(audit)
            if audit.action in ("report.review.return", "report.approval.return"):
                return_counts[audit.object_id] = return_counts.get(audit.object_id, 0) + 1

    items = [_report_sync_row(row, return_counts, audits_by_report) for row in page_rows]
    next_cursor = str(page_rows[-1].id) if page_rows else str(cursor)
    return jsonify(
        {
            "code": 0,
            "message": "ok",
            "data": {
                "items": items,
                "cursor": next_cursor,
                "hasMore": has_more,
                "count": len(items),
            },
        }
    )


@bp.get("/sync-feed/events")
def sync_feed_events():
    ok, err = _authenticate_sync_feed()
    if not ok:
        payload, status_code = err  # type: ignore[misc]
        return jsonify(payload), status_code

    raw_cursor = str(request.args.get("cursor") or "0").strip()
    raw_limit = str(request.args.get("limit") or str(DEFAULT_FEED_LIMIT)).strip()
    raw_since = str(request.args.get("since") or "").strip()
    try:
        cursor = max(0, int(raw_cursor))
    except ValueError:
        return jsonify({"code": 400, "error": "invalid_cursor", "message": "cursor 必须为非负整数"}), 400
    try:
        limit = int(raw_limit)
    except ValueError:
        return jsonify({"code": 400, "error": "invalid_limit", "message": "limit 必须为整数"}), 400
    if limit < 1 or limit > MAX_FEED_LIMIT:
        return jsonify({"code": 400, "error": "invalid_limit", "message": f"limit 范围 1~{MAX_FEED_LIMIT}"}), 400

    query = OperationAudit.query.filter(OperationAudit.id > cursor)
    if raw_since:
        try:
            since_dt = datetime.fromisoformat(raw_since)
        except ValueError:
            return jsonify({"code": 400, "error": "invalid_since", "message": "since 格式无效"}), 400
        query = query.filter(OperationAudit.created_at >= since_dt)

    rows = query.order_by(OperationAudit.id.asc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    items = [
        {
            "id": audit.id,
            "objectType": audit.object_type or "",
            "objectId": audit.object_id or "",
            "reportNo": audit.object_id or "" if audit.object_type == "report" else "",
            "action": audit.action or "",
            "actorAccount": audit.account or "",
            "actorName": audit.user_name or "",
            "createdAt": audit.created_at.isoformat() if audit.created_at else "",
            "message": audit.message or "",
            "success": bool(audit.success),
            "afterData": audit.after_data,
        }
        for audit in page_rows
    ]
    next_cursor = str(page_rows[-1].id) if page_rows else str(cursor)
    return jsonify(
        {
            "code": 0,
            "message": "ok",
            "data": {
                "items": items,
                "cursor": next_cursor,
                "hasMore": has_more,
                "count": len(items),
            },
        }
    )
