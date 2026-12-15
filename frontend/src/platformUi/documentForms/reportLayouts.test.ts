import { afterEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive, ref } from 'vue'
import { flushPromises } from '@vue/test-utils'
import { useLayouts, type Binding } from './reportLayouts'
import { formStatus, submit } from './api'

vi.mock('./api', () => ({formStatus:vi.fn(),submit:vi.fn()}))
const scope = () => {
  const run = effectScope()
  const sample = reactive({
    schemeCode: 'A', schemeName: '材料', testDept:'检验室', reportCategory:'普通',
    reportType:'产品报告', reportLanguage:'CN', reportTemplateVariant:'Standard',
    layoutBinding:null as Binding|null,
  })
  const state = run.run(()=>useLayouts(sample,()=>true,ref(false)))!
  return {sample,state,stop:()=>run.stop()}
}
const product = {id:'a', projectInfo:{code:'A', name:'材料',department:'检验室'},
  name:'产品',reportType:'产品报告',language:'CN',variant:'Standard',
  fields:[{key:'ext_a',source:'extra',label:'生产批次'}]}
const sampling = {...product,id:'b',reportType:'抽样报告',language:'EN',variant:'Extended',
  fields:[{key:'SamplingPlace',source:'standard',label:'抽样地点'}]}
function enabled(items:unknown[]){
  vi.mocked(formStatus).mockResolvedValue({enabled:true,canManage:false})
  vi.mocked(submit).mockResolvedValue({items})
}
afterEach(()=>vi.resetAllMocks())

it('同编号选不同模板只提交有效补充项，切回恢复本次未保存值',async()=>{
  enabled([product,sampling])
  const {sample,state,stop}=scope()
  await flushPromises()
  expect(state.validate()).toContain('请选择')
  state.pick('a')
  expect(state.hasSampling.value).toBe(false)
  sample.layoutBinding!.values.ext_a='批次一'
  state.pick('b')
  expect(sample.layoutBinding).toEqual({versionId:'b',values:{}})
  expect(state.hasSampling.value).toBe(true)
  expect([sample.reportType,sample.reportLanguage,sample.reportTemplateVariant]).toEqual(['抽样报告','EN','Extended'])
  state.pick('a')
  expect(sample.layoutBinding?.values.ext_a).toBe('批次一')
  sample.schemeCode='B'
  await nextTick()
  expect(sample.layoutBinding).toBeNull()
  expect(state.validate()).toBe('')
  stop()
})

it('同名同编号跨部门不可串用，只有一个适用版本时自动选择',async()=>{
  enabled([product,{...sampling,projectInfo:{...sampling.projectInfo,department:'另一检验室'}}])
  const {sample,state,stop}=scope()
  await flushPromises()
  expect(state.matches.value).toHaveLength(1)
  expect(sample.layoutBinding?.versionId).toBe('a')
  stop()
})

it('保留已停用的历史绑定，服务未启用时不改变旧登记',async()=>{
  enabled([product,{...sampling,active:false}])
  const previous=scope()
  previous.sample.layoutBinding={versionId:'b',values:{}}
  await flushPromises()
  expect(previous.state.selected.value?.id).toBe('b')
  previous.stop()
  vi.mocked(formStatus).mockResolvedValue({enabled:false,canManage:false})
  const {sample,state,stop}=scope()
  await flushPromises()
  expect(sample.layoutBinding).toBeNull()
  expect(state.hasSampling.value).toBe(true)
  expect(state.validate()).toBe('')
  stop()
})
