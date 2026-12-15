import {describe,expect,it,vi,beforeEach} from 'vitest'
import {flushPromises,mount} from '@vue/test-utils'
import {routeLocationKey} from 'vue-router'
import {platformRequest} from '../../services/platform/http'
import Mapping from '../../views/system/TemplateMappingView.vue'
import FormEntry from './DocumentFormEntry.vue'

vi.mock('../../services/platform/http',()=>({platformRequest:vi.fn(),getSessionToken:()=>''}))
const send=vi.mocked(platformRequest)
const v1={name:'A',id:'a1',version:1,kind:'entrust',active:true,inUse:false}
const v2={...v1,name:'B',id:'b1'}
let enabled:boolean
let inUse:boolean
beforeEach(()=>{
  enabled=true
  inUse=false
  send.mockReset().mockImplementation(async (path,opts)=>{
    if(path.endsWith('/status'))return {documentForms:{enabled,canManage:enabled}}
    if(path==='/api/system/templates')return {items:[],systemFields:[]}
    if(path.endsWith('/list'))return {items:[{...v1,inUse},v2]}
    if(path.endsWith('/inspect'))return {kind:'entrust',name:'B',sha:'sha',draftId:'t',catalog:{},warnings:[],blocked:[],
      slots:[{source:'extra',type:'text',label:'特殊备注',id:'s0',where:'段落1',choices:[]}]}
    if(path.endsWith('/publish'))return v2
    if(path.endsWith('/open'))return {...((opts!.body as {versionId:string}).versionId==='a1'?v1:v2),
      fields:[],values:{},context:{},writable:true,revision:0}
    throw new Error(path)
  })
})

describe('受控表单与原始模板入口',()=>{
  it('shows only the original workflow when the integration is off',async()=>{
    enabled=false
    const wrapper=mount(Mapping)
    await flushPromises()
    expect(wrapper.get('#tpl-kind').isVisible()).toBe(true)
    expect(wrapper.find('[data-test=form-admin]').exists()).toBe(false)
    expect(wrapper.find('[data-test=manual-mode]').exists()).toBe(false)
  })
  it('separates the original workflow, keeps the draft when switching and links to the published version',async()=>{
    const wrapper=mount(Mapping,{attachTo:document.body})
    await flushPromises()
    expect(wrapper.get('#tpl-kind').isVisible()).toBe(false)
    await wrapper.get('[data-test=form-kind]').setValue('entrust')
    await flushPromises()
    const file=wrapper.get('[data-test=form-file]')
    Object.defineProperty(file.element,'files',{value:[new File(['x'],'B.docx')]})
    await file.trigger('change')
    await wrapper.get('[data-test=inspect]').trigger('click')
    await vi.waitFor(()=>expect(wrapper.text()).toContain('特殊备注'))
    await wrapper.get('[data-test=manual-mode]').trigger('click')
    expect(wrapper.get('[data-test=manual-mode]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('#tpl-kind').isVisible()).toBe(true)
    expect(wrapper.get('[data-test=form-admin]').isVisible()).toBe(false)
    await wrapper.get('[data-test=assisted-mode]').trigger('click')
    await wrapper.get('[data-test=confirm]').setValue(true)
    await wrapper.get('[data-test=publish]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test=enter-business]').attributes('href')).toBe('#/inspection/entrust/registration?documentForm=b1')
    wrapper.unmount()
  })
  it.each([['b1',false,'b1'],['b1',true,'a1'],['unlisted',false,'a1']] as const)(
    'selects only an authorized template on a fresh record (%s, saved %s)',async(id,saved,expected)=>{
      inUse=saved
      const wrapper=mount(FormEntry,{props:{kind:'entrust',number:'E-2'},global:{provide:{
        [routeLocationKey as symbol]:{query:{documentForm:id}}}}})
      await flushPromises()
      await wrapper.get('[data-test=open-forms]').trigger('click')
      await flushPromises()
      expect(send.mock.calls.find(([p])=>p.endsWith('/open'))?.[1]?.body).toMatchObject({versionId:expected})
    })
})
