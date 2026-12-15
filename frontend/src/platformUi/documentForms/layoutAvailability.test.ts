import { afterEach, expect, it, vi } from 'vitest'
import { effectScope, reactive, ref } from 'vue'
import { flushPromises } from '@vue/test-utils'
import { formStatus, submit } from './api'
import { useLayouts, type Binding } from './reportLayouts'

vi.mock('./api', () => ({ formStatus:vi.fn(), submit:vi.fn() }))
const scopes: ReturnType<typeof effectScope>[]=[]
afterEach(()=>{scopes.splice(0).forEach(s=>s.stop());vi.resetAllMocks()})
function sample(layoutBinding:Binding|null=null){
  const scope=effectScope()
  scopes.push(scope)
  const row=reactive({schemeCode:'PR',schemeName:'材料',testDept:'检测室',reportType:'产品报告',reportLanguage:'CN',reportTemplateVariant:'Standard',reportCategory:'普通',layoutBinding})
  const state=scope.run(()=>useLayouts(row,()=>true,ref(false)))!
  return {row,state}
}
it('未绑定的样品在可选状态查询未完成或网络失败时仍可走内置登记',async()=>{
  vi.mocked(formStatus).mockRejectedValue(new Error('状态暂不可用'))
  const {state}=sample()
  expect(state.validate()).toBe('')
  await flushPromises()
  expect(state.validate()).toBe('')
  expect(submit).not.toHaveBeenCalled()
})
it('已绑定的历史版本在状态查询失败时仍拦截且保留原值',async()=>{
  vi.mocked(formStatus).mockRejectedValue(new Error('状态暂不可用'))
  const binding={versionId:'saved',values:{a:'保留'}}
  const {state,row}=sample(binding)
  expect(state.validate()).not.toBe('')
  await flushPromises()
  expect(state.validate()).not.toBe('')
  expect(row.layoutBinding).toEqual(binding)
})
it('服务开启后项目选项查询失败必须拦截',async()=>{
  vi.mocked(formStatus).mockResolvedValue({enabled:true,canManage:false})
  vi.mocked(submit).mockRejectedValue(new Error('选项暂不可用'))
  const {state}=sample()
  await flushPromises()
  expect(state.validate()).toContain('选项暂不可用')
})
