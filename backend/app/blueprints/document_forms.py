"""Authenticated boundaries for a local document-form provider."""

from __future__ import annotations

import base64
import hashlib
import json
from urllib.parse import urlsplit

from flask import Blueprint, current_app, g, jsonify, request

from ..adapters.integrations.template_service import (
    TemplateServiceClient,
    TemplateServiceConfig,
    TemplateServiceError,
    _check_output,
)
from ..extensions import db
from ..platform.audit import add_operation_audit
from ..security import require_auth

bp = Blueprint("document_forms", __name__, url_prefix="/api/integrations/document-forms")
ADMIN = {
    "inspect": {"kind", "name", "contentBase64", "sampleBase64"},
    "list": {"kind"},
    "preview": {"draftId", "changes", "positions", "partial"},
    "publish": {"draftId", "changes", "confirmed"},
}


def provider():
    cfg = current_app.config
    url = str(cfg.get("DOCUMENT_FORMS_API_BASE_URL") or "").strip().rstrip("/")
    key = str(cfg.get("DOCUMENT_FORMS_API_KEY") or "").strip()
    try:
        parsed = urlsplit(url)
        if (
            not key
            or parsed.scheme not in {"http", "https"}
            or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.port == 0
        ):
            return None
    except ValueError:
        return None
    return TemplateServiceClient(TemplateServiceConfig(url, key, 45))


def can_manage(user):
    return user.role_key == "admin" or "system.templates.manage" in user.action_codes()


class Denied(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


@bp.errorhandler(Denied)
def refused(exc):
    return jsonify(code=exc.status, message=str(exc), data=None), exc.status


@bp.errorhandler(TemplateServiceError)
def unavailable(exc):
    return jsonify(code=exc.status_code, message=exc.message, data=None), exc.status_code


@bp.errorhandler(ValueError)
def invalid(exc):
    return jsonify(code=422, message=str(exc)[:240], data=None), 422


def body(allowed):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - allowed:
        raise Denied(400, "请求参数不完整或包含不允许的字段")
    return data


def call(op, data):
    client = provider()
    if not client:
        raise Denied(503, "未配置本机表单服务")
    raw, _ = client._request(
        "/api/v1/document-forms/" + op,
        method="POST",
        payload=dict(data, actor=str(g.current_user.id)),
    )
    try:
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError
        if op == "check" and "layoutDraft" in result:
            draft = result["layoutDraft"]
            if (
                not isinstance(draft, dict)
                or result.get("same") is not False
                or result.get("accepted") is not False
                or result.get("count") != 0
                or not data.get("copyId")
                or result.get("copyId") != data["copyId"]
                or draft.get("copyId") != data["copyId"]
                or draft.get("versionId") != data["versionId"]
                or not draft.get("sha256")
                or type(draft.get("paragraphs")) is not int
                or draft["paragraphs"] < 0
            ):
                raise ValueError
            document = base64.b64decode(draft["contentBase64"], validate=True)
            if len(document) > 7 * 1024**2:
                raise ValueError
            _check_output(document, "docx", draft["sha256"])
        if op in ("preview", "generate", "accepted", "layout-generate", "layout-accepted"):
            file = base64.b64decode(result["contentBase64"], validate=True)
            if not result.get("sha256"):
                raise ValueError
            _check_output(file, "docx", result["sha256"])
            if op != "preview" and result.get("versionId") != data["versionId"]:
                raise ValueError
            if op in ("accepted", "layout-accepted") and (
                not data.get("copyId") or result.get("copyId") != data["copyId"]
            ):
                raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise Denied(502, "本机表单服务响应无效") from exc
    return result


def response(data):
    res = jsonify(code=0, message="ok", data=data)
    res.headers["Cache-Control"] = "private, no-store"
    return res


@bp.post("/admin/<op>")
@require_auth
def admin(op):
    if not can_manage(g.current_user):
        raise Denied(403, "需要模板管理权限")
    if op not in ADMIN:
        raise Denied(404, "操作不存在")
    data = body(ADMIN[op])
    result = call(op, data)
    if op == "publish":
        add_operation_audit(
            "document_form.publish",
            "document_form",
            result["id"],
            after={"version": result["version"], "sha": result["sha"]},
        )
        db.session.commit()
    return response(result)


ENTRY = {
    "list": set(),
    "open": {"versionId"},
    "save": {"versionId", "revision", "values"},
    "generate": {"versionId", "revision", "contextStamp", "compact"},
    "check": {"versionId", "revision", "copyId", "contentBase64"},
    "accepted": {"versionId", "revision", "copyId"},
    "attach": {"versionId", "revision", "copyId"},
}


def business(user, kind, number, sample_no):
    from ..applications.report_lifecycle import (
        report_content_editable,
        report_data_entry_step_error,
        scoped_report_query,
    )
    from ..models import Entrust, Report
    from ..platform.identity import has_function_permission
    from .entrust import _scope

    if kind == "entrust":
        if not has_function_permission(user, "entrust.registration.view"):
            raise Denied(403, "需要委托登记权限")
        target = _scope(Entrust.query, user).filter_by(entrust_no=number).first()
        if not target:
            raise Denied(404, "未找到授权范围内的委托")
        sample = None
        if sample_no:
            if not has_function_permission(user, "entrust.sample_register.view"):
                raise Denied(403, "需要样品登记权限")
            sample = (
                scoped_report_query(Report.query, user)
                .filter_by(entrust_no=number, report_no=sample_no)
                .first()
            )
            if not sample or sample.voided:
                raise Denied(404, "未找到本委托下的有效样品")
        return target, sample, target.status == "委托中"
    if kind != "report" or sample_no:
        raise Denied(400, "单据类型或样品参数无效")
    if (
        not has_function_permission(user, "testing.data_entry.view")
        or "report.attachment.upload" not in user.action_codes()
    ):
        raise Denied(403, "需要数据录入和报告附件权限")
    target = scoped_report_query(Report.query, user).filter_by(report_no=number).first()
    if not target or target.voided:
        raise Denied(404, "未找到授权范围内的有效报告")
    error = report_data_entry_step_error(user, target)
    if error:
        raise Denied(403, error)
    writable = report_content_editable(target) and (
        target.sample_status == "已领取" or target.status == "检测更改中"
    )
    return target, None, writable


def available_samples(user, target):
    from ..applications.report_lifecycle import scoped_report_query
    from ..models import Report
    from ..platform.identity import has_function_permission
    from ..sample_identity import sample_number

    if not has_function_permission(user, "entrust.sample_register.view"):
        return []
    scoped = scoped_report_query(Report.query, user).filter_by(entrust_no=target.entrust_no)
    return [
        {"number": r.report_no, "sampleNo": sample_number(r) or ""}
        for r in scoped.order_by(Report.report_no)
        if not r.voided and r.report_no
    ]


def business_values(kind, target, sample, fields):
    from ..document_form_values import ALLOWED, project

    requested = {f["key"] for f in fields if f["source"] == "standard"}
    if kind not in ALLOWED or requested - ALLOWED[kind]:
        raise Denied(422, "模板申请了不支持的系统字段")
    return project(kind, target, sample, requested) if requested else {}


def attach_work_copy(user, target, opened, data, artifact, *, context_for=None):
    from ..applications.report_lifecycle import get_visible_report
    from ..models import Report, ReportAttachment
    from ..platform.file_vault import persist_bytes, read_file_bytes
    from ..report_documents import attachment_meta, composition_options

    number = target.report_no
    if get_visible_report(user, number) is None:
        raise Denied(404, "未找到授权范围内的报告")
    locked = Report.query.filter_by(id=target.id).with_for_update().populate_existing().one()
    current, _, writable = business(user, "report", number, "")
    if (
        not writable
        or current.id != locked.id
        or data["context"] != (
            context_for(current) if context_for else business_values("report", current, None, opened["fields"])
        )
    ):
        raise Denied(409, "归档前报告状态或内容已改变，请重新核对")
    sha = artifact["sha256"]
    content = base64.b64decode(artifact["contentBase64"], validate=True)
    name = "表单校核稿_仅供复核_" + sha[:16] + ".docx"
    included = composition_options(locked)["includedOtherAttachmentIds"]
    existing = ReportAttachment.query.filter_by(
        report_no=number, name=name, source="其他附件", deleted_at=None
    ).all()
    for att in existing:
        if (
            att.stored_file
            and att.stored_file.sha256 == sha
            and read_file_bytes(att.stored_file) == content
        ):
            return dict(attachment_meta(att, included), sha256=sha, reused=True)
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    stored = persist_bytes(
        content,
        category="report_attachment",
        original_name=name,
        content_type=mime,
        created_by=user.name,
        max_bytes=16 * 1024**2,
    )
    att = ReportAttachment(
        report_no=number,
        name=name,
        source="其他附件",
        status="已上传",
        kind="Word",
        content_type=mime,
        stored_file=stored,
        data=None,
        uploaded_by=user.name,
    )
    db.session.add(att)
    db.session.flush()
    result = dict(attachment_meta(att, included), sha256=sha, reused=False)
    add_operation_audit(
        "report.attachment.upload",
        "report",
        number,
        category="report",
        after={**result, "versionId": data["versionId"], "copyId": data["copyId"]},
        message="保存表单校核稿为其他附件",
    )
    return result


@bp.post("/entry/<op>")
@require_auth
def entry(op):
    if op not in ENTRY:
        raise Denied(404, "操作不存在")
    data = body(ENTRY[op] | {"kind", "number", "sampleReportNo"})
    kind = data.get("kind")
    number = data.pop("number", None)
    sample_no = data.pop("sampleReportNo", "")
    if not isinstance(number, str) or not number.strip() or not isinstance(sample_no, str):
        raise Denied(400, "请先选择已保存的单据")
    user = g.current_user
    if op == "attach" and kind != "report":
        raise Denied(400, "仅报告可保存为报告附件")
    target, sample, writable = business(user, kind, number, sample_no)
    if op in ("save", "generate", "check", "attach") and not writable:
        raise Denied(409, "当前业务阶段已锁定，无法修改或重新出稿")
    if (
        op == "accepted"
        and not writable
        and kind == "report"
        and "report.pdf.download" not in user.action_codes()
    ):
        raise Denied(403, "报告已锁定，需要下载权限")
    ref = json.dumps([kind, target.id, number, sample_no], ensure_ascii=False)
    data["record"] = hashlib.sha256(ref.encode()).hexdigest()
    if op in ("open", "generate", "check", "accepted", "attach"):
        look = {key: data.get(key) for key in ("versionId", "kind", "record")}
        opened = call("open", look)
        if (
            opened.get("kind") != kind
            or opened.get("id") != data.get("versionId")
            or not isinstance(opened.get("fields"), list)
        ):
            raise Denied(502, "表单版本与当前单据不一致")
        context = business_values(kind, target, sample, opened["fields"])
        stamp = hashlib.sha256(
            json.dumps(
                [data["record"], opened["id"], context], sort_keys=True, ensure_ascii=False
            ).encode()
        ).hexdigest()
        if op == "open":
            return response(dict(opened, context=context, writable=writable, contextStamp=stamp))
        if op == "generate" and data.pop("contextStamp", None) != stamp:
            raise Denied(409, "表单打开后业务信息已变化，请刷新已保存信息再下载")
        data["context"] = context
    if op == "attach":
        if (
            opened.get("accepted") is not True
            or opened.get("copyId") != data.get("copyId")
            or opened.get("revision") != data.get("revision")
        ):
            raise Denied(409, "请先核对本单当前版本的回传稿")
        result = attach_work_copy(user, target, opened, data, call("accepted", data))
    else:
        result = call(op, data)
    if op == "list" and kind == "entrust":
        result["samples"] = available_samples(user, target)
    if op != "list":
        audit = {
            "versionId": data.get("versionId"),
            "revision": result.get("revision", data.get("revision")),
            "sha256": result.get("sha256", result.get("hash")),
            "verified": result.get("accepted"),
        }
        if op == "check" and "layoutDraft" in result:
            audit["layoutDraftSha256"] = result["layoutDraft"]["sha256"]
        add_operation_audit(
            "document_form." + op,
            kind,
            number,
            after=audit,
            success=op != "check" or result.get("same") is True,
        )
        db.session.commit()
    return response(result)


# Register the additional routes on this blueprint before Flask binds it.
from . import document_layouts as _document_layouts  # noqa: E402,F401
