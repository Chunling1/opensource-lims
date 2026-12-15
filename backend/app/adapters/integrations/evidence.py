"""Opt-in, signed projection of report-linked LIMS records for trusted integrations."""
import hashlib
import hmac
import json
import os
import re

from ...extensions import db
from ...models import (
    EquipmentCalibrationRecord, EquipmentItem, EquipmentUsageRecord, Personnel,
    ReportAttachment, ReportDocumentVersion, StdLibraryItem, User, OperationAudit,
)
from ...data_models.eln import ElnOriginalRecord, ElnRecordRevision, ElnTaskPolicy, ElnRecordTemplate
from ...adapters.eln.completion import _task_revision
from ...authorization_scope import (
    denied_standard_item_ids, project_for_report, standard_matches_department,
    user_has_project_step,
)
from ...standard_control import normalize_code


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _methods(report, codes):
    wanted = {normalize_code(c): c for c in codes}
    found = {v: [] for v in wanted.values()}
    for item in StdLibraryItem.query.filter_by(deleted_at=None).order_by(StdLibraryItem.id):
        keys = {normalize_code(s.lstrip(".")) for s in re.split("[;；]", item.code or "")}
        for key in keys.intersection(wanted):
            found[wanted[key]].append(item)
    selected = set(((report.detail or {}).get("rawSample") or {}).get("standardItemIds") or [])
    result = []
    for code, items in found.items():
        matches = [x for x in items if x.id in selected or str(x.id) in selected]
        if not matches and not selected:
            matches = [x for x in items if standard_matches_department(x, report.department)] or items
        if len(matches) != 1:
            result.append(dict(code=code, candidates=len(matches)))
            continue
        item = matches[0]
        result.append(dict(code=code, id=item.id, controlled=item.controlled_no or "",
                           authorized=standard_matches_department(item, report.department) if report.department else None,
                           start=item.impl_date or "", end=item.void_date or "",
                           replacedBy=item.replace_no or "", outside=item.out_of_scope,
                           registryState=item.standard.status if item.standard else None))
    return result


def _authority_index(config):
    path = config.get("INTEGRATION_AUTHORIZATION_LEDGER") or os.getenv("INTEGRATION_AUTHORIZATION_LEDGER")
    if not path:
        return []
    with open(path, encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError("授权记录格式异常")
    return data


def _staff(report, actors, project, methods, grants, token):
    rows = {}
    for role, step in (("tester", "data_entry"), ("tester2", "data_entry"),
                       ("reviewer", "report_review"), ("approver", "report_approval")):
        account = actors.get(role)
        if not account:
            continue
        user = User.query.filter_by(account=account).one_or_none()
        person = Personnel.query.filter_by(code=account, deleted_at=None).limit(2).all()
        entry = {"person": len(person) == 1, "active": bool(user.enabled) if user else None}
        scope = (person[0].test_scope if role.startswith("tester") else person[0].check_scope) if len(person)==1 else ""
        if project and scope:
            tokens = {normalize_code(s) for s in re.split("[;,；，、\\n]", scope) if s.strip()}
            entry["scope"] = True if any(normalize_code(p) in tokens for p in (project.name, project.code)
                                         if p) or (methods and all(normalize_code(m["code"]) in tokens
                                                                   for m in methods)) else None
        if project and user:
            entry["step"] = user_has_project_step(user, project, step)
            denied = denied_standard_item_ids(user)
            if methods and all("id" in m for m in methods):
                entry["methods"] = all(m["id"] not in denied for m in methods)
        if project and user and grants:
            rows_for_user = [r for r in grants if r.get("account") == account and
                             r.get("project") == project.code and r.get("step") == step and
                             r.get("department") == report.department and r.get("reference") and
                             r.get("competence") and r.get("active") is True]
            entry["grants"] = [dict(start=r.get("start"), end=r.get("end"), ref=token(r["reference"]),
                                    competence=token(r["competence"])) for r in rows_for_user]
        rows[role] = entry
    return rows


def _instruments(report, requested, token):
    usage = {r.equipment_id:r for r in EquipmentUsageRecord.query.filter_by(report_no=report.report_no)}
    wanted = {str(r.get("archiveNo") or "") for r in requested} - {""}
    ids = set(usage) | {int(r["id"]) for r in requested if str(r.get("id","")).isdigit()}
    rows = []
    for eq in EquipmentItem.query.filter(
        (EquipmentItem.id.in_(ids)) | (EquipmentItem.archive_no.in_(wanted))
    ).order_by(EquipmentItem.id):
        used = usage.get(eq.id)
        history = []
        for record in EquipmentCalibrationRecord.query.filter_by(equipment_id=eq.id).order_by(
                EquipmentCalibrationRecord.id.desc()):
            for item in (record.after_data, record.before_data):
                if not isinstance(item, dict):
                    continue
                cert = item.get("certificateNo") or item.get("certificate_no")
                if not cert:
                    continue
                history.append(dict(id=record.id, certificate=token(cert),
                                    start=item.get("actualCalDate") or item.get("actual_cal_date"),
                                    end=item.get("validUntil") or item.get("valid_until")))
        rows.append(dict(id=eq.id, ref=str(eq.archive_no or eq.id), state=eq.status or None,
                         removed=bool(eq.deleted_at), used=used is not None,
                         usedFrom=used.used_from if used else "", usedTo=used.used_to if used else "",
                         usedState=used.status_at_use if used else "",
                         sampleMatches=(used.sample_no == report.sample_no) if used and used.sample_no else None,
                         certificate=token(eq.certificate_no) if eq.certificate_no else "",
                         start=eq.actual_cal_date or "", end=eq.valid_until or "", history=history))
    return rows


def _records(report, project, docs):
    if not project:
        return [], None
    revisions = {_task_revision(report)}
    if report.status in {"待审核", "待批准", "待打印"}:
        revisions.update(_task_revision(report, at_status=s)
                         for s in ("检测录入中", "检测更改中", "退回待重传"))
    returned = OperationAudit.query.filter_by(object_type="report", object_id=report.report_no,
        success=True).filter(OperationAudit.action.in_(("report.review.return","report.approval.return"))).order_by(
            OperationAudit.created_at.desc()).first()
    final_files = {d["id"] for d in docs if d["sha256"] and d["intact"] is not False and d["status"] == "审核定稿" and d["electronic"]}
    policy = ElnTaskPolicy.query.filter_by(report_no=report.report_no).first()
    fields_allowed = {
        "samplingSource", "subsampling", "methodType", "fixedSite", "hasDeviation", "usesInternalCalibration", "usesReferenceMaterial",
        "usesExternalServices", "abnormalSample", "hasQcException", "hasConformityStatement", "hasOpinions",
        "corrected", "allResultsInternal", "equipmentIncident", "requiresIntermediateCheck",
        "calibrationAccepted", "correctionsApplied", "traceabilityVerified", "intermediateCheckPassed",
        "uncertaintyEvaluated", "qcPassed", "environmentAccepted", "hasNonconformingWork",
        "simplifiedReport", "customerData", "usesStandardConditions", "requiresSpecialStorage",
    }
    rows = []
    for rec in ElnOriginalRecord.query.filter_by(report_no=report.report_no).order_by(ElnOriginalRecord.id):
        if rec.canceled_at:
            continue
        version = ElnRecordRevision.query.filter_by(record_id=rec.id, revision_no=rec.current_revision_no).one_or_none()
        template = db.session.get(ElnRecordTemplate, rec.template_id)
        linked = bool(rec.project_id == project.id and rec.task_revision in revisions and
                      (not returned or (rec.finalized_at and rec.finalized_at > returned.created_at)))
        schema_ok = bool(template and template.project_id == project.id and template.status == "PUBLISHED"
                         and hashlib.sha256(canonical(template.field_schema or [])).hexdigest() == template.config_hash)
        entry = dict(ref=f"ELN-{rec.id}-{rec.current_revision_no}", linked=linked,
                     template=template.code if template else "", finalized=False, published=schema_ok,
                     attachment=rec.pdf_attachment_id if rec.pdf_attachment_id in final_files else None)
        if version:
            values = version.field_values or {}
            raw = dict(fieldValues=values, resultSummary=version.result_summary or {})
            actual = hashlib.sha256(canonical(raw)).hexdigest()
            fields = values.get("fields") if isinstance(values.get("fields"), dict) else {}
            declared = {f["key"] for f in (template.field_schema or []) if isinstance(f,dict) and "key" in f} if template else set()
            projected = {k:v for k,v in fields.items() if k in fields_allowed and k in declared and
                         (type(v) is bool or v in ("customer","laboratory","standard","nonstandard"))}
            entry.update(finalized=bool(rec.status == version.status == "FINALIZED" and rec.finalized_at),
                         reviewed=bool(version.reviewed_at and version.reviewed_by_id and
                                       version.reviewed_by_id == rec.reviewer_id and
                                       rec.creator_id != rec.reviewer_id and version.created_by_id != rec.reviewer_id),
                         integrity=actual == version.content_hash, hash=actual, fields=projected,
                         observations=len([r for r in (values.get("rows") or []) if isinstance(r,dict)
                                           and any(v not in (None, "") for v in r.values())]))
        rows.append(entry)
    return rows, (dict(required=policy.required, minimum=policy.min_finalized_records,
                       templates=policy.required_templates or []) if policy else None)


def collect(report, ctx, actors, token, config, requested):
    from ...functions.stored_files import read_file_bytes
    project = project_for_report(report)
    methods = _methods(report, ctx["standards"])
    docs = []
    for row in ReportAttachment.query.filter_by(report_no=report.report_no, deleted_at=None).filter(
            ReportAttachment.source.in_(("原始记录", "电子原始记录"))).order_by(ReportAttachment.id):
        stored = row.stored_file if row.file_id else None
        blob = read_file_bytes(stored, row.data) if not row.file_id or (stored and stored.status=="active") else None
        digest = hashlib.sha256(blob).hexdigest() if blob else None
        docs.append(dict(id=row.id, sha256=digest, status=row.status, electronic=row.source=="电子原始记录",
                         intact=(stored.sha256==digest) if stored else None))
    doc = db.session.get(ReportDocumentVersion,report.current_document_version_id) if report.current_document_version_id else None
    records, policy = _records(report, project, docs)
    return dict(version=1, reportHash=doc.sha256 if doc and doc.report_no==report.report_no else None,
                documentId=report.current_document_version_id, sampleRef=token(report.sample_no),
                staff=_staff(report, actors, project, methods, _authority_index(config), token), methods=methods,
                instruments=_instruments(report, requested, token),
                records=records, recordPolicy=policy, attachments=docs)


def attach_evidence(ctx, report, config, actors, *, requested=None, mask=None):
    key = config.get("INTEGRATION_EVIDENCE_KEY") or os.getenv("INTEGRATION_EVIDENCE_KEY")
    if not key:
        return
    if len(key) < 32:
        raise ValueError("证据传输密钥长度不足")
    def token(v):
        return hmac.new(key.encode(), str(v).encode(), hashlib.sha256).hexdigest() if v else ""
    with db.session.no_autoflush:
        pack = collect(report, ctx, actors, token, config,
                       requested if requested is not None else ctx.get("equipmentSnapshots") or [])
        if mask:
            for instrument in pack["instruments"]:
                instrument["ref"] = mask(instrument["ref"])
        ctx["evidencePack"] = pack
    ctx["evidenceSignature"] = hmac.new(key.encode(), canonical(ctx), hashlib.sha256).hexdigest()
