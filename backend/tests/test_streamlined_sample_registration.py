"""Tests for streamlined open-core sample registration and relaxed validation."""

from __future__ import annotations

from datetime import date
import re

from app.extensions import db
from app.models import Entrust, Report
from app.security import issue_token

pytest_plugins = ("testkit.fixtures",)


def _auth_header(user) -> dict[str, str]:
    return {"Authorization": "Bearer " + issue_token(user)}


def _create_completed_entrust(entrust_no: str, dept: str) -> None:
    db.session.add(
        Entrust(
            entrust_no=entrust_no,
            project_name="通用性能委托检测",
            client="开源测试委托单位",
            department=dept,
            owner="登记员",
            status="委托完成",
            info={
                "entrustNo": entrust_no,
                "entrustDate": "2026-10-01",
                "projectName": "通用性能委托检测",
                "client": "开源测试委托单位",
                "handleDept": dept,
                "handler": "登记员",
            },
        )
    )
    db.session.commit()


def test_streamlined_create_without_scheme_judge_location_or_prefix(
    isolated_app, isolated_client, scenario_factory
):
    with isolated_app.app_context():
        dept = scenario_factory.department(name="材料物理室")
        user = scenario_factory.user(
            dept,
            permissions=[
                "entrust.sample_register.view",
                "entrust.contract_review.view",
            ],
        )
        _create_completed_entrust("WT-2026-8001", "材料物理室")
        hdr = _auth_header(user)

    resp = isolated_client.post(
        "/api/reports/create",
        headers=hdr,
        json={
            "entrustNo": "WT-2026-8001",
            "regState": "登记完成",
            "department": "材料物理室",
            "project": "氧指数",
            "detail": {
                "rawSample": {
                    "sampleName": "阻燃板材",
                    "testDept": "材料物理室",
                    "project": "氧指数",
                    "projectList": ["氧指数"],
                    "testBasis": "GB/T 2406.1-2008",
                    "testBases": ["GB/T 2406.1-2008"],
                    "sendDate": "2026-10-02",
                    "seal": "CNAS",
                },
                "entrustSnapshot": {
                    "entrustNo": "WT-2026-8001",
                    "projectName": "通用性能委托检测",
                    "client": "开源测试委托单位",
                    "info": {"entrustDate": "2026-10-01"},
                },
            },
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0, body["message"]
    row = body["data"]
    year = date.today().year
    assert re.fullmatch(rf"LAB-{year}R-\d{{4}}", row["reportNo"])
    assert row["status"] == "待合同评审"
    assert row["sampleRegState"] == "登记完成"

    with isolated_app.app_context():
        saved = Report.query.filter_by(report_no=row["reportNo"]).first()
        assert saved is not None
        assert saved.detail["rawSample"]["centerPrefix"] == "LAB"


def test_streamlined_draft_then_complete_and_respects_custom_center_prefix(
    isolated_app, isolated_client, scenario_factory, monkeypatch
):
    monkeypatch.setenv("OPENLIMS_DEFAULT_CENTER_PREFIX", "OPENLAB")
    with isolated_app.app_context():
        dept = scenario_factory.department(name="综合检测室")
        user = scenario_factory.user(
            dept,
            permissions=["entrust.sample_register.view"],
        )
        _create_completed_entrust("WT-2026-8002", "综合检测室")
        hdr = _auth_header(user)

    create_resp = isolated_client.post(
        "/api/reports/create",
        headers=hdr,
        json={
            "entrustNo": "WT-2026-8002",
            "regState": "登记中",
            "department": "综合检测室",
            "project": "拉伸强度",
            "detail": {
                "rawSample": {
                    "sampleName": "复合材料样件",
                    "testDept": "综合检测室",
                    "projectList": ["拉伸强度"],
                    "testBases": ["GB/T 1040.1-2018"],
                    "sendDate": "2026-10-03",
                },
                "entrustSnapshot": {
                    "entrustNo": "WT-2026-8002",
                    "projectName": "通用性能委托检测",
                    "client": "开源测试委托单位",
                    "info": {"entrustDate": "2026-10-01"},
                },
            },
        },
    )
    assert create_resp.status_code == 200
    draft_body = create_resp.get_json()
    assert draft_body["code"] == 0, draft_body["message"]
    report_no = draft_body["data"]["reportNo"]
    assert report_no.startswith(f"OPENLAB-{date.today().year}R-")
    assert draft_body["data"]["sampleRegState"] == "登记中"

    complete_resp = isolated_client.post(
        f"/api/reports/{report_no}/sample-reg",
        headers=hdr,
        json={"action": "complete"},
    )
    assert complete_resp.status_code == 200
    comp_body = complete_resp.get_json()
    assert comp_body["code"] == 0, comp_body["message"]
    assert comp_body["data"]["sampleRegState"] == "登记完成"


def test_streamlined_create_still_rejects_missing_core_fields(
    isolated_app, isolated_client, scenario_factory
):
    with isolated_app.app_context():
        dept = scenario_factory.department(name="化学分析室")
        user = scenario_factory.user(
            dept,
            permissions=["entrust.sample_register.view"],
        )
        _create_completed_entrust("WT-2026-8003", "化学分析室")
        hdr = _auth_header(user)

    resp = isolated_client.post(
        "/api/reports/create",
        headers=hdr,
        json={
            "entrustNo": "WT-2026-8003",
            "regState": "登记完成",
            "department": "",
            "project": "",
            "detail": {
                "rawSample": {
                    "sampleName": "未知样品",
                    "sendDate": "2026-10-04",
                },
                "entrustSnapshot": {
                    "entrustNo": "WT-2026-8003",
                    "projectName": "通用性能委托检测",
                    "client": "开源测试委托单位",
                    "info": {"entrustDate": "2026-10-01"},
                },
            },
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 1
    assert "完成登记缺少必填项" in body["message"]
    assert "检测项目" in body["message"]
    assert "检测部门/检测室" in body["message"]
    assert "检测依据" in body["message"]
