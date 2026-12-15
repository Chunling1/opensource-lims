"""Integration tests for Open-Core slim templates, pass-through compliance, and 4 service adapters."""

from __future__ import annotations

import base64
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
import urllib.error
import urllib.request

from docx import Document
import pytest

from app.adapters.integrations.compliance_guard import build_compliance_context
from app.compliance import build_compliance_preflight
from app.docparser_field_only import entrust_profile_for, profile_for
from app.document_module import (
    render_entrust,
    render_issuance_record,
    render_report,
    verify_vendor,
)
from app.document_template_catalog import template_catalog
from app.extensions import db
from app.models import Entrust, Report
from app.security import issue_token

pytest_plugins = ("testkit.fixtures",)


class _FakeResponse:
    def __init__(self, body: bytes, content_type: str = "application/json", status: int = 200) -> None:
        self._body = body
        self.headers = {"Content-Type": content_type}
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _auth_header(user) -> dict[str, str]:
    return {"Authorization": "Bearer " + issue_token(user)}


def _minimal_docx_bytes(text: str = "Remote Template") -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_oss_retains_only_two_builtin_templates_and_renders_cleanly(isolated_app):
    tpl_dir = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "vendor_docparser_20260911"
        / "assets"
        / "templates"
    )
    docx_files = sorted(p.name for p in tpl_dir.glob("*.docx"))
    assert docx_files == [
        "LAB-Entrust-4204d-Standard-202601_tpl.docx",
        "LAB-Report-Product-CN-Standard-202609_tpl.docx",
    ]
    assert verify_vendor()

    catalog = template_catalog()
    assert len(catalog["entrusts"]) == 1
    assert len(catalog["reports"]) == 1

    with isolated_app.app_context():
        entrust = Entrust(entrust_no="E-SLIM-001", project_name="工程常规检测")
        report = Report(
            report_no="LAB-SLIM-001",
            sample_no="S-SLIM-001",
            entrust_no="E-SLIM-001",
            department="检测一室",
            project="常规项目",
            report_kind="english",
            detail={"rawSample": {"reportType": "校准证书", "reportFormat": "双页"}},
        )
        entrust_sel = entrust_profile_for(entrust, report=report, requested_kind="engineering-extended")
        assert entrust_sel["filename"] == "LAB-Entrust-4204d-Standard-202601_tpl.docx"
        report_sel = profile_for(report)
        assert report_sel["filename"] == "LAB-Report-Product-CN-Standard-202609_tpl.docx"
        assert report_sel["kind"] == "product"
        assert report_sel["language"] == "CN"

        entrust_blob, _ = render_entrust(entrust_sel, {"Client": "开源测试客户", "SampleName": "保温板"})
        assert entrust_blob[:2] == b"PK"
        report_blob, _ = render_report(
            report_sel,
            {"ReportNo": "LAB-SLIM-001", "SampleName": "保温板", "Conclusion": "样品所检项目合格"},
        )
        assert report_blob[:2] == b"PK"

        issuance_blob, issuance_audit = render_issuance_record(
            "engineering",
            [{"no": "LAB-SLIM-001", "au": "受检单位", "nam": "保温板", "cli": "开源测试客户", "qty": "2"}],
        )
        assert issuance_blob[:2] == b"PK"
        assert issuance_audit["source"] == "local"


def test_integrations_status_reports_all_four_service_slots(isolated_app, isolated_client, scenario_factory):
    with isolated_app.app_context():
        dept = scenario_factory.department(name="集成状态测试室")
        user = scenario_factory.user(dept, permissions=["entrust.registration.view"])
        db.session.commit()
        hdr = _auth_header(user)

    resp = isolated_client.get("/api/integrations/status", headers=hdr)
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["qualification"]["enabled"] is False
    assert data["template"]["enabled"] is False
    assert data["template"]["localTemplatesCount"] == 2
    assert data["compliance"]["enabled"] is False
    assert data["compliance"]["mode"] == "disabled"
    assert data["analytics"]["enabled"] is False
    assert data["analytics"]["syncFeedEnabled"] is True


def test_template_service_proxy_and_remote_render(isolated_app, isolated_client, scenario_factory, monkeypatch):
    with isolated_app.app_context():
        dept = scenario_factory.department(name="模板服务测试室")
        user = scenario_factory.user(dept, permissions=["entrust.registration.view"])
        db.session.commit()
        hdr = _auth_header(user)

    remote_docx = _minimal_docx_bytes("External Template v2")
    monkeypatch.setitem(isolated_app.config, "TEMPLATE_API_BASE_URL", "http://127.0.0.1:5201")
    monkeypatch.setitem(isolated_app.config, "TEMPLATE_API_KEY", "tpl-secret-key")

    def fake_opener(*_args, **_kwargs):
        class _Opener:
            def open(self, req, timeout=10):
                assert req.get_header("Authorization") == "Bearer tpl-secret-key"
                if req.full_url.endswith("/api/templates"):
                    return _FakeResponse(
                        json.dumps({"templates": [{"id": "tpl-eng-en", "name": "Engineering EN"}]}).encode("utf-8")
                    )
                if req.full_url.endswith("/api/templates/render"):
                    return _FakeResponse(
                        json.dumps({
                            "templateId": "tpl-eng-en",
                            "contentBase64": base64.b64encode(remote_docx).decode("ascii"),
                        }).encode("utf-8")
                    )
                raise AssertionError(f"unexpected url: {req.full_url}")
        return _Opener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_opener)

    list_resp = isolated_client.get("/api/integrations/templates", headers=hdr)
    assert list_resp.status_code == 200
    assert list_resp.get_json()["data"]["source"] == "remote"
    assert list_resp.get_json()["data"]["templates"][0]["id"] == "tpl-eng-en"

    with isolated_app.app_context():
        blob, audit = render_report({"kind": "engineering", "language": "EN"}, {"ReportNo": "R-01"})
        assert blob == remote_docx
        assert audit["source"] == "remote"
        assert audit["templateId"] == "tpl-eng-en"


def test_compliance_oss_passthrough_and_remote_guard(isolated_app, isolated_client, scenario_factory, monkeypatch):
    with isolated_app.app_context():
        dept = scenario_factory.department(name="合规测试室")
        proj, steps = scenario_factory.project(dept, name="自由项目名称")
        reviewer = scenario_factory.user(
            dept,
            permissions=[
                "entrust.contract_review.view",
                "report.review.view",
                "report.approval.view",
            ],
            project_steps=steps,
        )
        for code in ("report.contract_review.pass", "report.review.pass", "report.approval.pass"):
            scenario_factory.grant_action(reviewer, code)
        db.session.flush()
        hdr = _auth_header(reviewer)
        report = Report(
            report_no="LAB-COMP-001",
            sample_no="S-COMP-001",
            entrust_no="E-COMP-001",
            department="合规测试室",
            project=proj.name,
            status="待合同评审",
            sample_reg_state="登记完成",
            detail={
                "rawSample": {
                    "seal": "CMA+CNAS",
                    "testBasis": "UNLISTED-STD-999",
                    "entrustDate": "2026-10-01",
                },
                "checkInput": {
                    "standard": "UNLISTED-STD-999",
                    "instrument": "未入库仪器",
                    "testStartDate": "2026-10-01",
                    "testDate": "2026-10-02",
                    "validatedForCompletion": True,
                    "equipmentIds": [],
                },
            },
        )
        db.session.add(report)
        db.session.commit()

        # Default OSS mode: completely skips compliance checks
        oss_preflight = build_compliance_preflight(report, "contract_review")
        assert oss_preflight["ready"] is True
        assert oss_preflight["required"] is False
        assert oss_preflight["mode"] == "disabled"
        assert oss_preflight["finalSeal"] == "CMA+CNAS"

    cr_resp = isolated_client.post(
        "/api/reports/LAB-COMP-001/contract-review",
        headers=hdr,
        json={
            "action": "pass",
            "items": {k: True for k in ("tech", "instrument", "env", "method", "personnel", "sample", "basisAuth")},
            "cma": False,
            "cnas": False,
        },
    )
    assert cr_resp.status_code == 200
    assert cr_resp.get_json()["code"] == 0

    # Remote Compliance Guard (Service 3): blocks on hardBlocker and strips/requires opinion on ACK
    monkeypatch.setitem(isolated_app.config, "COMPLIANCE_API_BASE_URL", "http://127.0.0.1:5202")
    monkeypatch.setitem(isolated_app.config, "COMPLIANCE_API_KEY", "comp-secret-key")
    monkeypatch.setitem(isolated_app.config, "COMPLIANCE_API_FAILURE_MODE", "fail_closed")

    def fake_guard_opener(*_args, **_kwargs):
        class _Opener:
            def open(self, req, timeout=10):
                body = json.loads(req.data.decode("utf-8"))
                assert body["reportNo"] == "LAB-COMP-001"
                assert body["requestedSeal"] == "CMA+CNAS"
                return _FakeResponse(
                    json.dumps({
                        "required": True,
                        "stage": body["stage"],
                        "preflightVersion": "remote-ver-001",
                        "policyVersion": "cnas-cl01-v1",
                        "requestedSeal": "CMA+CNAS",
                        "finalSeal": "CMA+CNAS",
                        "hardBlockers": [{
                            "id": "eq-expired",
                            "category": "instrument_validity",
                            "title": "仪器有效期不足",
                            "message": "干燥箱检定过期",
                            "hardBlocker": True,
                            "acknowledgeable": False,
                        }],
                        "issues": [{
                            "id": "eq-expired",
                            "category": "instrument_validity",
                            "title": "仪器有效期不足",
                            "message": "干燥箱检定过期",
                            "hardBlocker": True,
                            "acknowledgeable": False,
                        }],
                        "requiresOpinion": False,
                        "ready": False,
                        "mode": "remote",
                    }).encode("utf-8")
                )
        return _Opener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_guard_opener)
    eval_resp = isolated_client.post(
        "/api/integrations/compliance/evaluate",
        headers=hdr,
        json={"reportNo": "LAB-COMP-001", "stage": "report_review"},
    )
    assert eval_resp.status_code == 200
    eval_data = eval_resp.get_json()["data"]
    assert eval_data["ready"] is False
    assert eval_data["mode"] == "remote"
    assert eval_data["finalSeal"] == "CMA+CNAS"
    assert eval_data["hardBlockers"][0]["category"] == "instrument_validity"

    # Fail-closed when Compliance Guard is unreachable
    def fake_down_opener(*_args, **_kwargs):
        class _Opener:
            def open(self, req, timeout=10):
                raise urllib.error.URLError("connection refused")
        return _Opener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_down_opener)
    with isolated_app.app_context():
        r = Report.query.filter_by(report_no="LAB-COMP-001").first()
        ctx = build_compliance_context(r, "report_approval")
        assert ctx["reportNo"] == "LAB-COMP-001"
        down_res = build_compliance_preflight(r, "report_approval")
        assert down_res["ready"] is False
        assert down_res["mode"] == "remote_unavailable"
        assert down_res["hardBlockers"][0]["category"] == "compliance_service_unavailable"


def test_analytics_proxy_and_sync_feed_reports(isolated_app, isolated_client, scenario_factory, monkeypatch):
    with isolated_app.app_context():
        dept = scenario_factory.department(name="热工检验室")
        user = scenario_factory.user(dept, account="u_workload", name="张三")
        hdr = _auth_header(user)
        for idx in range(1, 4):
            db.session.add(Report(
                report_no=f"LAB-SYNC-00{idx}",
                sample_no=f"S-SYNC-00{idx}",
                entrust_no="E-SYNC-001",
                department="热工检验室",
                project="门窗三性",
                status="已归档" if idx < 3 else "检测录入中",
                owner="张三",
                created_at=datetime(2026, 10, idx),
                detail={
                    "rawSample": {"seal": "CNAS", "testBasis": "GB/T 7106-2019"},
                    "checkInput": {
                        "people": {
                            "primaryTester1": {"code": "u_workload", "name": "张三"},
                            "reviewer": {"code": "u_rev", "name": "李四"},
                        }
                    },
                },
            ))
        db.session.commit()

    # Sync feed requires valid bearer token
    unauth = isolated_client.get("/api/integrations/sync-feed/reports")
    assert unauth.status_code == 401

    monkeypatch.setitem(isolated_app.config, "SYNC_FEED_API_KEY", "sync-token-123")
    wrong = isolated_client.get(
        "/api/integrations/sync-feed/reports",
        headers={"Authorization": "Bearer wrong"},
    )
    assert wrong.status_code == 401

    page1 = isolated_client.get(
        "/api/integrations/sync-feed/reports?cursor=0&limit=2",
        headers={"Authorization": "Bearer sync-token-123"},
    )
    assert page1.status_code == 200
    d1 = page1.get_json()["data"]
    assert d1["count"] == 2
    assert d1["hasMore"] is True
    assert d1["items"][0]["actors"]["tester"] == "u_workload"

    page2 = isolated_client.get(
        f"/api/integrations/sync-feed/reports?cursor={d1['cursor']}&limit=2",
        headers={"Authorization": "Bearer sync-token-123"},
    )
    assert page2.status_code == 200
    d2 = page2.get_json()["data"]
    assert d2["count"] == 1
    assert d2["hasMore"] is False

    # Analytics disabled returns clean empty payload
    disabled_resp = isolated_client.get("/api/integrations/analytics/reports/summary", headers=hdr)
    assert disabled_resp.status_code == 200
    assert disabled_resp.get_json()["data"]["enabled"] is False

    # Analytics enabled injects department scope & maps upstream 401 -> 502
    monkeypatch.setitem(isolated_app.config, "ANALYTICS_API_BASE_URL", "http://127.0.0.1:5203")
    monkeypatch.setitem(isolated_app.config, "ANALYTICS_API_KEY", "ana-secret-key")

    def fake_analytics_opener(*_args, **_kwargs):
        class _Opener:
            def open(self, req, timeout=15):
                scope = json.loads(req.get_header("X-lims-scope"))
                assert scope["account"] == "u_workload"
                assert scope["orgWide"] is False
                assert scope["departments"] == ["热工检验室"]
                return _FakeResponse(
                    json.dumps({"items": [{"account": "u_workload", "completedCount": 2}]}).encode("utf-8")
                )
        return _Opener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_analytics_opener)
    ok_resp = isolated_client.get("/api/integrations/analytics/workload/personnel?month=2026-10", headers=hdr)
    assert ok_resp.status_code == 200
    ok_data = ok_resp.get_json()["data"]
    assert ok_data["source"] == "remote"
    assert ok_data["items"][0]["completedCount"] == 2

    def fake_401_opener(*_args, **_kwargs):
        class _Opener:
            def open(self, req, timeout=15):
                raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None, None)
        return _Opener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_401_opener)
    bad_resp = isolated_client.get("/api/integrations/analytics/reports/summary", headers=hdr)
    assert bad_resp.status_code == 502
