"""Public document form adapter behavior, with an isolated business database."""

from unittest.mock import patch

from app.extensions import db
from app.models import Entrust, OperationAudit, Report
from app.security import issue_token

pytest_plugins = ("testkit.fixtures",)
PATH = "/api/integrations/document-forms/"
VERSION = "a" * 64


def header(user):
    return {"Authorization": "Bearer " + issue_token(user)}


def configured(app):
    app.config.update(
        DOCUMENT_FORMS_API_BASE_URL="http://127.0.0.1:50099", DOCUMENT_FORMS_API_KEY="local-test"
    )


def test_admin_only_local_enrollment(isolated_app, scenario_factory):
    c = isolated_app.test_client()
    fac = scenario_factory
    dept = fac.department()
    admin = fac.user(dept, role_key="admin", permissions=["system.view"])
    user = fac.user(dept, permissions=["system.view"])
    db.session.commit()
    path = PATH + "admin/list"
    assert c.post(path, json={"kind": "entrust"}, headers=header(admin)).status_code == 503
    configured(isolated_app)
    assert c.post(path, json={"kind": "entrust"}).status_code == 401
    assert c.post(path, json={"kind": "entrust"}, headers=header(user)).status_code == 403
    assert c.get("/api/integrations/status", headers=header(admin)).json["data"]["documentForms"] == dict(
        enabled=True, canManage=True
    )
    with patch(
        "app.adapters.integrations.template_service.TemplateServiceClient._request",
        return_value=(b'{"items":[]}', "application/json"),
    ) as req:
        assert c.post(path, json=dict(kind="report"), headers=header(admin)).json["data"] == dict(
            items=[]
        )
        assert req.call_args.kwargs["payload"] == dict(kind="report", actor=str(admin.id))
        isolated_app.config.update(DOCUMENT_FORMS_API_BASE_URL="https://invalid.example")
        assert c.post(path, json=dict(kind="report"), headers=header(admin)).status_code == 503
        assert req.call_count == 1


def test_scoped_business_context_and_no_client_override(isolated_app, scenario_factory):
    fac = scenario_factory
    dep = fac.department()
    project, steps = fac.project(dep)
    actor = fac.user(
        dep, permissions=["entrust.registration.view", "testing.data_entry.view"], project_steps=steps
    )
    stranger = fac.user(
        fac.department(), permissions=["entrust.registration.view", "testing.data_entry.view"]
    )
    fac.grant_action(actor, "report.attachment.upload")
    entrust = Entrust(
        entrust_no="E-1",
        client="单位甲",
        owner=actor.name,
        department=dep.name,
        info={"sampleName": "窗框一", "clientAddr": "仅本地地址", "consignorPhone": "123"},
    )
    report = Report(
        report_no="LAB-X-1",
        entrust_no="E-1",
        sample_no="Y-1",
        department=dep.name,
        project=project.name,
        client="单位甲",
        status="检测录入中",
        sample_status="已领取",
        detail={"rawSample": {"sampleName": "窗框二", "sampleNo": "Y-1"}},
    )
    db.session.add_all([entrust, report])
    db.session.commit()
    configured(isolated_app)
    c = isolated_app.test_client()

    def post(op, data, account=actor):
        return c.post(PATH + "entry/" + op, json=data, headers=header(account))

    with patch("app.adapters.integrations.template_service.TemplateServiceClient._request") as send:
        import json

        for kind, number, sample in [("entrust", "E-1", "窗框一"), ("report", "LAB-X-1", "窗框二")]:
            data = dict(kind=kind, number=number, versionId=VERSION)
            assert post("open", data, stranger).status_code in (403, 404)
            assert post("generate", dict(data, context={"Client": "伪造"})).status_code == 400
            assert post("list", dict(kind=kind, number=number, record="other")).status_code == 400
            assert not send.called
            fields = [dict(source="standard", key=k) for k in ["SampleName", "Client", "EntrustNo"]]
            fields.append(dict(source="extra", key="ext_123"))
            send.return_value = (
                json.dumps(dict(id=VERSION, kind=kind, fields=fields, revision=0, values={})).encode(),
                "application/json",
            )
            response = post("open", data)
            assert response.status_code == 200, response.json
            assert response.json["data"]["context"] == dict(
                Client="单位甲", EntrustNo="E-1", SampleName=sample
            )
            assert send.call_args.kwargs["payload"]["actor"] == str(actor.id)
            assert "123" not in str(send.call_args.kwargs["payload"].get("context", {}))
            assert response.json["data"]["writable"]
            send.return_value = (b'{"revision":1,"values":{}}', "application/json")
            res = post("save", dict(data, revision=0, values={"ext_123": "测试"}))
            assert res.status_code == 200, res.json
            assert (
                OperationAudit.query.filter_by(action="document_form.save", object_id=number).count() == 1
            )
            send.reset_mock()
        entrust.status = "委托完成"
        report.status = "待批准"
        db.session.commit()
        for kind, number in [("entrust", "E-1"), ("report", "LAB-X-1")]:
            res = post("save", dict(kind=kind, number=number, versionId=VERSION, revision=1, values={}))
            assert res.status_code == 409
        assert not send.called


def test_entrust_sample_visibility_and_download_after_business_change(isolated_app, scenario_factory):
    import json

    fac = scenario_factory
    dep = fac.department()
    reader = fac.user(dep, permissions=["entrust.registration.view"])
    user = fac.user(dep, permissions=["entrust.registration.view", "entrust.sample_register.view"])
    target = Entrust(
        entrust_no="E-2",
        client="单位乙",
        owner=user.name,
        department=dep.name,
        info={"sampleName": "登记品"},
    )
    reports = [
        Report(
            report_no="N-" + i,
            entrust_no=order,
            sample_no="AM-" + i,
            client="单位乙",
            owner=user.name,
            department=name,
            status="检测录入中",
            sample_status="已领取",
            detail={"rawSample": {"sampleName": "样品" + i, "sampleNo": "AM-" + i, "reportNo": "N-" + i}},
        )
        for i, order, name in [
            ("01", "E-2", dep.name),
            ("02", "E-2", dep.name),
            ("03", "E-3", dep.name),
            ("04", "E-2", fac.department().name),
        ]
    ]
    db.session.add_all([target, *reports])
    db.session.commit()
    configured(isolated_app)
    c = isolated_app.test_client()

    def post(op, actor=user, **kw):
        return c.post(
            PATH + "entry/" + op, json=dict(kind="entrust", number="E-2", **kw), headers=header(actor)
        )

    with patch("app.adapters.integrations.template_service.TemplateServiceClient._request") as req:
        req.return_value = (b'{"items":[]}', "application/json")
        assert post("list", reader).json["data"]["samples"] == []
        assert post("list", reader, sampleReportNo="N-01").status_code == 403
        assert post("list", sampleReportNo="N-03").status_code == 404
        assert post("list", sampleReportNo="N-04").status_code == 404
        assert post("list").json["data"]["samples"] == [
            {"number": "N-01", "sampleNo": "AM-01"},
            {"number": "N-02", "sampleNo": "AM-02"},
        ]
        req.return_value = (
            json.dumps(
                dict(
                    id=VERSION,
                    kind="entrust",
                    revision=0,
                    values={},
                    fields=[dict(source="standard", key=k) for k in ["SampleNo", "Client"]],
                )
            ).encode(),
            "application/json",
        )
        ids = []
        for i in ["01", "02"]:
            res = post("open", sampleReportNo="N-" + i, versionId=VERSION)
            assert res.status_code == 200, res.json
            assert res.json["data"]["context"]["SampleNo"] == "AM-" + i
            assert len(res.json["data"]["contextStamp"]) == 64
            ids.append(req.call_args.kwargs["payload"]["record"])
        assert ids[0] != ids[1]
        opened = post("open", versionId=VERSION).json["data"]
        target.client = "已更改的单位"
        db.session.commit()
        stale = post("generate", revision=1, versionId=VERSION, contextStamp=opened["contextStamp"])
        assert stale.status_code == 409 and "刷新" in stale.json["message"]
        assert req.call_args.args[0].endswith("/open")
        isolated_app.config["APP_BUSINESS_READ_ONLY"] = True
        assert post("save", revision=1, versionId=VERSION, values={}).status_code == 423


def test_noninstitutional_numbers_can_populate_forms_but_never_enable_publication(isolated_app):
    import pytest

    from app.blueprints.document_forms import business_values
    from app.docparser_field_only import report_context

    sample = Report(
        report_no="OTHER-2026-001",
        sample_no="Q-111",
        entrust_no="EXT-101",
        client="第三方",
        project_name="新产品",
        detail={"rawSample": {"sampleName": "样件", "sampleNo": "Q-111"}},
    )
    fields = [{"key": key, "source": "standard"} for key in ["SampleName", "SampleNo", "ReportNo"]]
    with pytest.raises(ValueError, match="中心前缀"):
        report_context(sample)
    assert business_values("report", sample, None, fields) == {
        "SampleName": "样件",
        "SampleNo": "Q-111",
        "ReportNo": "OTHER-2026-001",
    }
    sample.detail = {"rawSample": {"sampleNo": "Q-222"}}
    with pytest.raises(ValueError, match="串号"):
        business_values("report", sample, None, fields)


def test_proof_positions_and_requested_layout_are_generic_provider_options(
    isolated_app, scenario_factory
):
    from app.blueprints.document_forms import ADMIN, ENTRY

    assert "positions" in ADMIN["preview"] and "positions" not in ADMIN["publish"]
    assert "compact" in ENTRY["generate"] and "compact" not in ENTRY["check"]
    assert "contextStamp" in ENTRY["generate"] and "context" not in ENTRY["generate"]


def test_only_server_verified_report_copy_can_be_saved_as_other_attachment(
    isolated_app, scenario_factory
):
    import base64
    import hashlib
    import io
    import json
    import zipfile

    from app.models import ReportAttachment
    from app.platform.file_vault import read_file_bytes
    from app.report_documents import composition_options

    fac = scenario_factory
    dep = fac.department()
    project, steps = fac.project(dep)
    actor = fac.user(dep, permissions=["testing.data_entry.view"], project_steps=steps)
    fac.grant_action(actor, "report.attachment.upload")
    r = Report(
        report_no="E-0011",
        entrust_no="WT-11",
        sample_no="S-11",
        project=project.name,
        department=dep.name,
        client="模拟",
        status="检测录入中",
        sample_status="已领取",
        detail={},
    )
    db.session.add(r)
    db.session.commit()
    configured(isolated_app)
    c = isolated_app.test_client()
    copy = "f" * 64
    path = PATH + "entry/attach"
    data = dict(kind="report", number=r.report_no, versionId=VERSION, copyId=copy, revision=1)
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<document/>")
    blob = raw.getvalue()
    source = {
        "versionId": VERSION,
        "copyId": copy,
        "contentBase64": base64.b64encode(blob).decode(),
        "sha256": hashlib.sha256(blob).hexdigest(),
    }

    def provider(url, **kwargs):
        if url.endswith("/open"):
            response = dict(id=VERSION, kind="report", revision=1, fields=[], copyId=copy, accepted=True)
        else:
            assert url.endswith("/accepted")
            response = source
        return json.dumps(response).encode(), "application/json"

    with patch(
        "app.adapters.integrations.template_service.TemplateServiceClient._request", side_effect=provider
    ) as req:
        assert c.post(path, headers=header(actor), json=dict(data, contentBase64="x")).status_code == 400
        assert (
            c.post(path, headers=header(actor), json=dict(data, category="completed_report")).status_code
            == 400
        )
        assert not req.called
        source["copyId"] = "b" * 64
        assert c.post(path, headers=header(actor), json=data).status_code == 502
        assert not ReportAttachment.query.count()
        source["copyId"] = copy
        ids = []
        for _ in range(2):
            result = c.post(path, headers=header(actor), json=data)
            assert result.status_code == 200, result.json
            saved = result.json["data"]
            assert saved["category"] == "other" and saved["selectedForOfficial"] is False
            ids.append(saved["id"])
        assert ids[0] == ids[1]
        att = ReportAttachment.query.one()
        assert att.report_no == r.report_no and read_file_bytes(att.stored_file) == blob
        assert composition_options(r)["includedOtherAttachmentIds"] == []
        assert (
            OperationAudit.query.filter_by(
                action="report.attachment.upload", object_id=r.report_no
            ).count()
            == 1
        )
        r.status = "待批准"
        db.session.commit()
        assert c.post(path, json=data, headers=header(actor)).status_code == 409


def test_template_manager_action_is_assignable_without_promoting_user_to_admin(
    isolated_app, scenario_factory
):
    from app.catalog import assignable_action_permissions

    code = "system.templates.manage"
    assert code in dict(assignable_action_permissions())
    actor = scenario_factory.user(scenario_factory.department(), permissions=["system.view"])
    scenario_factory.grant_action(actor, code)
    db.session.commit()
    assert actor.role_key != "admin"
    configured(isolated_app)
    with patch(
        "app.adapters.integrations.template_service.TemplateServiceClient._request",
        return_value=(b'{"items":[]}', "application/json"),
    ):
        c = isolated_app.test_client()
        assert (
            c.post(PATH + "admin/list", json={"kind": "report"}, headers=header(actor)).status_code == 200
        )
        assert c.get("/api/integrations/status", headers=header(actor)).json["data"]["documentForms"][
            "canManage"
        ]


def test_an_optional_layout_draft_requires_exact_source_and_digest(isolated_app):
    import base64
    import hashlib
    import io
    import json
    import zipfile
    from types import SimpleNamespace

    import pytest
    from flask import g

    from app.blueprints.document_forms import Denied, TemplateServiceError, call

    doc = io.BytesIO()
    with zipfile.ZipFile(doc, "w") as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("word/document.xml", b"<document/>")
    binary = doc.getvalue()
    data = dict(copyId="c1", versionId=VERSION)
    draft = dict(
        **data,
        paragraphs=1,
        contentBase64=base64.b64encode(binary).decode(),
        sha256=hashlib.sha256(binary).hexdigest(),
    )
    configured(isolated_app)
    with (
        isolated_app.test_request_context(),
        patch("app.adapters.integrations.template_service.TemplateServiceClient._request") as upstream,
    ):
        g.current_user = SimpleNamespace(id=1)

        def ask(item, ok=False):
            msg = dict(same=ok, accepted=ok, count=0, layoutDraft=item, copyId="c1")
            upstream.return_value = json.dumps(msg).encode(), "application/json"
            return call("check", data)

        assert ask(draft)["layoutDraft"] == draft
        for wrong in (
            {"copyId": "other"},
            {"versionId": "other"},
            {"sha256": "x"},
            {"paragraphs": -1},
            {"paragraphs": True},
        ):
            with pytest.raises((Denied, TemplateServiceError)):
                ask({**draft, **wrong})
        with pytest.raises(Denied):
            ask(draft, True)
