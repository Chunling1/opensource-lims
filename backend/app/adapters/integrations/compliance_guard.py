"""Generic HTTP client adapter for external compliance evaluation (Service 3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json
import logging
import socket
from typing import Any, Mapping
import urllib.error
import urllib.parse
import urllib.request

from flask import has_app_context

from ...models import EquipmentItem, OperationAudit
from ...seal_requirements import requested_seal

logger = logging.getLogger(__name__)

VALID_FAILURE_MODES = frozenset({"fail_closed", "pass_through"})


class ComplianceGuardError(Exception):
    """Typed failure from external compliance service configuration, validation, or transport."""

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
        if parsed.port == 0 or not parsed.hostname or parsed.username or parsed.password:
            return False
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and not any(c.isspace() for c in url)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class ComplianceGuardConfig:
    base_url: str = ""
    api_key: str = ""
    timeout: float = 10.0
    failure_mode: str = "fail_closed"

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and _is_valid_http_url(self.base_url))

    @classmethod
    def from_flask_config(cls, cfg: Mapping[str, Any]) -> "ComplianceGuardConfig":
        raw_url = str(cfg.get("COMPLIANCE_API_BASE_URL") or "").strip().rstrip("/")
        base_url = raw_url if _is_valid_http_url(raw_url) else ""
        api_key = str(cfg.get("COMPLIANCE_API_KEY") or "").strip()
        try:
            raw_timeout = float(cfg.get("COMPLIANCE_API_TIMEOUT") or 10.0)
        except (TypeError, ValueError):
            raw_timeout = 10.0
        timeout = max(1.0, min(60.0, raw_timeout))
        raw_mode = str(cfg.get("COMPLIANCE_API_FAILURE_MODE") or "fail_closed").strip().lower()
        failure_mode = raw_mode if raw_mode in VALID_FAILURE_MODES else "fail_closed"
        return cls(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout,
            failure_mode=failure_mode,
        )


def _split_standards(detail: Mapping[str, Any]) -> list[str]:
    raw = detail.get("rawSample") or {}
    check_input = detail.get("checkInput") or {}
    candidates = []
    for source in (
        check_input.get("standards"),
        raw.get("testBases"),
        check_input.get("standard"),
        raw.get("testBasis"),
    ):
        if isinstance(source, (list, tuple)):
            for item in source:
                text = str(item or "").strip()
                if text:
                    candidates.append(text)
        elif isinstance(source, str) and source.strip():
            for part in source.replace("；", ";").split(";"):
                text = part.strip()
                if text:
                    candidates.append(text)
        if candidates:
            break
    return list(dict.fromkeys(candidates))


def _parse_business_date(detail: Mapping[str, Any]) -> str:
    check_input = detail.get("checkInput") or {}
    raw = detail.get("rawSample") or {}
    for candidate in (
        check_input.get("testDate"),
        raw.get("sendDate"),
        raw.get("entrustDate"),
    ):
        text = str(candidate or "").strip()[:10]
        if not text:
            continue
        try:
            return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
        except ValueError:
            continue
    return date.today().isoformat()


def _review_round(report_no: str, stage: str) -> int | None:
    if stage not in {"report_review", "report_approval"} or not report_no or not has_app_context():
        return None
    return OperationAudit.query.filter(
        OperationAudit.object_type == "report",
        OperationAudit.object_id == report_no,
        OperationAudit.action.in_(("report.review.return", "report.approval.return")),
    ).count()


def _normalize_equipment_snapshot(row: Mapping[str, Any]) -> dict[str, Any]:
    snap = dict(row)
    period_text = str(snap.get("period") or "").strip()
    if "longTerm" in snap:
        long_term = bool(snap.get("longTerm"))
    else:
        long_term = period_text in {"长期", "长期有效", "免检", "long_term", "longterm"}
    valid_until = str(snap.get("validUntil") or snap.get("planCalDate") or "").strip()
    plan_cal_date = str(snap.get("planCalDate") or valid_until).strip()
    snap["status"] = str(snap.get("status") or "正常").strip() or "正常"
    snap["longTerm"] = long_term
    snap["validUntil"] = valid_until
    snap["planCalDate"] = plan_cal_date
    return snap


def _equipment_snapshots(detail: Mapping[str, Any]) -> list[dict[str, Any]]:
    check_input = detail.get("checkInput") or {}
    snapshots = [
        _normalize_equipment_snapshot(item)
        for item in (check_input.get("equipmentSnapshots") or [])
        if isinstance(item, Mapping)
    ]
    eq_ids = []
    for value in check_input.get("equipmentIds") or []:
        try:
            eq_ids.append(int(value))
        except (TypeError, ValueError):
            continue
    if snapshots or not eq_ids or not has_app_context():
        return snapshots
    rows = EquipmentItem.query.filter(
        EquipmentItem.id.in_(eq_ids),
        EquipmentItem.deleted_at.is_(None),
    ).all()
    return [
        {
            "id": row.id,
            "archiveNo": row.archive_no or "",
            "name": row.name or "",
            "status": row.effective_status() if hasattr(row, "effective_status") else "正常",
            "longTerm": bool(row.is_long_term()) if hasattr(row, "is_long_term") else False,
            "validUntil": row.valid_until or row.plan_cal_date or "",
            "planCalDate": row.plan_cal_date or "",
        }
        for row in rows
    ]


def build_compliance_context(report, stage: str) -> dict[str, Any]:
    """Serialize a canonical stateless compliance snapshot for Service 3."""
    detail = dict(getattr(report, "detail", None) or {})
    raw = dict(detail.get("rawSample") or {})
    check_input = dict(detail.get("checkInput") or {})
    people = dict(check_input.get("people") or {})
    workflow_dates = dict(detail.get("workflowDates") or {})
    contract_review = dict(detail.get("contractReview") or {})

    return {
        "reportNo": str(getattr(report, "report_no", "") or ""),
        "entrustNo": str(getattr(report, "entrust_no", "") or ""),
        "stage": stage,
        "department": str(getattr(report, "department", "") or "").strip(),
        "project": str(getattr(report, "project", "") or "").strip(),
        "businessDate": _parse_business_date(detail),
        "requestedSeal": requested_seal(detail),
        "standards": _split_standards(detail),
        "standardItemIds": list(raw.get("standardItemIds") or []),
        "capabilityEntryIds": list(raw.get("capabilityEntryIds") or []),
        "qualificationMatches": list(raw.get("qualificationMatches") or raw.get("externalQualifications") or []),
        "locationId": str(raw.get("locationId") or raw.get("qualificationLocationId") or "").strip(),
        "testLocation": str(raw.get("testLocation") or raw.get("locationName") or "").strip(),
        "isOnsiteTesting": bool(raw.get("isOnsiteTesting")),
        "checkInput": check_input,
        "equipmentSnapshots": _equipment_snapshots(detail),
        "workflowDates": {
            "entrustDate": workflow_dates.get("entrustDate") or raw.get("entrustDate") or "",
            "receiveDate": workflow_dates.get("receiveDate") or raw.get("sendDate") or "",
            "testStartDate": check_input.get("testStartDate") or "",
            "testDate": check_input.get("testDate") or "",
            "reviewDate": workflow_dates.get("reviewDate") or "",
            "approvalDate": workflow_dates.get("approvalDate") or "",
            "issueDate": workflow_dates.get("issueDate") or "",
        },
        "workflowRound": _review_round(str(getattr(report, "report_no", "") or ""), stage),
        "actors": {
            "tester": (people.get("primaryTester1") or {}).get("code") or "",
            "tester2": (people.get("primaryTester2") or {}).get("code") or "",
            "reviewer": (people.get("reviewer") or {}).get("code") or "",
            "approver": (people.get("approver") or {}).get("code") or "",
            "contractReviewer": contract_review.get("reviewerAccount") or "",
        },
    }


class ComplianceGuardClient:
    """Thin stateless HTTP client for Service 3 (`/api/compliance/evaluate`)."""

    def __init__(self, config: ComplianceGuardConfig) -> None:
        self.config = config

    @classmethod
    def from_flask_config(cls, cfg: Mapping[str, Any]) -> "ComplianceGuardClient":
        return cls(ComplianceGuardConfig.from_flask_config(cfg))

    def evaluate(self, context: dict[str, Any]) -> dict[str, Any]:
        if not self.config.enabled:
            raise ComplianceGuardError(
                503,
                "compliance_service_not_configured",
                "未配置外部合规核查服务（COMPLIANCE_API_BASE_URL）",
            )
        endpoint = f"{self.config.base_url}/api/compliance/evaluate"
        body = json.dumps(context, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
        )
        try:
            with opener.open(req, timeout=self.config.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            status = int(getattr(exc, "code", 502) or 502)
            logger.warning("Compliance guard HTTP error status=%s", status)
            raise ComplianceGuardError(
                502 if status in (401, 403) else status,
                f"upstream_http_{status}",
                f"外部合规核查服务返回异常（HTTP {status}）",
                upstream_status=status,
            ) from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            logger.warning("Compliance guard transport failure: %s", type(exc).__name__)
            raise ComplianceGuardError(
                504,
                "compliance_service_unavailable",
                "外部合规核查服务连接超时或不可达",
            ) from exc

        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ComplianceGuardError(
                502,
                "invalid_upstream_json",
                "外部合规核查服务响应不是有效 JSON",
            ) from exc

        if not isinstance(parsed, dict):
            raise ComplianceGuardError(
                502,
                "invalid_upstream_payload",
                "外部合规核查服务响应格式异常",
            )
        if "data" in parsed and isinstance(parsed["data"], dict) and "ready" not in parsed:
            parsed = parsed["data"]

        if not isinstance(parsed.get("ready"), bool) or not isinstance(parsed.get("required"), bool):
            raise ComplianceGuardError(
                502,
                "invalid_upstream_payload",
                "外部合规核查服务响应缺少必需字段",
            )
        stage_val = parsed.get("stage")
        if stage_val is not None and not isinstance(stage_val, str):
            raise ComplianceGuardError(
                502,
                "invalid_upstream_payload",
                "外部合规核查服务 stage 字段无效",
            )
        if stage_val and context.get("stage") and stage_val != str(context.get("stage")):
            raise ComplianceGuardError(
                502,
                "invalid_upstream_payload",
                "外部合规核查服务返回阶段不匹配",
            )
        raw_issues = parsed.get("issues", [])
        raw_blockers = parsed.get("hardBlockers", [])
        if not isinstance(raw_issues, list) or not isinstance(raw_blockers, list):
            raise ComplianceGuardError(
                502,
                "invalid_upstream_payload",
                "外部合规核查服务问题列表格式异常",
            )
        if "preflightVersion" in parsed and not isinstance(parsed.get("preflightVersion"), str):
            raise ComplianceGuardError(
                502,
                "invalid_upstream_payload",
                "外部合规核查服务版本字段无效",
            )

        if (not parsed.get("preflightVersion") or not stage_val
                or any(not isinstance(r, dict) for r in raw_issues + raw_blockers)
                or parsed.get("requestedSeal") != context.get("requestedSeal")
                or not isinstance(parsed.get("finalSeal"), str)):
            raise ComplianceGuardError(502, "invalid_upstream_payload", "外部合规决定缺少版本、阶段或标识")
        issues = list(raw_issues)
        hard_blockers = list(
            raw_blockers
            or [row for row in issues if isinstance(row, dict) and row.get("hardBlocker")]
        )
        requested = str(parsed.get("requestedSeal") or context.get("requestedSeal") or "")
        final_seal = str(parsed.get("finalSeal") if "finalSeal" in parsed else requested)
        requires_opinion = bool(
            parsed.get(
                "requiresOpinion",
                any(isinstance(row, dict) and row.get("acknowledgeable") for row in issues),
            )
        )
        ready_val = bool(parsed["ready"]) and not hard_blockers
        return {
            "required": bool(parsed["required"] or issues or final_seal != requested),
            "stage": str(stage_val or context.get("stage") or ""),
            "preflightVersion": str(parsed.get("preflightVersion") or ""),
            "policyVersion": str(parsed.get("policyVersion") or ""),
            "requestedSeal": requested,
            "finalSeal": final_seal,
            "issues": issues,
            "standardCoverage": list(parsed.get("standardCoverage") or []),
            "hardBlockers": hard_blockers,
            "standardChoices": list(parsed.get("standardChoices") or []),
            "requiresOpinion": requires_opinion,
            "ready": ready_val,
            "mode": "remote",
        }
