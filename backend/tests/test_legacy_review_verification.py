"""Legacy review verification & compact test-date display equivalence (D02 / V08)."""
import hashlib
from datetime import datetime, timedelta
import pytest

from app.extensions import db
from app.models import OperationAudit, Report, ReportDocumentContent, ReportDocumentVersion
from app.report_version_consistency import (
    LEGACY_LOCK_ACTION,
    LOCK_DEPLOYED_AT,
    business_revision,
    confirmed_input_snapshot,
    require_reviewed_document,
)
from app.report_documents import snapshot_hash, source_snapshot

pytest_plugins = ('testkit.fixtures',)


def test_legacy_review_proof_verifies_historical_version_and_blocks_tampering(isolated_client, scenario_factory):
    dept = scenario_factory.department(name='历史核验部')
    actor = scenario_factory.user(dept, name='历史审核员')
    report = Report(
        report_no='LEGACY-VER-001',
        sample_no='LV-001',
        entrust_no='WT-LV-001',
        client='历史委托单位',
        project='历史项目',
        department=dept.name,
        status='待批准',
        sample_status='已领取',
        detail={'rawSample': {'sampleName': '历史样品'}},
    )
    db.session.add(report)
    db.session.flush()
    content = ReportDocumentContent(report_no=report.report_no, remarks='合格')
    db.session.add(content)
    db.session.flush()

    snap = source_snapshot(report)
    pdf_bytes = b'%PDF-1.4\n%legacy-reviewed-body'
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    legacy_time = LOCK_DEPLOYED_AT - timedelta(days=2)

    version = ReportDocumentVersion(
        report_no=report.report_no,
        output_kind='official',
        version_no=1,
        profile_code='fallback',
        source_hash=snapshot_hash(snap),
        sha256=digest,
        pdf_data=pdf_bytes,
        snapshot=snap,
        created_by=actor.account,
        created_at=legacy_time - timedelta(minutes=10),
    )
    db.session.add(version)
    db.session.flush()
    report.current_document_version_id = version.id

    audit = OperationAudit(
        action='report.review.pass',
        category='workflow',
        object_type='report',
        object_id=report.report_no,
        user_id=actor.id,
        account=actor.account,
        user_name=actor.name,
        after_data={'currentDocumentVersionId': version.id},
        success=True,
        created_at=legacy_time,
    )
    db.session.add(audit)
    db.session.commit()

    # Valid historical proof passes and optionally logs LEGACY_LOCK_ACTION
    verified = require_reviewed_document(report, version, record_legacy=True, actor=actor)
    assert verified.id == version.id
    lock_row = OperationAudit.query.filter_by(object_id=report.report_no, action=LEGACY_LOCK_ACTION).first()
    assert lock_row is not None

    # Equivalent compact display date for same range does not break input equality
    left = confirmed_input_snapshot({
        'report': {'detail': {}}, 'template': {'profile': {'language': 'CN'}, 'fieldValues': {'TestDate': '2026年11月01日至2026年11月03日'}},
        'attachments': [], 'content': {},
    })
    right = confirmed_input_snapshot({
        'report': {'detail': {}}, 'template': {'profile': {'language': 'CN'}, 'fieldValues': {'TestDate': '2026-11-01至2026-11-03'}},
        'attachments': [], 'content': {},
    })
    assert left == right

    # Actual business modification must be rejected once review is locked
    detail = dict(report.detail or {})
    detail['rawSample'] = {'sampleName': '被篡改样品'}
    report.detail = detail
    db.session.commit()
    with pytest.raises(ValueError, match='审核锁定版本不一致'):
        require_reviewed_document(report, version)
