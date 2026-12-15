"""Versioned form bindings. Content processing belongs to the configured local provider."""
import hashlib
import re

from flask import g

from ..authorization_scope import department_projects
from ..extensions import db
from ..platform.audit import add_operation_audit
from ..platform.identity import has_function_permission
from ..security import require_auth
from .document_forms import (bp, Denied, TemplateServiceError, attach_work_copy, body, business, business_values, call,
                             can_manage, provider, response)


def projects(user):
    return {str(p.id):dict(id=str(p.id),code=p.number_code or p.display_code or p.code,
                          name=p.name,department=p.department.name if p.department else '')
            for p in department_projects(user)}


def matching(plan,raw,project):
    return (raw.get('schemeCode')==project['code'] and
            (not raw.get('schemeName') or raw['schemeName']==project['name']) and
            (not project['department'] or raw.get('testDept')==project['department']) and
            plan['reportType']==raw.get('reportType') and
            plan['language']==raw.get('reportLanguage','CN') and
            plan['variant']==raw.get('reportTemplateVariant','Standard'))


def get_layout(vid):
    if not isinstance(vid,str) or not re.fullmatch('[a-f0-9]{64}',vid):
        raise ValueError('报告模板版本无效')
    plan=call('layout-get',dict(versionId=vid))
    if plan.get('id')!=vid or not isinstance(plan.get('fields'),list):
        raise ValueError('模板版本不一致')
    return plan


def check_sample(user,detail,*,fresh=False):
    raw=detail.get('rawSample') or {}
    binding=raw.get('layoutBinding') if isinstance(raw,dict) else None
    if binding is None:return
    if not isinstance(binding,dict) or set(binding)!={'versionId','values'}:
        raise ValueError('请重新选择报告模板')
    try:
        plan=get_layout(binding['versionId'])
    except (Denied, TemplateServiceError) as exc:
        raise ValueError("无法确认样品的报告模板，请检查服务和模板版本") from exc
    if fresh and not plan.get('active'):raise ValueError('所选模板已更新，请刷新样品登记')
    project=projects(user).get(plan['project'])
    if not project or not matching(plan,raw,project):
        raise ValueError('报告模板与样品的项目、类型或语言版式不一致')
    checked_values(binding,plan)


def checked_values(binding,plan):
    fields={v['key']for v in plan['fields']if v['source']=='extra'}
    values=binding.get('values')
    if type(values)is not dict or set(values)!=fields or any(
            not isinstance(v,str) or len(v)>2000 for v in values.values()):
        raise ValueError('补充字段与所选模板不匹配')
    return values


@bp.post('/layouts/<op>')
@require_auth
def layouts(op):
    user=g.current_user
    if op in ('inspect','publish','catalog'):
        if not can_manage(user):raise Denied(403,'需要模板管理权限')
        allowed=projects(user)
        if op=='catalog':
            body(set())
            return response(dict(projects=list(allowed.values()),items=[
                row for row in call('layout-list',{})['items']if row['project']in allowed]))
        if op=='inspect':
            data=body({'name','project','reportType','language','variant','contentBase64','review','scope','acceptRevisions'})
            if data.get('project') not in allowed:raise Denied(403,'请选择有权限的检测项目')
            return response(call('layout-inspect',data))
        data=body({'draftId','changes','confirmed','project','edits','clearResiduals'})
        if data.get('project')not in allowed:raise Denied(403,'项目权限已变化')
        result=call('layout-publish',data)
        add_operation_audit('document_form.layout.publish','document_form',result['id'],
                            after={'version':result['version'],'sha':result['sha']})
        db.session.commit()
        return response(result)
    if op=='options':
        if not has_function_permission(user,'entrust.sample_register.view'):
            raise Denied(403,'需要样品登记权限')
        data=body({'versionId'})
        if not provider():return response(dict(items=[]))
        allowed=projects(user)
        choices=call('layout-list',{})['items']
        vid=data.get('versionId')
        if vid and not any(r['id']==vid for r in choices):
            choices.append(get_layout(vid))
        return response(dict(items=[dict(row,projectInfo=allowed[row['project']])
                                    for row in choices if row['project']in allowed]))
    if op not in ('status','generate','check','accepted','attach'):
        raise Denied(404,'未知模板操作')
    data=body({'number'} | ({'copyId','contentBase64'}if op=='check'else {'copyId'}if op in ('accepted','attach')else set()))
    number=data.pop('number',None)
    if not isinstance(number,str)or not number:raise ValueError('未选择报告')
    report,_,writable=business(user,'report',number,'')
    raw=(report.detail or {}).get('rawSample') or {}
    binding=raw.get('layoutBinding')
    if not binding:
        if op=='status':return response(dict(bound=False))
        raise Denied(409,'当前样品没有已确认的报告模板')
    if not writable and op!='status':raise Denied(409,'当前报告阶段不允许操作')
    plan=get_layout(binding['versionId'])
    from ..models import Project
    p=db.session.get(Project,int(plan['project']))
    if not p:raise Denied(409,'原项目已不存在')
    project = dict(code=p.number_code or p.display_code or p.code, name=p.name,
                   department=p.department.name if p.department else '')

    def context_for(current):
        raw = (current.detail or {}).get('rawSample') or {}
        link = raw.get('layoutBinding') or {}
        if link.get('versionId') != plan['id'] or not matching(plan,raw,project):
            raise Denied(409,'样品与模板项目或类型已不一致，请先核对登记信息')
        values = business_values('report',current,None,plan['fields'])
        values.update(checked_values(link,plan))
        return values

    context = context_for(report)
    ref=hashlib.sha256(f'layout:{report.id}:{number}'.encode()).hexdigest()
    payload = dict(data,context=context,record=ref,versionId=plan['id'])
    if op == 'attach':
        artifact = call('layout-accepted',payload)
        result = attach_work_copy(user, report, plan, payload, artifact, context_for=context_for)
        db.session.commit()
        return response(result)
    result=call('layout-'+op,payload)
    if op=='status':
        return response(dict(result,bound=True,writable=writable,name=plan['name'],version=plan['version'],
                             reportType=plan['reportType'],missing=[x['label']for x in plan['fields'] if not context.get(x['key'])]))
    if op in ('generate','check'):
        add_operation_audit('document_form.layout.'+op,'report',number,
                            success=op!='check' or result.get('accepted') is True,
                            after={'layout':plan['id'],'sha':result.get('sha256',result.get('sha')),
                                   'accepted':result.get('accepted'),'changed':result.get('changed',[])})
        db.session.commit()
    return response(result)
