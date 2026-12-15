"""Compliance preflight & acknowledgement gateway.

In Open-LIMS OSS default mode (``COMPLIANCE_API_BASE_URL`` unset), local
accreditation / three-library compliance checks are completely disabled so any
valid workflow progresses smoothly without closed-source rule coupling.

When ``COMPLIANCE_API_BASE_URL`` is configured, this module delegates
compliance evaluation to the external Compliance Guard service (Service 3)
and persists immutable acknowledgements & final seal updates.
"""

from __future__ import annotations

from datetime import date, datetime
import hashlib
import json

from flask import current_app, has_app_context
from sqlalchemy.exc import IntegrityError

from .adapters.integrations.compliance_guard import (
    ComplianceGuardClient,
    ComplianceGuardConfig,
    ComplianceGuardError,
    build_compliance_context,
)
from .audit import add_operation_audit
from .adapters.integrations.verification import prepare_evaluation
from .extensions import db
from .models import ComplianceAcknowledgement
from .seal_requirements import requested_seal as _requested_seal

STAGES = {"contract_review", "report_review", "report_approval"}


def compliance_service_enabled() -> bool:
    if not has_app_context():
        return False
    return bool(str(current_app.config.get("COMPLIANCE_API_BASE_URL") or "").strip())


def _parse_date(value) -> date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _business_date(detail: dict) -> date:
    check_input = detail.get("checkInput") or {}
    raw = detail.get("rawSample") or {}
    return (
        _parse_date(check_input.get("testDate"))
        or _parse_date(raw.get("sendDate"))
        or _parse_date(raw.get("entrustDate"))
        or date.today()
    )


def _pass_through_preflight(report, stage: str, *, mode: str = "disabled") -> dict:
    detail = dict(getattr(report, "detail", None) or {})
    requested = _requested_seal(detail)
    version = hashlib.sha256(
        json.dumps(
            {
                "mode": mode,
                "stage": stage,
                "reportNo": str(getattr(report, "report_no", "") or ""),
                "requestedSeal": requested,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return {
        "required": False,
        "stage": stage,
        "preflightVersion": version,
        "requestedSeal": requested,
        "finalSeal": requested,
        "issues": [],
        "standardCoverage": [],
        "hardBlockers": [],
        "standardChoices": [],
        "requiresOpinion": False,
        "ready": True,
        "mode": mode,
    }


def _apply_final_seal(report, requested_seal: str, final_seal: str, stage: str, version: str) -> None:
    detail = dict(report.detail or {})
    raw = dict(detail.get("rawSample") or {})
    raw["seal"] = final_seal
    detail["rawSample"] = raw
    check_input = dict(detail.get("checkInput") or {})
    check_input["seal"] = final_seal
    detail["checkInput"] = check_input
    summary = []
    for section in detail.get("summary") or []:
        section = dict(section)
        fields = []
        for field in section.get("fields") or []:
            field = list(field)
            if section.get("title") == "委托信息" and len(field) >= 2 and field[0] == "盖章要求":
                field[1] = final_seal
            fields.append(field)
        section["fields"] = fields
        summary.append(section)
    detail["summary"] = summary
    resolution = dict(detail.get("complianceResolution") or {})
    resolution.setdefault("requestedSealOriginal", requested_seal)
    resolution.update({
        "requestedSealCurrent": requested_seal,
        "finalSeal": final_seal,
        "lastStage": stage,
        "preflightVersion": version,
    })
    detail["complianceResolution"] = resolution
    report.detail = detail


def build_compliance_preflight(report, stage: str) -> dict:
    if stage not in STAGES:
        raise ValueError("未知合规确认节点")
    if not compliance_service_enabled():
        return _pass_through_preflight(report, stage, mode="disabled")

    cfg = ComplianceGuardConfig.from_flask_config(current_app.config)
    context = build_compliance_context(report, stage)
    try:
        if not cfg.enabled:
            raise ComplianceGuardError(503, "invalid_configuration", "合规服务地址无效")
        prepare_evaluation(context, report, current_app.config)
        decision = ComplianceGuardClient(cfg).evaluate(context)
        if decision.get("ready") and any(m in context["requestedSeal"].upper() for m in ("CMA", "CNAS")):
            if context.get("evidenceSource") != "server":
                raise ComplianceGuardError(422, "evidence_missing", "缺少服务端资质复验依据")
        return decision
    except ComplianceGuardError as exc:
        if cfg.enabled and cfg.failure_mode == "pass_through" and not context["requestedSeal"]:
            return _pass_through_preflight(report, stage, mode="degraded_pass_through")
        missing = exc.error_code in {"incomplete_verification", "evidence_missing"}
        category = "evidence_missing" if missing else "compliance_service_unavailable"
        issue = {
            "id": category,
            "category": category,
            "title": "资质证据待补充" if missing else "外部合规核查服务不可用",
            "message": exc.message,
            "level": "block",
            "hardBlocker": True,
            "acknowledgeable": False,
            "requiresOpinion": False,
            "resolutionRequired": False,
            "effect": "补充证据后重新核验" if missing else "请联系管理员检查服务配置和可用性",
            "evidence": {"errorCode": exc.error_code},
        }
        requested = context["requestedSeal"]
        return {
            "required": True,
            "stage": stage,
            "preflightVersion": "service-unavailable",
            "requestedSeal": requested,
            "finalSeal": requested,
            "issues": [issue],
            "standardCoverage": [],
            "hardBlockers": [issue],
            "standardChoices": [],
            "requiresOpinion": False,
            "ready": False,
            "mode": "evidence_missing" if missing else "remote_unavailable",
        }


def validate_and_record_acknowledgement(report, user, stage: str, payload: dict) -> dict:
    preflight = build_compliance_preflight(report, stage)
    submitted_version = str(payload.get("preflightVersion") or "")
    if preflight.get("hardBlockers"):
        raise ValueError(
            "存在不能确认绕过的问题："
            + "；".join(str(row.get("message") or row.get("title") or "") for row in preflight["hardBlockers"])
        )
    if not preflight.get("required") and preflight.get("ready") is True:
        if preflight.get("mode") in {"disabled", "degraded_pass_through"}:
            return preflight
        payload = dict(payload)
        payload.setdefault("preflightVersion", preflight["preflightVersion"])
        payload.setdefault("finalSeal", preflight["finalSeal"])
    if not preflight.get("ready") or not preflight.get("preflightVersion"):
        raise ValueError("外部合规核查未通过")
    if submitted_version and ComplianceAcknowledgement.query.filter_by(
        report_no=report.report_no,
        stage=stage,
        preflight_version=submitted_version,
    ).first():
        raise ValueError("本节点的当前合规检查结果已经确认，不能重复提交")
    if payload.get("preflightVersion") != preflight["preflightVersion"]:
        raise ValueError("合规检查结果已变化，请刷新后重新确认")
    needed = {str(row["id"]) for row in preflight["issues"] if row.get("acknowledgeable")}
    acknowledged = {str(value) for value in payload.get("acknowledgedIssueIds") or []}
    if needed - acknowledged:
        raise ValueError("请逐项确认全部合规问题")
    opinion = str(payload.get("complianceOpinion") or "").strip()
    if needed and not opinion:
        raise ValueError("存在合规问题时必须填写确认意见")
    if str(payload.get("finalSeal") or "") != preflight["finalSeal"]:
        raise ValueError("最终标识与系统合规处理结果不一致")
    if ComplianceAcknowledgement.query.filter_by(
        report_no=report.report_no,
        stage=stage,
        preflight_version=preflight["preflightVersion"],
    ).first():
        raise ValueError("本节点的当前合规检查结果已经确认，不能重复提交")

    acknowledgement = ComplianceAcknowledgement(
        report_no=report.report_no,
        stage=stage,
        preflight_version=preflight["preflightVersion"],
        issues=preflight["issues"],
        acknowledged_issue_ids=sorted(acknowledged),
        requested_seal=preflight["requestedSeal"],
        final_seal=preflight["finalSeal"],
        opinion=opinion,
        actor_id=user.id,
        actor_account=user.account,
        actor_name=user.name or user.account,
        created_at=datetime.utcnow(),
    )
    db.session.add(acknowledgement)
    try:
        db.session.flush()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("本节点已由其他人员完成确认，请刷新当前页面") from exc

    _apply_final_seal(
        report,
        preflight["requestedSeal"],
        preflight["finalSeal"],
        stage,
        preflight["preflightVersion"],
    )
    add_operation_audit(
        "compliance.acknowledge",
        "report",
        report.report_no,
        category="compliance",
        after={
            "stage": stage,
            "preflightVersion": preflight["preflightVersion"],
            "acknowledgedIssueIds": sorted(acknowledged),
            "policyVersion": preflight.get("policyVersion", ""),
            "standardCoverage": preflight.get("standardCoverage", []),
            "requestedSeal": preflight["requestedSeal"],
            "finalSeal": preflight["finalSeal"],
            "opinion": opinion,
        },
        actor=user,
    )
    return preflight


__all__ = [
    "STAGES",
    "_business_date",
    "build_compliance_preflight",
    "compliance_service_enabled",
    "validate_and_record_acknowledgement",
]
