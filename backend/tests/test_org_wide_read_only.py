"""A03: verify org-wide read-only and APP_BUSINESS_READ_ONLY guard boundaries."""
import pytest

from app.extensions import db
from app.models import Report
from app.security import issue_token

pytest_plugins = ('testkit.fixtures',)


def test_app_business_read_only_blocks_writes_and_allows_queries(isolated_client, scenario_factory):
    dept = scenario_factory.department(name='只读验收部')
    user = scenario_factory.user(
        dept,
        permissions=['entrust.registration.view', 'report.query.view', 'report.review.view'],
    )
    scenario_factory.grant_action(user, 'report.pdf.preview')
    scenario_factory.grant_action(user, 'report.review.pass')
    rep = Report(
        report_no='READONLY-001',
        sample_no='RO-001',
        entrust_no='WT-RO-001',
        client='示例单位',
        project='测试项目',
        department=dept.name,
        status='待审核',
        sample_status='已领取',
        detail={'rawSample': {'sampleName': '示例样品'}},
    )
    db.session.add(rep)
    db.session.commit()

    isolated_client.application.config['APP_BUSINESS_READ_ONLY'] = True
    hdr = {'Authorization': 'Bearer ' + issue_token(user)}

    # Safe GET & read-only POST query routes remain accessible
    r_query = isolated_client.post('/api/reports/query', headers=hdr, json={'view': 'query', 'page': 1, 'pageSize': 10})
    assert r_query.status_code == 200
    assert r_query.get_json()['code'] == 0

    # Write routes (entrust create, review pass, upload, signature upload) are blocked with 423
    for method, url, payload in (
        ('POST', '/api/entrust/create', {'projectName': 'should fail'}),
        ('POST', '/api/reports/READONLY-001/action', {'action': 'report.review.pass'}),
        ('POST', '/api/auth/signature-image', {'dataUri': 'data:image/png;base64,AA=='}),
    ):
        resp = isolated_client.open(url, method=method, headers=hdr, json=payload)
        assert resp.status_code == 423
        assert resp.get_json()['code'] == 'business_read_only'
        assert resp.get_json()['data']['businessReadOnly'] is True


def test_org_wide_user_sees_cross_dept_reports_but_cannot_mutate_without_action(isolated_client, scenario_factory):
    dept_a = scenario_factory.department(name='甲部门')
    dept_b = scenario_factory.department(name='乙部门')
    viewer = scenario_factory.user(
        dept_a,
        data_scope_type='all',
        permissions=['report.query.view'],
    )
    scenario_factory.grant_action(viewer, 'report.pdf.preview')
    other_rep = Report(
        report_no='CROSS-DEPT-001',
        sample_no='CD-001',
        entrust_no='WT-CD-001',
        client='乙部门客户',
        project='跨部门项目',
        department=dept_b.name,
        status='待审核',
        sample_status='已领取',
        detail={'rawSample': {'sampleName': '乙部门样品'}},
    )
    db.session.add(other_rep)
    db.session.commit()

    hdr = {'Authorization': 'Bearer ' + issue_token(viewer)}
    r_list = isolated_client.post('/api/reports/query', headers=hdr, json={'view': 'query', 'page': 1, 'pageSize': 20})
    assert r_list.status_code == 200
    assert any(row['reportNo'] == 'CROSS-DEPT-001' for row in r_list.get_json()['data']['rows'])

    # Cannot approve/pass/return or upload without write/action permission
    r_act = isolated_client.post('/api/reports/CROSS-DEPT-001/action', headers=hdr, json={'action': 'report.review.pass'})
    assert r_act.get_json()['code'] == 403
    db.session.refresh(other_rep)
    assert other_rep.status == '待审核'
