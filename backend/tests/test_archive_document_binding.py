"""Archiving an offline report still requires a document belonging to that report."""
import pytest
from app.applications.report_lifecycle import execute_report_action
from app.extensions import db
from app.models import Report, ReportDocumentVersion

pytest_plugins = ("testkit.fixtures",)


@pytest.mark.parametrize("reference", ["missing", "foreign", "current"])
def test_offline_archive_requires_own_document(isolated_app, scenario_factory, reference):
    with isolated_app.app_context():
        scenario = scenario_factory.identity_scenario(
            permission_codes=("report.print.view", "report.archive.view"),
            granted_step_codes=("report_print", "report_archive"),
        )
        def record(number):
            return Report(report_no=number, sample_no=number, client="模拟单位",
                          project=scenario.project.name, department=scenario.department.name,
                          owner=scenario.user.name, status="待发放", stamped=True,
                          sample_status="已领取", sample_reg_state="登记完成")
        target, other = record("OFFLINE-A"), record("OFFLINE-B")
        db.session.add_all([target, other])
        db.session.flush()
        if reference != "missing":
            version = ReportDocumentVersion(
                report_no=other.report_no if reference == "foreign" else target.report_no,
                output_kind="official", version_no=1, status="generated",
                profile_code="example", source_hash="a" * 64, sha256="b" * 64,
            )
            db.session.add(version)
            db.session.flush()
            target.current_document_version_id = version.id
        db.session.commit()
        result = execute_report_action(scenario.user, target.report_no, "report.archive.pass")
        assert (result.code == 0) == (reference == "current")
        assert (target.archive_state == "归档完成") == (reference == "current")
