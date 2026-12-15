"""Offline acceptance: exercise public routes with real rendering and no provider."""
from io import BytesIO
import json
import socket
import time

import pymupdf
import pytest

from app.blueprints.entrust import business_today
from app.extensions import db
from app.models import EquipmentItem, Personnel, Report
from app.security import issue_token

pytest_plugins = ("testkit.fixtures",)


@pytest.mark.parametrize("original_word", [False, True], ids=["built-in", "word-roundtrip"])
def test_offline_real(isolated_app, isolated_client, scenario_factory, monkeypatch, original_word):
    attempted = []

    def no_network(*args, **kwargs):
        attempted.append(True)
        raise AssertionError("Offline registration must not open an external connection")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    if original_word:
        isolated_app.config["DOCUMENT_TEMPLATE_ENGINE"] = "docparser-original-202609"
    for key in ['TEMPLATE_API_BASE_URL','QUALIFICATION_API_BASE_URL','COMPLIANCE_API_BASE_URL','DOCUMENT_FORMS_API_BASE_URL','ANALYTICS_API_BASE_URL','ESIGN_ENABLED']:
        assert not isolated_app.config.get(key),key
    with isolated_app.app_context():
        dept = scenario_factory.department(name="综合材料室")
        proj, steps = scenario_factory.project(dept, name="拉伸强度")
        user = scenario_factory.user(
            dept,
            account="e01_worker",
            name="李工",
            permissions=[
                "entrust.registration.view","entrust.sample_register.view",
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
            "report.attachment.upload","report.contract_review.pass",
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

        db.session.commit()
        eq_id = eq.id
        hdr = {"Authorization": "Bearer " + issue_token(user)}

    with isolated_app.app_context():
        today = business_today().isoformat()
    status=isolated_client.get('/api/integrations/status',headers=hdr).get_json()

    assert status['code']==0 and not status['data']['documentForms']['enabled']
    saved=isolated_client.post('/api/entrust/create',headers=hdr,json=dict(entrustNo="WT-2026-E01",projectName="通用性能测试",client="开源委托单位",department="综合材料室",owner="李工",info=dict(handleDept="综合材料室",handler="李工"))).get_json()
    assert saved['code']==0,saved
    finished=isolated_client.post('/api/entrust/'+str(saved['data']['id'])+'/complete',headers=hdr,json={}).get_json()
    assert finished['code']==0,finished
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
                "summary": [{"title": "送样信息", "fields": [["样品名称", "复合材料板"]]}],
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
                    "sendDate": today,
                    "seal": "",
                },
                "entrustSnapshot": {
                    "entrustNo": "WT-2026-E01",
                    "projectName": "通用性能测试",
                    "client": "开源委托单位",
                    "info": {"entrustDate": today},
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
        f"/api/samples/{report_no}/inbound", headers=hdr, json={"inboundDate": today}
    )
    assert inb_resp.get_json()["code"] == 0, inb_resp.get_json()
    pck_resp = isolated_client.post(
        f"/api/samples/{report_no}/pickup",
        headers=hdr,
        json={
            "action": "sign",
            "managerId": "e01_worker",
            "managerName": "李工",
            "outTime": today,
            "receiverName": "李工",
            "pickupTime": today,
        },
    )
    assert pck_resp.get_json()["code"] == 0, pck_resp.get_json()

    # 5. Equipment options allow missing calibration in OSS default mode
    eq_resp = isolated_client.get(
        f"/api/reports/{report_no}/equipment-options?intervals="
        + json.dumps([{"start": today, "end": today}]),
        headers=hdr,
    )
    assert eq_resp.status_code == 200
    eq_rows = eq_resp.get_json()["data"]["rows"]
    assert eq_rows[0]["eligibility"]["selectable"] is True
    assert eq_rows[0]["eligibility"]["code"] == "equipment.missing_dates"

    # Generate the actual report and confirm its preview receipt.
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
            "testIntervals": [{"start": today, "end": today}],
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

    if not original_word:
        item = {"name": "拉伸强度", "condition": "测试", "unit": "MPa", "value": "32.75"}
        content = isolated_client.put(
            f"/api/reports/{report_no}/document-content?view=data_entry",
            headers=hdr,
            json={"resultGroups": [{"name": item["name"], "items": [item]}]},
        ).get_json()
        assert content["code"] == 0, content
    if original_word:
        original=isolated_client.get(f"/api/reports/{report_no}/authoring-template",headers=hdr)
        assert original.data[:2]==b'PK',original.get_json(silent=True)
        from docx import Document
        from docx.text.paragraph import Paragraph
        doc=Document(BytesIO(original.data))
        blocks=list(doc.element.body)
        start=next(i for i,b in enumerate(blocks) if '内容编写说明' in ''.join(b.itertext()))
        for i in range(start,1+next(i for i,b in enumerate(blocks) if "请保留本页下方的分节符" in "".join(b.itertext()))):
            para=Paragraph(blocks[i],doc)
            para.text=(report_no+' 正文检测结果 复合材料板 检测符合要求') if i==start else ''
        buf=BytesIO()
        doc.save(buf)
        buf.seek(0)
        upload=isolated_client.post(f'/api/reports/{report_no}/attachments',headers=hdr,data={'category':'completed_report','file':(buf,'filled.docx')},content_type='multipart/form-data')
        assert upload.get_json()['code']==0,upload.get_json()
    state=f"/api/reports/{report_no}/complete-preview-state?view=data_entry"
    result=isolated_client.post(state,headers=hdr,json={}).get_json()
    for _ in range(90):
        assert result['code']==0,result
        if result['data']['status'] in ['ready','failed']:break
        time.sleep(1)
        result=isolated_client.get(state,headers=hdr).get_json()
    assert result['data']['status']=='ready',result
    prev_resp = isolated_client.get(
        f"/api/reports/{report_no}/complete-preview?view=data_entry",
        headers=hdr,
    )
    assert prev_resp.status_code == 200
    assert prev_resp.mimetype == "application/pdf", prev_resp.get_json()
    with pymupdf.open(stream=prev_resp.data, filetype='pdf') as preview:
        assert len(preview) >= 1
        if not original_word:
            assert "复合材料板" in "".join(preview[0].get_text().split())
            assert any(page.search_for("32.75") for page in preview)
            for index, page in enumerate(preview, start=1):
                compact = "".join(page.get_text().split())
                assert compact.count("页共") == 1, compact
                assert f"(Page{index}of{len(preview)})" in compact
                label, = page.search_for("(Page")
                assert label.y1 < 38
                assert not any(label.intersects(value) for value in page.search_for("32.75"))
        if original_word:
            text = ''.join(page.get_text() for page in preview)
            assert '正文检测结果' in ''.join(text.split())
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


        assert final_report.current_document_version_id
        assert final_report.detail['reportDelivery']['offlineRelease']
        assert not attempted
