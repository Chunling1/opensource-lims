from datetime import datetime
import hashlib
import hmac
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from testkit.app import create_isolated_app
from testkit.factories import ScenarioFactory
from app.extensions import db
from app.models import Report, ReportAttachment, Personnel, StdLibraryItem, EquipmentItem, EquipmentUsageRecord
from app.data_models.eln import ElnOriginalRecord, ElnRecordTemplate, ElnRecordRevision
from app.adapters.eln.completion import _task_revision


def test_source_projection(tmp_path):
    from app.adapters.integrations.evidence import attach_evidence, canonical
    key = secrets.token_hex(32)
    with create_isolated_app(tmp_path, {}).app_context():
        f = ScenarioFactory()
        dep = f.department()
        project, steps = f.project(dep)
        user = f.user(dep, permissions=["testing.data_entry.view"], project_steps=steps)
        reviewer = f.user(dep, project_steps=steps)
        report = Report(report_no="R0", sample_no="S0", department=dep.name, project=project.name,
                        status="待审核", detail={"rawSample":{"testBases":["T-1"]}})
        item = EquipmentItem(archive_no="E", status="正常", certificate_no="TEST-CERT", valid_until="2026-09-01")
        template = ElnRecordTemplate(project_id=project.id, code="A", version="1", name="A",
                                     created_by_id=user.id, config_hash="a"*64, field_schema=[dict(key="samplingSource")])
        db.session.add_all([user, report, template, item, Personnel(code=user.account,test_scope=project.code),
            StdLibraryItem(code="T-1", controlled_no="DOC1", use_depts=dep.name, impl_date="2025-01-01"),
            ReportAttachment(report_no="R0", source="原始记录",name="A.pdf",data=b"example"),
            ReportAttachment(report_no="R1", source="原始记录",name="B.pdf",data=b"wrong")])
        db.session.flush()
        db.session.add(EquipmentUsageRecord(report_no="R0", equipment_id=item.id, sample_no="S0"))
        now = datetime.utcnow()
        row = ElnOriginalRecord(report_no="R0", project_id=project.id, template_id=template.id,
            task_revision=_task_revision(report), external_id="E1", status="FINALIZED",
            creator_id=user.id, reviewer_id=reviewer.id, finalized_at=now)
        db.session.add(row)
        db.session.flush()
        fv = dict(fields=dict(samplingSource="customer", privateNote="secret-value"),rows=[dict(x=1)])
        digest = hashlib.sha256(canonical(dict(fieldValues=fv, resultSummary={}))).hexdigest()
        revision = ElnRecordRevision(record_id=row.id,revision_no=1,status="FINALIZED",field_values=fv,
            content_hash=digest,created_by_id=user.id,reviewed_by_id=reviewer.id,reviewed_at=now)
        db.session.add(revision)
        db.session.commit()
        ctx = dict(standards=["T-1"],equipmentSnapshots=[dict(archiveNo="E")],reportNo="R0")
        attach_evidence(ctx,report,{"INTEGRATION_EVIDENCE_KEY":key},{"tester":user.account})
        signed = ctx.pop("evidenceSignature")
        assert hmac.compare_digest(signed,hmac.new(key.encode(),canonical(ctx),hashlib.sha256).hexdigest())
        pack = ctx["evidencePack"]
        assert all(pack["staff"]["tester"][k] for k in ("active","step","scope","person","methods"))
        assert pack["methods"][0]["controlled"]=="DOC1"
        assert pack["instruments"][0]["used"] and pack["instruments"][0]["sampleMatches"]
        assert len(pack["attachments"])==1 and pack["records"][0]["reviewed"]
        assert pack["records"][0]["integrity"] and pack["records"][0]["linked"]
        assert "secret-value" not in str(pack) and "TEST-CERT" not in str(pack)
        revision.field_values = dict(fields=dict(samplingSource="other"))
        db.session.commit()
        attach_evidence(ctx,report,{"INTEGRATION_EVIDENCE_KEY":key},{"tester":user.account})
        assert not ctx["evidencePack"]["records"][0]["integrity"]
        assert ctx["evidenceSignature"] != signed
        from app.models import OperationAudit
        from datetime import timedelta
        from app.adapters.integrations.verification import prepare_evaluation
        from app.adapters.integrations.compliance_guard import build_compliance_context
        record_file = ReportAttachment.query.filter_by(report_no="R0").one()
        record_file.status = "审核定稿"
        record_file.source = "电子原始记录"
        row.pdf_attachment_id = record_file.id
        row.task_revision = _task_revision(report, at_status="检测录入中")
        template.status = "PUBLISHED"
        template.config_hash = hashlib.sha256(canonical(template.field_schema)).hexdigest()
        revision.field_values = fv
        db.session.commit()

        def verified():
            ctx = build_compliance_context(report, "report_review")
            ctx.update(requestedSeal="CNAS",equipmentSnapshots=[dict(archiveNo="E",status="可用")])
            prepare_evaluation(ctx, report, {"COMPLIANCE_API_BASE_URL":"https://example.invalid",
                                "SECRET_KEY":key, "INTEGRATION_EVIDENCE_KEY":key})
            pack = ctx["evidencePack"]
            assert not ctx["qualificationMatches"]
            assert pack["instruments"][0]["ref"] == ctx["equipmentSnapshots"][0]["archiveNo"] != "E"
            assert ctx["reportNo"] != "R0"
            return pack["records"][0]

        active = verified()
        assert active["linked"] and active["published"] and active["attachment"] == record_file.id
        template.field_schema = [dict(key="other")]
        db.session.commit()
        assert not verified()["published"]
        report.sample_no = "wrong"
        db.session.commit()
        assert not verified()["linked"]
        report.sample_no = "S0"
        db.session.add(OperationAudit(action="report.review.return",object_type="report",object_id="R0",
                                      success=True,created_at=now+timedelta(seconds=1)))
        db.session.commit()
        assert not verified()["linked"]
        db.session.remove()
        db.engine.dispose()
