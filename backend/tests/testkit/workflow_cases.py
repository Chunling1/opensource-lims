"""Shared clean workflow & capability test fixtures for slimmed Open-Core OSS tests."""

from __future__ import annotations

import pytest

from app import compliance
from app.extensions import db
from app.models import CapabilityEntry, CapabilityImportBatch, Report, StdLibraryItem
from test_sample_pricing import detail


def calibration_record(kind: str):
    standard = StdLibraryItem(code="JJG 229-2010", name="虚拟温度标准", use_depts="虚拟部门")
    batch = CapabilityImportBatch(source_name="virtual.pdf", source_sha256="a" * 64, status="active")
    db.session.add_all([standard, batch])
    db.session.flush()
    entry = CapabilityEntry(
        batch_id=batch.id,
        standard_item_id=standard.id,
        capability_type=kind,
        certificate_no="VIRTUAL",
        site="虚拟校准实验室",
        item_name="温度",
        object_name="虚拟对象",
        standard_code=standard.code,
        standard_name=standard.name,
        mapping_status="confirmed",
        active=True,
        source_file="virtual.pdf",
        source_page=1,
        source_row=1,
        source_sha256="b" * 64,
        raw_cells={"standardWorkbook": {"address": "虚拟校准实验室完整地址"}},
    )
    db.session.add(entry)
    db.session.commit()
    return entry


def sample(entry, report_type: str, category: str):
    value = detail()
    value["rawSample"].update(
        reportType=report_type,
        testCategory=category,
        locationWorkflowVersion=1,
        isOnsiteTesting=False,
        manualCapabilityItems=[],
        testBases=[entry.standard_code],
        testBasis=entry.standard_code,
        capabilityEntryIds=[entry.id],
        testLocation="虚拟校准实验室完整地址",
    )
    return value


@pytest.fixture(params=[False, True], ids=["library", "manual"])
def case(isolated_app, scenario_factory, request):
    scenario = scenario_factory.identity_scenario(
        permission_codes=("entrust.contract_review.view", "entrust.change.view"),
        granted_step_codes=("entrust_review",),
    )
    scenario_factory.grant_action(scenario.user, "report.contract_review.pass")
    standard = StdLibraryItem(
        code="TEST-ROUND-2026",
        name="虚拟标准",
        auth_kind="CNAS+CMA+一单一库",
        use_depts=scenario.department.name,
    )
    batch = CapabilityImportBatch(source_name="virtual", source_sha256="a" * 64, status="active")
    db.session.add_all([standard, batch])
    db.session.flush()
    entry = CapabilityEntry(
        batch_id=batch.id,
        standard_item_id=standard.id,
        capability_type="检测",
        certificate_no="TEST",
        site="虚拟场所",
        object_name="虚拟对象",
        item_name="虚拟参数",
        standard_code=standard.code,
        source_file="virtual",
        source_page=1,
        source_row=1,
        source_sha256="b" * 64,
        active=True,
        mapping_status="confirmed",
    )
    report = Report(
        report_no="TEST-ROUND",
        sample_no="TEST-SAMPLE",
        client="虚拟客户",
        project=scenario.project.name,
        department=scenario.department.name,
        owner=scenario.user.name,
        status="待合同评审",
        sample_reg_state="登记完成",
        sample_status="待合同评审",
        detail={
            "rawSample": {"seal": "CMA + CNAS", "testBases": [standard.code], "sendDate": "2026-10-22"},
            "checkInput": {"standard": standard.code, "testDate": "2026-10-22"},
        },
    )
    if request.param:
        report.detail = {
            **report.detail,
            "rawSample": {
                **report.detail["rawSample"],
                "manualCapabilityItems": ["虚拟库外参数"],
                "manualCapabilityReason": "",
                "manualTestLocation": "虚拟实验室完整地址",
            },
        }
    db.session.add_all([entry, report])
    db.session.commit()
    return isolated_app, scenario.user, report


def payload(report, stage: str):
    result = compliance.build_compliance_preflight(report, stage)
    assert result["ready"]
    return {
        "preflightVersion": result["preflightVersion"],
        "finalSeal": result["finalSeal"],
        "acknowledgedIssueIds": [],
    }
