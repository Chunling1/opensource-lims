import base64
import io
import json
from unittest.mock import patch

import pytest
from docx import Document

from app.adapters.integrations.compliance_guard import ComplianceGuardClient
from app.adapters.integrations.qualification_lookup import QualificationLookupClient
from app.adapters.integrations.template_service import (
    TemplateServiceClient,
    TemplateServiceConfig,
    TemplateServiceError,
)
from app.blueprints.integrations import _report_sync_row
from app.compliance import build_compliance_preflight, validate_and_record_acknowledgement
from app.docparser_field_only import profile_for
from app.extensions import db
from app.models import ComplianceAcknowledgement, Report
from app.project_workflow import advance_skipped_project_steps

pytest_plugins = ("testkit.fixtures",)


def sample():
    return Report(
        report_no="LAB-D-21",
        sample_no="T1",
        department="A",
        project="B",
        status="待批准",
        detail={
            "rawSample": {
                "seal": "CMA+CNAS",
                "testBases": ["S"],
                "entrustDate": "2026-06-12",
                "qualificationMatches": [
                    {
                        "objectName": "材料",
                        "itemName": "拉伸",
                        "standards": ["S"],
                        "complianceSnapshot": {"locationId": "L", "hasCma": True},
                    }
                ],
            },
            "contractReview": {"sealRequirement": "CMA+CNAS", "cma": True, "cnas": True},
            "checkInput": {"client": "不得传输", "signature": "私密"},
        },
    )


def test_invalid_config_and_missing_evidence_block(isolated_app):
    with isolated_app.app_context():
        isolated_app.config.update(COMPLIANCE_API_BASE_URL="wrong")
        assert build_compliance_preflight(sample(), "contract_review")["hardBlockers"]
        isolated_app.config.update(
            COMPLIANCE_API_BASE_URL="http://127.0.0.1:5202",
            QUALIFICATION_API_BASE_URL="http://127.0.0.1:5200",
            QUALIFICATION_API_KEY="local",
        )
        report = sample()
        report.detail["rawSample"]["qualificationMatches"] = []
        with patch.object(ComplianceGuardClient, "evaluate", side_effect=AssertionError):
            assert build_compliance_preflight(report, "contract_review")["hardBlockers"]


def test_verify_replaces_browser_evidence_and_strips_personal_data(isolated_app):
    with isolated_app.app_context():
        isolated_app.config.update(
            COMPLIANCE_API_BASE_URL="http://127.0.0.1:5202",
            QUALIFICATION_API_BASE_URL="http://127.0.0.1:5200",
            QUALIFICATION_API_KEY="local",
        )
        row = dict(
            index=0,
            locationId="L",
            objectName="材料",
            itemName="拉伸",
            standardCode="S",
            matched=True,
            cmaSealEligible=False,
            cnasSealEligible=True,
            schemes={"cnas": {"active": True, "libraryId": "c"}},
        )
        with (
            patch.object(
                QualificationLookupClient, "verify", return_value=dict(asOf="2026-06-12", results=[row])
            ) as verify,
            patch.object(ComplianceGuardClient, "evaluate", return_value={"ready": True}) as guard,
        ):
            build_compliance_preflight(sample(), "contract_review")
            assert verify.call_args.kwargs["items"][0]["location_id"] == "L"
            ctx = guard.call_args.args[0]
            assert ctx["qualificationMatches"][0]["marks"] == ["CNAS"]
            assert "signature" not in ctx["checkInput"] and "client" not in ctx["checkInput"]
            for key, value in [("locationId", "B"), ("itemName", "其他"), ("standardCode", "ZZ")]:
                verify.return_value = dict(asOf="2026-06-12", results=[dict(row, **{key: value})])
                assert build_compliance_preflight(sample(), "contract_review")["hardBlockers"]


def test_empty_final_is_authoritative(isolated_app):
    with isolated_app.app_context():
        r = sample()
        r.detail["complianceResolution"] = {"finalSeal": ""}
        assert _report_sync_row(r, {})["seal"] == ""
        req = profile_for(r)["requirements"]
        assert not req["cma"] and not req["cnas"] and req["seal"] == ""


def test_invalid_calendar_date_cannot_fall_back_to_today(isolated_app):
    with isolated_app.app_context():
        isolated_app.config.update(
            COMPLIANCE_API_BASE_URL="http://127.0.0.1:5202",
            QUALIFICATION_API_BASE_URL="http://127.0.0.1:5200",
            QUALIFICATION_API_KEY="local",
        )
        report = sample()
        report.detail["rawSample"]["entrustDate"] = "2026-02-29"
        with patch.object(QualificationLookupClient, "verify", side_effect=AssertionError):
            data = build_compliance_preflight(report, "contract_review")
        assert data["hardBlockers"][0]["category"] == "evidence_missing"


def test_remote_evidence_payload_is_versioned_without_disclosing_report_id(isolated_app):
    with isolated_app.app_context():
        isolated_app.config.update(
            COMPLIANCE_API_BASE_URL="https://example.invalid",
            COMPLIANCE_API_KEY="local",
            QUALIFICATION_API_BASE_URL="http://127.0.0.1:5200",
            QUALIFICATION_API_KEY="local",
        )
        with patch.object(QualificationLookupClient, "verify", return_value={"results": []}) as gateway:
            report = sample()
            build_compliance_preflight(report, "contract_review")
            first = gateway.call_args.kwargs["business_version"]
            assert len(first) == 64 and report.report_no not in first
            report.report_no = "LAB-D-22"
            build_compliance_preflight(report, "contract_review")
            assert first != gateway.call_args.kwargs["business_version"]


def test_skip_approval_keeps_enabled_gate(isolated_app):
    with (
        isolated_app.app_context(),
        patch("app.project_workflow.project_for_report", return_value=object()),
        patch("app.project_workflow.skipped_steps_for_project", return_value={"report_approval"}),
    ):
        isolated_app.config.update(COMPLIANCE_API_BASE_URL="http://127.0.0.1:5202")
        r = sample()
        assert advance_skipped_project_steps(r) == []
        assert r.status == "待批准"


def test_clean_preflight_still_records_decision(isolated_app, scenario_factory):
    with isolated_app.app_context():
        r = sample()
        user = scenario_factory.user(scenario_factory.department(name="A"))
        db.session.add(r)
        db.session.flush()
        clean = dict(
            ready=True,
            required=False,
            hardBlockers=[],
            issues=[],
            requestedSeal="CNAS",
            finalSeal="CNAS",
            preflightVersion="a" * 64,
            mode="remote",
        )
        with patch("app.compliance.build_compliance_preflight", return_value=clean):
            validate_and_record_acknowledgement(r, user, "contract_review", {})
            assert ComplianceAcknowledgement.query.filter_by(report_no=r.report_no).count() == 1


def test_wrong_format_hash_and_bad_archive_are_refused():
    client = TemplateServiceClient(TemplateServiceConfig("http://127.0.0.1:5201"))
    buf = io.BytesIO()
    Document().save(buf)
    for blob in [b"%PDF-wrong", b"PKbad", buf.getvalue()]:
        body = json.dumps(
            {"audit": {"sha256": "0" * 64}, "contentBase64": base64.b64encode(blob).decode()}
        ).encode()
        with (
            patch.object(client, "_request", return_value=(body, "application/json")),
            pytest.raises(TemplateServiceError),
        ):
            client.render("report", {}, {})
    with (
        patch.object(client, "_request", return_value=(b"%PDF-bad", "application/pdf")),
        pytest.raises(TemplateServiceError),
    ):
        client.render("report", {}, {})
