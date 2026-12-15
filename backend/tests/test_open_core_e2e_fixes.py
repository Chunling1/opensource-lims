"""End-to-end regression suite covering all P0 & P1 Open-LIMS OSS core fixes (E01–E11)."""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
import json
import urllib.error
import urllib.request
from zipfile import ZipFile

import fitz
import pytest

from app import create_app
from app.adapters.integrations.analytics_service import AnalyticsServiceClient, AnalyticsServiceConfig
from app.adapters.integrations.compliance_guard import build_compliance_context
from app.compliance import validate_and_record_acknowledgement
from app.docparser_field_only import (
    entrust_profile_for,
    institution_profile_for,
    profile_for,
    render_entrust,
)
from app.docx_pdf import _allow_libreoffice_fallback, pdf_converter_status
from app.extensions import db
from app.models import EquipmentItem, Entrust, OperationAudit, Permission, Personnel, Report, SystemConfigSetting, User
from app.report_scope import assess_scope
from app.security import issue_token
from config import Config

pytest_plugins = ("testkit.fixtures",)


def _auth_header(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + issue_token(user)}


def _minimal_pdf_bytes(pages: int = 1, label: str = "page") -> bytes:
    doc = fitz.open()
    for idx in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"{label}-{idx + 1}")
    blob = doc.tobytes()
    doc.close()
    return blob


def _fake_docx_bytes() -> bytes:
    buf = BytesIO()
    with ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


class _FakeHttpResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *_args) -> None:
        return None


def _create_entrust(entrust_no: str, dept: str) -> None:
    db.session.add(
        Entrust(
            entrust_no=entrust_no,
            project_name="通用性能测试",
            client="开源委托单位",
            department=dept,
            owner="登记员",
            status="委托完成",
            info={
                "entrustNo": entrust_no,
                "entrustDate": "2026-10-01",
                "projectName": "通用性能测试",
                "client": "开源委托单位",
                "handleDept": dept,
                "handler": "登记员",
            },
        )
    )
    db.session.commit()


def test_e01_schemeless_multi_item_full_workflow_without_calibration_blockers(
    isolated_app, isolated_client, scenario_factory, monkeypatch
):
    """E01 (P0-01 + P0-03): Schemeless multi-item workflow passes review through release."""
    monkeypatch.setattr("app.preview_cache._enqueue", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        "app.docx_pdf.office_to_pdf_wps",
        lambda *_a, **_kw: _minimal_pdf_bytes(4, "entrust"),
    )
    with isolated_app.app_context():
        dept = scenario_factory.department(name="综合材料室")
        proj, steps = scenario_factory.project(dept, name="拉伸强度")
        user = scenario_factory.user(
            dept,
            account="e01_worker",
            name="李工",
            permissions=[
                "entrust.sample_register.view",
                "entrust.contract_review.view",
                "sample.inbound.view",
                "sample.outbound.view",
                "testing.data_entry.view",
                "report.review.view",
                "report.approval.view",
                "report.print.view",
                "report.archive.view",
                "report.release.view",
            ],
            project_steps=steps,
        )
        for action in (
            "report.contract_review.pass",
            "sample.inbound.confirm",
            "sample.outbound.pickup",
            "report.pdf.preview",
            "report.review.pass",
            "report.approval.pass",
            "report.print.pass",
            "report.archive.pass",
            "report.distribution.complete",
        ):
            scenario_factory.grant_action(user, action)
        db.session.add(
            Personnel(
                code="e01_worker",
                name="李工",
                dept="综合材料室",
                permissions="数据录入;审核;批准",
            )
        )
        eq = EquipmentItem(
            archive_no="EQ-NO-CAL-01",
            name="电子试验机",
            dept="综合材料室",
            status="可用",
            period="1年",
            actual_cal_date="",
            valid_until="",
            plan_cal_date="",
        )
        db.session.add(eq)
        _create_entrust("WT-2026-E01", "综合材料室")
        db.session.commit()
        eq_id = eq.id
        hdr = _auth_header(user)

    # 1. Pre-validate multi-item + unlisted item in schemeless mode
    val_resp = isolated_client.post(
        "/api/reports/lib/validate-sample",
        headers=hdr,
        json={
            "schemeCode": "",
            "department": "综合材料室",
            "project": "拉伸强度、氧指数",
            "testBases": ["GB/T 2406.1-2008"],
        },
    )
    assert val_resp.status_code == 200
    assert val_resp.get_json()["data"]["ready"] is True, val_resp.get_json()

    # 2. Create completed schemeless report with multiple items
    create_resp = isolated_client.post(
        "/api/reports/create",
        headers=hdr,
        json={
            "entrustNo": "WT-2026-E01",
            "regState": "登记完成",
            "department": "综合材料室",
            "project": "拉伸强度、氧指数",
            "detail": {
                "rawSample": {
                    "sampleName": "复合材料板",
                    "testDept": "综合材料室",
                    "schemeCode": "",
                    "schemeName": "",
                    "project": "拉伸强度、氧指数",
                    "projectList": ["拉伸强度", "氧指数"],
                    "manualCapabilityItems": ["拉伸强度", "氧指数"],
                    "testBasis": "GB/T 2406.1-2008",
                    "testBases": ["GB/T 2406.1-2008"],
                    "sendDate": "2026-10-02",
                    "seal": "",
                },
                "entrustSnapshot": {
                    "entrustNo": "WT-2026-E01",
                    "projectName": "通用性能测试",
                    "client": "开源委托单位",
                    "info": {"entrustDate": "2026-10-01"},
                },
            },
        },
    )
    assert create_resp.status_code == 200
    c_body = create_resp.get_json()
    assert c_body["code"] == 0, c_body["message"]
    report_no = c_body["data"]["reportNo"]

    # 3. Contract review
    cr_resp = isolated_client.post(
        f"/api/reports/{report_no}/contract-review",
        headers=hdr,
        json={
            "action": "pass",
            "items": {k: True for k in ("tech", "instrument", "env", "method", "personnel", "sample", "basisAuth")},
            "cma": False,
            "cnas": False,
        },
    )
    assert cr_resp.status_code == 200
    assert cr_resp.get_json()["code"] == 0, cr_resp.get_json()["message"]

    # 4. Inbound & pickup
    inb_resp = isolated_client.post(
        f"/api/samples/{report_no}/inbound", headers=hdr, json={"inboundDate": "2026-10-02"}
    )
    assert inb_resp.get_json()["code"] == 0, inb_resp.get_json()
    pck_resp = isolated_client.post(
        f"/api/samples/{report_no}/pickup",
        headers=hdr,
        json={
            "action": "sign",
            "managerId": "e01_worker",
            "managerName": "李工",
            "outTime": "2026-10-03",
            "receiverName": "李工",
            "pickupTime": "2026-10-03",
        },
    )
    assert pck_resp.get_json()["code"] == 0, pck_resp.get_json()

    # 5. Equipment options allow missing calibration in OSS default mode
    eq_resp = isolated_client.get(
        f"/api/reports/{report_no}/equipment-options?intervals="
        + json.dumps([{"start": "2026-10-03", "end": "2026-10-04"}]),
        headers=hdr,
    )
    assert eq_resp.status_code == 200
    eq_rows = eq_resp.get_json()["data"]["rows"]
    assert eq_rows[0]["eligibility"]["selectable"] is True
    assert eq_rows[0]["eligibility"]["code"] == "equipment.missing_dates"

    # 6. Save validated data entry & mock ready preview confirmation
    detail_resp = isolated_client.get(f"/api/reports/{report_no}?view=data_entry", headers=hdr)
    assert detail_resp.status_code == 200
    test_edit_version = detail_resp.get_json()["data"]["testEditVersion"]

    save_resp = isolated_client.put(
        f"/api/reports/{report_no}/testinfo",
        headers=hdr,
        json={
            "testEditVersion": test_edit_version,
            "validateForCompletion": True,
            "standards": ["GB/T 2406.1-2008"],
            "testIntervals": [{"start": "2026-10-03", "end": "2026-10-04"}],
            "equipmentIds": [eq_id],
            "people": {
                "primaryTester1": {"code": "e01_worker", "name": "李工"},
                "reviewer": {"code": "e01_worker", "name": "李工"},
                "approver": {"code": "e01_worker", "name": "李工"},
            },
            "resultStatus": "判定合格",
            "conclusion": "所检项目符合要求",
        },
    )
    assert save_resp.status_code == 200
    assert save_resp.get_json()["code"] == 0, save_resp.get_json()["message"]

    import hashlib
    from app.report_documents import snapshot_hash, source_snapshot

    fake_pdf = _minimal_pdf_bytes(3, "oss-report")
    fake_pdf_hash = hashlib.sha256(fake_pdf).hexdigest()

    def _ready_cached_pdf(report, *_a, **_kw):
        src_hash = snapshot_hash(source_snapshot(report))
        return fake_pdf, {"status": "ready", "sourceHash": src_hash, "pdfHash": fake_pdf_hash}

    monkeypatch.setattr("app.preview_cache.cached_pdf", _ready_cached_pdf)

    prev_resp = isolated_client.get(
        f"/api/reports/{report_no}/complete-preview?view=data_entry",
        headers=hdr,
    )
    assert prev_resp.status_code == 200
    assert prev_resp.mimetype == "application/pdf", prev_resp.get_json()
    receipt_tok = prev_resp.headers.get("X-Report-Preview-Receipt")
    assert receipt_tok

    conf_resp = isolated_client.post(
        f"/api/reports/{report_no}/complete-preview-confirm",
        headers=hdr,
        json={"receipt": receipt_tok},
    )
    assert conf_resp.status_code == 200
    assert conf_resp.get_json()["code"] == 0, conf_resp.get_json()["message"]

    comp_resp = isolated_client.post(f"/api/reports/{report_no}/testinfo-complete", headers=hdr, json={})
    assert comp_resp.status_code == 200
    assert comp_resp.get_json()["code"] == 0, comp_resp.get_json()["message"]

    # Ensure an immutable document version is linked before review -> approve -> offline issue -> archive -> release
    from app.models import ReportDocumentVersion

    with isolated_app.app_context():
        rep = Report.query.filter_by(report_no=report_no).one()
        if not rep.current_document_version_id:
            ver = ReportDocumentVersion(
                report_no=report_no,
                output_kind="official",
                version_no=1,
                status="generated",
                profile_code="oss-standard",
                source_hash="h-e01",
                sha256=fake_pdf_hash,
            )
            db.session.add(ver)
            db.session.flush()
            rep.current_document_version_id = ver.id
            db.session.commit()

    # 7. Review -> Approve -> Offline Issue -> Archive -> Release
    for payload in (
        {"action": "report.review.pass"},
        {"action": "report.approval.pass"},
        {"action": "report.print.pass"},
        {"action": "report.archive.pass"},
        {"action": "report.distribution.complete"},
    ):
        act_resp = isolated_client.post(f"/api/reports/{report_no}/action", headers=hdr, json=payload)
        assert act_resp.status_code == 200, (payload, act_resp.data)
        act_body = act_resp.get_json()
        assert act_body["code"] == 0, (payload, act_body["message"])

    with isolated_app.app_context():
        final_report = Report.query.filter_by(report_no=report_no).one()
        assert final_report.status == "已发放"
        assert final_report.archive_state == "归档完成"


def test_e02_schemeless_draft_reedit_and_derived_do_not_infer_scheme_r(
    isolated_app, isolated_client, scenario_factory
):
    """E02 (P0-02): Re-editing a schemeless LAB-2026R-* draft never turns it into scheme 'R'."""
    with isolated_app.app_context():
        dept = scenario_factory.department(name="物理室")
        user = scenario_factory.user(dept, permissions=["entrust.sample_register.view"])
        _create_entrust("WT-2026-E02", "物理室")
        hdr = _auth_header(user)

    create_resp = isolated_client.post(
        "/api/reports/create",
        headers=hdr,
        json={
            "entrustNo": "WT-2026-E02",
            "regState": "登记中",
            "department": "物理室",
            "project": "拉伸强度",
            "detail": {
                "rawSample": {
                    "sampleName": "原始样品",
                    "schemeMode": "none",
                    "schemeCode": "",
                    "schemeName": "",
                    "testDept": "物理室",
                    "projectList": ["拉伸强度"],
                    "testBases": ["GB/T 1040.1-2018"],
                    "sendDate": "2026-10-02",
                },
                "entrustSnapshot": {"entrustNo": "WT-2026-E02", "info": {"entrustDate": "2026-10-01"}},
            },
        },
    )
    created_data = create_resp.get_json()["data"]
    report_no = created_data["reportNo"]
    edit_version = created_data["editVersion"]
    assert f"-{date.today().year}R-" in report_no

    edit_resp = isolated_client.put(
        f"/api/reports/{report_no}/edit",
        headers=hdr,
        json={
            "editVersion": edit_version,
            "fullDetail": {
                "summary": [{"title": "送样信息", "fields": [["样品名称", "修改后样品"]]}],
                "rawSample": {
                    "sampleName": "修改后样品",
                    "schemeMode": "none",
                    "schemeCode": "",
                    "schemeName": "",
                    "testDept": "物理室",
                    "projectList": ["拉伸强度"],
                    "testBases": ["GB/T 1040.1-2018"],
                    "sendDate": "2026-10-02",
                },
            },
        },
    )
    assert edit_resp.status_code == 200
    assert edit_resp.get_json()["code"] == 0, edit_resp.get_json()["message"]

    with isolated_app.app_context():
        r = Report.query.filter_by(report_no=report_no).one()
        assert r.detail["rawSample"]["schemeMode"] == "none"
        assert r.detail["rawSample"]["schemeCode"] == ""

    comp_resp = isolated_client.post(
        f"/api/reports/{report_no}/sample-reg", headers=hdr, json={"action": "complete"}
    )
    assert comp_resp.status_code == 200
    assert comp_resp.get_json()["code"] == 0, comp_resp.get_json()["message"]

    # Derived report from schemeless source keeps schemeCode empty
    from app.derived_registration import lock_source_scheme

    with isolated_app.app_context():
        src = Report.query.filter_by(report_no=report_no).one()
        derived_detail = {"rawSample": {"schemeCode": "", "schemeName": "", "testDept": "物理室"}}
        err = lock_source_scheme(src, derived_detail)
        assert err is None
        assert derived_detail["rawSample"]["schemeMode"] == "none"
        assert derived_detail["rawSample"]["schemeCode"] == ""


def test_e03_equipment_calibration_notice_in_oss_and_blocked_when_compliance_enabled(
    isolated_app, isolated_client, scenario_factory, monkeypatch
):
    """E03 (P0-03): Missing/expired calibration is selectable in OSS mode, blocked when Service 3 is on."""
    with isolated_app.app_context():
        dept = scenario_factory.department(name="力学室")
        user = scenario_factory.user(dept, permissions=["testing.data_entry.view"])
        eq_missing = EquipmentItem(archive_no="EQ-MISS", name="缺校准设备", dept="力学室", status="可用")
        eq_disabled = EquipmentItem(archive_no="EQ-OFF", name="停用设备", dept="力学室", status="停用")
        report = Report(
            report_no="LAB-2026R-0301",
            sample_no="2026R-0301",
            department="力学室",
            project="拉伸强度",
            status="检测录入中",
            sample_status="已领取",
            detail={"rawSample": {"schemeMode": "none", "schemeCode": ""}},
        )
        db.session.add_all([eq_missing, eq_disabled, report])
        db.session.commit()
        hdr = _auth_header(user)

    oss_resp = isolated_client.get(
        "/api/reports/LAB-2026R-0301/equipment-options?intervals="
        + json.dumps([{"start": "2026-10-01", "end": "2026-10-02"}]),
        headers=hdr,
    )
    by_no = {row["archiveNo"]: row for row in oss_resp.get_json()["data"]["rows"]}
    assert by_no["EQ-MISS"]["eligibility"]["selectable"] is True
    assert by_no["EQ-MISS"]["eligibility"]["level"] == "notice"
    assert by_no["EQ-OFF"]["eligibility"]["selectable"] is False

    monkeypatch.setitem(isolated_app.config, "COMPLIANCE_API_BASE_URL", "http://127.0.0.1:5202")
    svc_resp = isolated_client.get(
        "/api/reports/LAB-2026R-0301/equipment-options?intervals="
        + json.dumps([{"start": "2026-10-01", "end": "2026-10-02"}]),
        headers=hdr,
    )
    svc_by_no = {row["archiveNo"]: row for row in svc_resp.get_json()["data"]["rows"]}
    assert svc_by_no["EQ-MISS"]["eligibility"]["selectable"] is False
    assert svc_by_no["EQ-MISS"]["eligibility"]["level"] == "block"


def test_e04_sync_feed_jwt_and_compliance_evaluate_scope(
    isolated_app, isolated_client, scenario_factory
):
    """E04 (P0-04): Sync-feed uses token_user + role checks; compliance/evaluate enforces report & stage scope."""
    with isolated_app.app_context():
        dept_a = scenario_factory.department(name="A室")
        dept_b = scenario_factory.department(name="B室")
        admin_user = scenario_factory.user(dept_a, account="admin_alpha", role_key="admin")
        plain_user = scenario_factory.user(dept_b, account="worker_beta", role_key="inspector")
        scoped_reviewer = scenario_factory.user(
            dept_a, account="rev_alpha", permissions=["report.review.view"]
        )
        db.session.add(
            Report(
                report_no="LAB-2026R-0401",
                sample_no="2026R-0401",
                department="B室",
                status="待审核",
                detail={"rawSample": {"schemeMode": "none", "schemeCode": ""}},
            )
        )
        db.session.commit()
        admin_hdr = _auth_header(admin_user)
        plain_hdr = _auth_header(plain_user)
        rev_a_hdr = _auth_header(scoped_reviewer)
        admin_id = admin_user.id

    assert isolated_client.get("/api/integrations/sync-feed/reports", headers=admin_hdr).status_code == 200
    assert isolated_client.get("/api/integrations/sync-feed/events", headers=admin_hdr).status_code == 200
    assert isolated_client.get("/api/integrations/sync-feed/reports", headers=plain_hdr).status_code == 403

    with isolated_app.app_context():
        db.session.get(User, admin_id).enabled = False
        db.session.commit()
    assert isolated_client.get("/api/integrations/sync-feed/reports", headers=admin_hdr).status_code == 401

    assert (
        isolated_client.post(
            "/api/integrations/compliance/evaluate",
            headers=rev_a_hdr,
            json={"reportNo": "LAB-2026R-0401", "stage": "bad_stage"},
        ).status_code
        == 400
    )
    assert (
        isolated_client.post(
            "/api/integrations/compliance/evaluate",
            headers=rev_a_hdr,
            json={"reportNo": "LAB-2026R-0401", "stage": "report_review"},
        ).status_code
        == 403
    )


def test_e05_engineering_entrust_preview_aligns_with_slim_product_page_count(
    isolated_app, isolated_client, scenario_factory, monkeypatch
):
    """E05 (P1-01): Engineering entrust falls back to local product (4 pages) without 3-page failure."""
    with isolated_app.app_context():
        dept = scenario_factory.department(name="工程室")
        user = scenario_factory.user(dept, permissions=["entrust.sample_register.view"])
        db.session.commit()
        hdr = _auth_header(user)

    monkeypatch.setattr("app.preview_cache._enqueue", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        "app.docx_pdf.office_to_pdf_wps",
        lambda *_a, **_kw: _minimal_pdf_bytes(4, "entrust"),
    )
    resp = isolated_client.post(
        "/api/samples/entrust-preview",
        headers=hdr,
        json={
            "templateKind": "engineering",
            "reportNo": "",
            "entrustNo": "WT-2026-E05",
            "department": "工程室",
            "summary": [],
            "entrustSnapshot": {
                "entrustNo": "WT-2026-E05",
                "client": "示例单位",
                "projectName": "工程测试",
                "projectType": "工程检测",
                "info": {"entrustDate": "2026-10-01"},
            },
            "rawSample": {"sampleName": "工程样品", "centerPrefix": "LAB", "testDept": "工程室"},
        },
    )
    assert resp.status_code == 200
    assert resp.mimetype == "application/pdf", resp.get_json()
    assert resp.headers.get("X-Template-Kind") == "product"
    assert resp.headers.get("X-Expected-Pages") == "4"


def test_e06_custom_center_prefix_renders_templates_and_exposes_status(
    isolated_app, isolated_client, scenario_factory, monkeypatch
):
    """E06 (P1-02): Custom OPENLIMS_DEFAULT_CENTER_PREFIX works end-to-end across status & docparser."""
    monkeypatch.setenv("OPENLIMS_DEFAULT_CENTER_PREFIX", "OPENLAB")
    with isolated_app.app_context():
        dept = scenario_factory.department(name="自定义室")
        user = scenario_factory.user(dept)
        report = Report(
            report_no="OPENLAB-2026R-0601",
            sample_no="2026R-0601",
            department="自定义室",
            project="力学性能",
            detail={"rawSample": {"centerPrefix": "OPENLAB", "sampleName": "测试件", "seal": ""}},
        )
        entrust = Entrust(
            entrust_no="WT-2026-E06",
            project_name="自定义前缀测试",
            client="示例客户端",
            department="自定义室",
            owner="登记员",
            status="委托完成",
            info={"entrustNo": "WT-2026-E06", "entrustDate": "2026-10-01"},
        )
        db.session.commit()
        hdr = _auth_header(user)
        p = profile_for(report)
        assert p["center"] == "OPENLAB"
        inst = institution_profile_for("OPENLAB")
        assert inst["centerName"] == ""
        ep = entrust_profile_for(entrust, report, "engineering")
        assert ep["center"] == "OPENLAB"
        assert ep["kind"] == "product"
        blob, _audit = render_entrust(entrust, report, "product")
        assert len(blob) > 100

    status_resp = isolated_client.get("/api/integrations/status", headers=hdr)
    assert status_resp.status_code == 200
    assert status_resp.get_json()["data"]["lab"]["defaultCenterPrefix"] == "OPENLAB"


def test_e07_auto_bootstrap_false_does_not_force_esign_on_offline_issue(tmp_path):
    """E07 (P1-03): App created with AUTO_BOOTSTRAP=False defaults ESIGN_REQUIRED_FOR_ISSUANCE=False."""

    class NoBootstrapConfig(Config):
        TESTING = True
        PROD = False
        AUTO_BOOTSTRAP = False
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(tmp_path / "noboot.db")
        STORAGE_ROOT = str(tmp_path / "storage")
        JWT_SECRET = "no-bootstrap-secret-at-least-thirty-two-bytes"
        JWT_SECRET_IS_DEFAULT = False

    # First initialize tables cleanly with empty esign_config row
    app_pre = create_app(NoBootstrapConfig)
    with app_pre.app_context():
        db.create_all()
        db.session.add(SystemConfigSetting(key="esign_config", value_json={}))
        db.session.commit()

    app_no_boot = create_app(NoBootstrapConfig)
    assert app_no_boot.config["ESIGN_REQUIRED_FOR_ISSUANCE"] is False


def test_e08_malformed_compliance_200_response_fails_closed(isolated_app, monkeypatch):
    """E08 (P1-04): Empty `{}` or malformed HTTP 200 from Compliance Guard never passes through."""
    monkeypatch.setitem(isolated_app.config, "COMPLIANCE_API_BASE_URL", "http://127.0.0.1:5202")
    monkeypatch.setitem(isolated_app.config, "COMPLIANCE_API_FAILURE_MODE", "fail_closed")

    def empty_200_opener(*_args, **_kwargs):
        class _Opener:
            def open(self, req, timeout=10):
                return _FakeHttpResponse(b"{}")

        return _Opener()

    monkeypatch.setattr(urllib.request, "build_opener", empty_200_opener)
    with isolated_app.app_context():
        user = User(account="e08_u", name="审核员", password_hash="x", enabled=True)
        report = Report(
            report_no="LAB-2026R-0801",
            sample_no="2026R-0801",
            department="检测室",
            detail={"rawSample": {"seal": "CNAS"}},
        )
        with pytest.raises(ValueError, match="不能确认绕过"):
            validate_and_record_acknowledgement(report, user, "contract_review", {})


def test_e09_compliance_context_includes_qualification_and_normalizes_equipment():
    """E09 (P1-05): Compliance payload forwards qualificationMatches/location and normalizes snapshots."""
    report = Report(
        report_no="LAB-2026R-0901",
        entrust_no="WT-2026-E09",
        department="物理室",
        project="拉伸强度",
        detail={
            "rawSample": {
                "seal": "CMA+CNAS",
                "locationId": "loc-1",
                "testLocation": "实验楼301",
                "isOnsiteTesting": True,
                "externalQualifications": [{"id": "cap-1", "itemName": "拉伸强度"}],
            },
            "checkInput": {
                "equipmentSnapshots": [
                    {"id": 1, "archiveNo": "EQ-1", "period": "长期", "planCalDate": ""}
                ]
            },
        },
    )
    ctx = build_compliance_context(report, "contract_review")
    assert ctx["locationId"] == "loc-1"
    assert ctx["testLocation"] == "实验楼301"
    assert ctx["isOnsiteTesting"] is True
    assert ctx["qualificationMatches"][0]["id"] == "cap-1"
    assert ctx["equipmentSnapshots"][0]["longTerm"] is True
    assert ctx["equipmentSnapshots"][0]["status"] == "正常"


def test_e10_analytics_chinese_header_and_sync_feed_events(
    isolated_app, isolated_client, scenario_factory, monkeypatch
):
    """E10 (P1-06 + P1-07): Chinese departments encode safely in X-LIMS-Scope and /sync-feed/events paginates."""
    cfg = AnalyticsServiceConfig(base_url="http://127.0.0.1:5203", api_key="k")
    client_svc = AnalyticsServiceClient(cfg)

    def capture_opener(*_args, **_kwargs):
        class _Opener:
            def open(self, req, timeout=15):
                raw_header = req.get_header("X-lims-scope")
                raw_header.encode("latin-1")  # Must not raise UnicodeEncodeError in http.client
                assert json.loads(raw_header)["departments"] == ["材料物理室"]
                return _FakeHttpResponse(b'{"items": []}')

        return _Opener()

    monkeypatch.setattr(urllib.request, "build_opener", capture_opener)
    client_svc.report_summary(scope={"account": "u1", "orgWide": False, "departments": ["材料物理室"]})

    with isolated_app.app_context():
        dept = scenario_factory.department(name="材料物理室")
        admin = scenario_factory.user(dept, account="e10_admin", role_key="admin")
        db.session.add(
            Report(
                report_no="LAB-2026R-1001",
                sample_no="2026R-1001",
                department="材料物理室",
                status="待审核",
            )
        )
        db.session.add(
            OperationAudit(
                category="report",
                action="report.review.pass",
                object_type="report",
                object_id="LAB-2026R-1001",
                account="e10_admin",
                user_name="管理员",
                after_data={"note": "pass"},
            )
        )
        db.session.commit()
        hdr = _auth_header(admin)

    ev_resp = isolated_client.get("/api/integrations/sync-feed/events?cursor=0&limit=10", headers=hdr)
    assert ev_resp.status_code == 200
    ev_data = ev_resp.get_json()["data"]
    assert ev_data["count"] >= 1
    assert ev_data["items"][-1]["reportNo"] == "LAB-2026R-1001"


def test_e11_not_evaluated_scope_state_and_pdf_converter_status(
    isolated_app, isolated_client, scenario_factory, monkeypatch
):
    """E11 (P1-08 + P1-09): OSS assess_scope returns not_evaluated and LibreOffice fallback auto-enables."""
    r = Report(report_no="LAB-2026R-1101", department="物理室", detail={"rawSample": {"seal": "CMA"}})
    assert assess_scope(r)["state"] == "not_evaluated"
    assert assess_scope(r)["computedState"] == "not_evaluated"

    monkeypatch.delenv("ALLOW_LIBREOFFICE_FALLBACK", raising=False)
    monkeypatch.delenv("WPS_SERVICE_URL", raising=False)
    monkeypatch.delenv("WPS_CONVERT_CMD", raising=False)
    monkeypatch.setattr("app.docx_pdf._wps", lambda: None)
    assert _allow_libreoffice_fallback() is True

    monkeypatch.setenv("ALLOW_LIBREOFFICE_FALLBACK", "0")
    assert _allow_libreoffice_fallback() is False

    with isolated_app.app_context():
        dept = scenario_factory.department(name="物理室")
        user = scenario_factory.user(dept)
        db.session.commit()
        hdr = _auth_header(user)

    status = pdf_converter_status()
    assert "engine" in status and "ready" in status
    resp = isolated_client.get("/api/integrations/status", headers=hdr)
    assert resp.status_code == 200
    assert "pdfConverter" in resp.get_json()["data"]
