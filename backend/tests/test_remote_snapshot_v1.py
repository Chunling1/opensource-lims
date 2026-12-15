from unittest.mock import patch

from app import docparser_field_only as doc
from app.adapters.integrations.template_service import TemplateServiceClient
from app.models import Report

pytest_plugins = ("testkit.fixtures",)


def test_remote_snapshot_resolves_identity_without_local_copy(isolated_app):
    with (
        isolated_app.app_context(),
        patch.object(doc, "report_context", return_value={}),
        patch.object(doc, "number_identity", return_value={}),
    ):
        isolated_app.config["TEMPLATE_API_BASE_URL"] = "http://127.0.0.1:5201"
        r = Report(
            report_no="LAB-2026R-1234",
            sample_no="S1",
            department="实验室",
            detail={"rawSample": {"reportType": "工程报告", "reportLanguage": "EN"}},
        )
        with patch.object(
            TemplateServiceClient,
            "_request",
            return_value=(b'{"templateId":"v7","sha256":"' + b"b" * 64 + b'"}', "application/json"),
        ):
            snapshot = doc.template_snapshot(r)
        assert snapshot["profile"]["templateId"] == "v7"
        assert snapshot["files"][0]["sha256"] == "b" * 64
