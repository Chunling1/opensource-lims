"""Public binding contract against an isolated application and simulated provider."""
from unittest.mock import patch

import pytest
from app.blueprints import document_layouts as adapter
from app.extensions import db
from app.security import issue_token

pytest_plugins = ("testkit.fixtures",)
PATH = "/api/integrations/document-forms/layouts/"
VID = "a"*64


def scenario(factory):
    dept = factory.department()
    project, steps = factory.project(dept, code="T", name="材料")
    project.number_code="T"
    actor = factory.user(dept, permissions=["entrust.sample_register.view"], project_steps=steps)
    db.session.commit()
    plan = dict(id=VID, project=str(project.id), reportType="产品报告", language="CN",
                variant="Standard", active=True, fields=[dict(key="extra1",source="extra",label="批号")])
    sample = dict(schemeCode="T", schemeName="材料", testDept=dept.name, reportType="产品报告",
                  layoutBinding=dict(versionId=VID,values={"extra1":"业务值"}))
    return actor, plan, sample


def test_check_sample_handles_unknown_version_and_legacy(scenario_factory):
    actor,plan,sample=scenario(scenario_factory)
    with patch.object(adapter,"call",return_value=plan) as called:
        adapter.check_sample(actor,{"rawSample":{}})
        called.assert_not_called()
        adapter.check_sample(actor,{"rawSample":sample},fresh=True)
        for patch_fields in [
            dict(testDept="其他部门"), dict(reportLanguage="EN"), dict(reportType="抽样报告"),
            dict(schemeCode="X"), dict(reportTemplateVariant="Extended"),
            dict(layoutBinding=dict(versionId=VID,values={})),
            dict(layoutBinding=dict(versionId=VID,values={"extra1":"abc","extra2":"def"})),
            dict(layoutBinding=dict(versionId="bad",values={})),
        ]:
            with pytest.raises(ValueError):
                adapter.check_sample(actor,{"rawSample":dict(sample,**patch_fields)},fresh=True)
        plan["active"]=False
        with pytest.raises(ValueError):
            adapter.check_sample(actor,{"rawSample":sample},fresh=True)
        adapter.check_sample(actor,{"rawSample":sample})


def test_project_scope_is_checked_before_returning_options(isolated_app,scenario_factory):
    actor,plan,sample=scenario(scenario_factory)
    http=isolated_app.test_client()
    auth={"Authorization":"Bearer "+issue_token(actor)}
    assert http.post(PATH+"options",json={}).status_code==401
    assert http.post(PATH+"inspect",json={},headers=auth).status_code==403
    assert http.post(PATH+"generate",json={"number":"x","context":{}},headers=auth).status_code==400
    with patch.object(adapter,"provider",return_value=True),patch.object(adapter,"call",
        return_value={"items":[plan,dict(plan,project="999999")]}):
        data=http.post(PATH+"options",json={},headers=auth).get_json()["data"]
        assert [v["projectInfo"]["code"] for v in data["items"]]==["T"]


def test_inspect_and_publish_pass_revision_and_residual_flags(isolated_app,scenario_factory):
    dept = scenario_factory.department()
    project, steps = scenario_factory.project(dept, code="T2", name="环境")
    project.number_code = "T2"
    admin = scenario_factory.user(dept, permissions=["system.template.manage"], project_steps=steps)
    db.session.commit()
    http = isolated_app.test_client()
    auth = {"Authorization": "Bearer " + issue_token(admin)}
    with patch.object(adapter, "can_manage", return_value=True), patch.object(adapter, "call") as mocked:
        mocked.return_value = {"draftId": "d1", "slots": [], "regions": {}, "roles": []}
        resp = http.post(PATH + "inspect", json={
            "name": "示例", "project": str(project.id), "reportType": "产品报告",
            "language": "CN", "variant": "Standard", "contentBase64": "QQ==",
            "review": True, "acceptRevisions": True,
        }, headers=auth)
        assert resp.status_code == 200
        assert mocked.call_args[0][0] == "layout-inspect"
        assert mocked.call_args[0][1]["acceptRevisions"] is True

        mocked.return_value = {"id": VID, "version": 1, "sha": "b" * 64}
        resp2 = http.post(PATH + "publish", json={
            "draftId": "d1", "project": str(project.id), "confirmed": True,
            "changes": {}, "edits": [], "clearResiduals": True,
        }, headers=auth)
        assert resp2.status_code == 200
        assert mocked.call_args[0][0] == "layout-publish"
        assert mocked.call_args[0][1]["clearResiduals"] is True
