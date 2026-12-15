import {describe,expect,it,vi,beforeEach} from 'vitest'
import {mount,flushPromises} from '@vue/test-utils'
import FormAdmin from './DocumentFormAdmin.vue'
import FormEntry from './DocumentFormEntry.vue'
import {platformRequest} from '../../services/platform/http'

vi.mock('../../services/platform/http',()=>({platformRequest:vi.fn()}))
const send=vi.mocked(platformRequest)
const meta={id:'v1',version:1,name:'样单',kind:'report',sha:'1234567890'}
const schema={...meta,fields:[
  {source:'standard',key:'SampleName',type:'text',label:'样品名称',count:2},
  {source:'extra',key:'ext_x',type:'number',label:'试验周期',required:true,count:1}
],values:{ext_x:'15'},context:{SampleName:'外窗'},revision:1,writable:true}
let docs=0
beforeEach(()=>{
  docs=0
  send.mockReset().mockImplementation(async (path)=>{
    if(path.endsWith('/status'))return {documentForms:{enabled:true,canManage:true}}
    if(path.endsWith('/list'))return {items:[meta]}
    if(path.endsWith('/open'))return schema
    if(path.endsWith('/save'))return {revision:2,values:{ext_x:'16'}}
    if(path.endsWith('/inspect'))return {kind:'report',name:'表单',sha:'1234',draftId:'draft',catalog:{SampleName:'样品名称'},blocked:[],warnings:[],
      slots:Array.from({length:24},(_,i)=>({id:'s'+i,source:'extra',label:'参数'+i,type:'text',where:'表'+i,choices:[]}))}
    if(path.endsWith('/publish')){docs++;return schema}
    throw Error(path)
  })
})

describe('外部表单',()=>{
  it('does not require per-field configuration for new fields',async()=>{
    const view=mount(FormAdmin)
    await flushPromises()
    const input=view.get('[data-test="form-file"]')
    Object.defineProperty(input.element,'files',{value:[new File(['fixture'],'表单.docx')]})
    await input.trigger('change')
    await view.get('[data-test="inspect"]').trigger('click')
    await vi.waitFor(()=>expect(view.text()).toContain('参数23'))
    await view.get('[data-test="confirm"]').setValue(true)
    await view.get('[data-test="publish"]').trigger('click')
    await flushPromises()
    expect(docs).toBe(1)
    expect(send.mock.calls.find(([url])=>url.endsWith('/publish'))?.[1]?.body).toEqual({draftId:'draft',changes:{},confirmed:true})
  })
  it('never posts business values and resets on a different business number',async()=>{
    const view=mount(FormEntry,{props:{kind:'report',number:'N1'}})
    await flushPromises()
    await view.get('[data-test="open-forms"]').trigger('click')
    await flushPromises()
    expect(view.text()).toContain('外窗')
    await view.get('[data-field="ext_x"]').setValue('16')
    await view.get('[data-test="save-form"]').trigger('click')
    await flushPromises()
    expect(send.mock.calls.find(([url])=>url.endsWith('/save'))?.[1]?.body).toEqual({
      kind:'report',number:'N1',versionId:'v1',revision:1,values:{ext_x:'16'}})
    await view.setProps({number:'N2'})
    expect(view.text()).not.toContain('外窗')
  })
})


it('keeps a newly activated blank visible and supports inherited multi selection',async()=>{
  const view=mount(FormAdmin)
  await flushPromises()
  send.mockResolvedValueOnce({...meta,draftId:'d',catalog:{SampleName:'样品名称'},blocked:[],warnings:[],slots:[
    {id:'s0',source:'ignore',manual:true,type:'text',label:'未命名位置',where:'第1行',choices:[]},
    {id:'s1',source:'extra',type:'multi',label:'选项',where:'第2行',choices:['一','二'],marks:[0,3]}]})
  const input=view.get('[data-test="form-file"]')
  Object.defineProperty(input.element,'files',{value:[new File(['x'],'a.docx')]})
  await input.trigger('change')
  await view.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(()=>expect(view.text()).toContain('第2行'))
  expect(view.get('select[aria-label="第2行字段类型"]').findAll('option').map(o=>o.text())).toEqual(['单选','多选'])
  const blank=view.findAll('button').find(b=>b.text().includes('保留原样'))!
  await blank.trigger('click')
  await view.get('select[aria-label="第1行取值来源"]').setValue('extra')
  const label=view.get('input[aria-label="第1行字段名"]')
  await label.setValue('新位置')
  await view.get('[data-test="confirm"]').setValue(true)
  await view.get('[data-test="publish"]').trigger('click')
  await flushPromises()
  expect(send.mock.calls.find(([url])=>url.endsWith('/publish'))?.[1]?.body).toMatchObject({changes:{s0:{label:'新位置',source:'extra'}}})
})

it('renders multi selections as checkboxes and sends only selected values',async()=>{
  const view=mount(FormEntry,{props:{kind:'report',number:'N1'}})
  await flushPromises()
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,fields:[
    {key:'ext_box',source:'extra',label:'存放方式',type:'multi',required:true,choices:[' A','B','C'],count:1}],values:{ext_box:'["B"]'}})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  const choices=view.findAll('input[type=checkbox]')
  expect(choices).toHaveLength(3)
  expect((choices[1].element as HTMLInputElement).checked).toBe(true)
  await choices[2].setValue(true)
  await view.get('[data-test="save-form"]').trigger('click')
  await flushPromises()
  expect(send.mock.calls.find(([url])=>url.endsWith('/save'))?.[1]?.body).toMatchObject({values:{ext_box:'["B","C"]'}})
})


it('uses a single scoped sample by default and lets operators choose multiple saved samples separately',async()=>{
  const view=mount(FormEntry,{props:{kind:'entrust',number:'WT-A'}})
  await flushPromises()
  const a={number:'R-A',sampleNo:'SY-A'},b={number:'R-B',sampleNo:'SY-B'}
  const samples=[a]
  send.mockImplementation(async path=>{
    if(path.endsWith('/list'))return {samples,items:[meta]}
    if(path.endsWith('/open'))return {...schema,kind:'entrust',contextStamp:'stamp'}
    throw Error(path)
  })
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  expect(view.get('[data-test="form-sample"]').element).toHaveProperty('value','R-A')
  expect(send.mock.calls.filter(([url])=>url.endsWith('/open')).at(-1)?.[1]?.body).toMatchObject({sampleReportNo:'R-A'})
  samples.push(b)
  await view.setProps({number:'WT-B'})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  expect(view.get('[data-test="form-sample"]').element).toHaveProperty('value','')
  await view.get('[data-test="form-sample"]').setValue('R-B')
  await flushPromises()
  expect(send.mock.calls.filter(([url])=>url.endsWith('/open')).at(-1)?.[1]?.body).toMatchObject({sampleReportNo:'R-B',number:'WT-B'})
  await view.get('[data-field="ext_x"]').setValue("333")
  expect(view.get('[data-test="form-sample"]').attributes('disabled')).toBeDefined()
})


it('names a repeated empty column once while keeping other blanks untouched',async()=>{
  const view=mount(FormAdmin)
  await flushPromises()
  send.mockResolvedValueOnce({...meta,draftId:'draft-2',catalog:{},blocked:[],warnings:[],slots:
    Array.from({length:5},(_,i)=>({id:'s'+i,source:'ignore',manual:true,type:'text',label:'未命名位置',where:'单元格'+i,choices:[],
      series:i<4?{id:'batch1',count:4,label:'表1 第3列'}:undefined}))})
  const input=view.get('[data-test="form-file"]')
  Object.defineProperty(input.element,'files',{value:[new File(['f'],'新模板.docx')]})
  await input.trigger('change')
  await view.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(()=>expect(view.find('[data-test="series-title"]').exists()).toBe(true))
  await view.get('[data-test="series-title"]').setValue('复测结果')
  await view.get('[data-test="series-add"]').trigger('click')
  await view.get('[data-test="confirm"]').setValue(true)
  await view.get('[data-test="publish"]').trigger('click')
  await flushPromises()
  expect(send.mock.calls.find(([url])=>url.endsWith('/publish'))?.[1]?.body).toMatchObject({
    changes:Object.fromEntries([0,1,2,3].map(i=>['s'+i,{source:'extra',label:'复测结果'}]))})
  expect(JSON.stringify(send.mock.calls.find(([url])=>url.endsWith('/publish'))?.[1]?.body)).not.toContain('"s4"')
})

it('sends a business stamp and optional layout setting without exposing system fields',async()=>{
  const view=mount(FormEntry,{props:{kind:'report',number:'N4'}})
  await flushPromises()
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,contextStamp:'source-id',revision:4})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  const toggle=view.get('[data-test="compact"]')
  expect((toggle.element as HTMLInputElement).checked).toBe(false)
  await toggle.setValue(true)
  await view.get('[data-test="generate-form"]').trigger('click')
  await flushPromises()
  expect(send.mock.calls.find(([url])=>url.endsWith('/generate'))?.[1]?.body).toEqual({
    kind:'report',number:'N4',versionId:'v1',revision:4,contextStamp:'source-id',compact:true})
})


it('shows repeated rows together, validates a pasted rectangle and supports undo without saving',async()=>{
  const view=mount(FormEntry,{props:{kind:'report',number:'N5'}})
  await flushPromises()
  const fields=Array.from({length:6},(_,i)=>({key:'ext_'+i,group:'记录'+(1+Math.floor(i/2)),
    label:i%2?'观察记录':'测量值',type:i%2?'text':'number',source:'extra',count:1}))
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,fields,values:{ext_0:'0.100'}})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  expect(view.findAll('[data-test="field-grid"] tbody tr')).toHaveLength(3)
  const first=view.get('[data-field="ext_0"]')
  const paste=(text:string)=>first.trigger('paste',{clipboardData:{getData:()=>text}})
  await paste('0.31\tok\r\n12.2\tbad\t超列')
  expect(view.text()).toContain('列数')
  expect((first.element as HTMLInputElement).value).toEqual('0.100')
  await paste('12.1\tOK\n非法\tOK')
  expect(view.text()).toContain('数值')
  expect((first.element as HTMLInputElement).value).toEqual('0.100')
  await paste('0.310\t甲\r\n12.200\t乙\r\n')
  expect((first.element as HTMLInputElement).value).toEqual('0.100')
  await view.get('[data-test="apply-paste"]').trigger('click')
  expect((first.element as HTMLInputElement).value).toEqual('0.310')
  expect((view.get('[data-field="ext_3"]').element as HTMLInputElement).value).toEqual('乙')
  expect(view.text()).toContain('未保存')
  await view.get('[data-test="undo-paste"]').trigger('click')
  expect((first.element as HTMLInputElement).value).toEqual('0.100')
  expect((view.get('[data-field="ext_3"]').element as HTMLInputElement).value).toEqual('')
  expect(send.mock.calls.every(([url])=>!url.endsWith('/save'))).toBe(true)
})


it('requires a separate example table decision and uses one action for its cells',async()=>{
  const view=mount(FormAdmin)
  await flushPromises()
  send.mockResolvedValueOnce({...meta,draftId:'draft-3',catalog:{},blocked:[],warnings:[],slots:
    Array.from({length:6},(_,i)=>({id:'s'+i,source:'review',type:'text',label:'列'+i%2,where:'位置'+i,choices:[],
      sampleTable:{id:'group',label:'明细1',count:6}}))})
  const input=view.get('[data-test="form-file"]')
  Object.defineProperty(input.element,'files',{value:[new File(['x'],'含示例.docx')]})
  await input.trigger('change')
  await view.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(()=>expect(view.text()).toContain('明细1'))
  await view.get('[data-test="confirm"]').setValue(true)
  expect(view.get('[data-test="publish"]').attributes('disabled')).toBeDefined()
  await view.get('[data-test="clear-examples"]').trigger('click')
  expect((view.get('[data-test="confirm"]').element as HTMLInputElement).checked).toBe(false)
  await view.get('[data-test="confirm"]').setValue(true)
  await view.get('[data-test="publish"]').trigger('click')
  await flushPromises()
  expect(send.mock.calls.find(([url])=>url.endsWith('/publish'))?.[1]?.body).toMatchObject({
    changes:Object.fromEntries([0,1,2,3,4,5].map(i=>['s'+i,{source:'extra'}]))})
})


it('keeps scrolling headers opaque and shows the actual number of fillable locations',async()=>{
  const view=mount(FormAdmin)
  await flushPromises()
  send.mockResolvedValueOnce({...meta,draftId:'d',catalog:{},blocked:[],warnings:[],slots:[
    {id:'s0',source:'locked',type:'text',label:'签字',where:'位置1',choices:[]},
    {id:'s1',source:'extra',type:'text',label:'合同名称',where:'位置2',choices:[]}]})
  const input=view.get('[data-test="form-file"]')
  Object.defineProperty(input.element,'files',{value:[new File(['doc'],'模板.docx')]})
  await input.trigger('change')
  await view.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(()=>expect(view.text()).toContain('合同名称'))
  expect(view.text()).toContain('填写位置 1')
  expect(view.get('thead').classes()).toContain('bg-body')
  const entry=mount(FormEntry,{props:{kind:'report',number:'N5'}})
  await flushPromises()
  const fields=[1,2].map(i=>({key:'item'+i,label:'里程',group:'位置'+i,type:'number',source:'extra',count:1}))
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,fields,values:{}})
  await entry.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  expect(entry.get('[data-test="field-grid"] thead').classes()).toContain('bg-body')
})


it('offers only verified, unchanged report copies for attachment and posts a reference only',async()=>{
  const view=mount(FormEntry,{props:{kind:'report',number:'N-23'}})
  await flushPromises()
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,copyId:'confirmed',accepted:true,revision:3})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  const attach=view.get('[data-test="attach-form"]')
  send.mockResolvedValueOnce({name:'存档.docx',category:'other'})
  await attach.trigger('click')
  await flushPromises()
  expect(send.mock.calls.find(([url])=>url.endsWith('/attach'))?.[1]?.body).toEqual({
    kind:'report',number:'N-23',versionId:'v1',revision:3,copyId:'confirmed'})
  expect(view.text()).toContain('其他附件')
  await view.get('[data-field="ext_x"]').setValue('22')
  expect(view.find('[data-test="attach-form"]').exists()).toBe(false)
})


it('shows provider notices at point of entry and clears them when the order changes',async()=>{
  const view=mount(FormEntry,{props:{kind:'report',number:'N-01'}})
  await flushPromises()
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,notices:['请逐单复核固定文字']})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  expect(view.text()).toContain('请逐单复核固定文字')
  await view.setProps({number:'N-02'})
  expect(view.text()).not.toContain('请逐单复核固定文字')
})


it('preserves the selected template name on replacement and forgets another source sample',async()=>{
  send.mockReset().mockResolvedValueOnce({documentForms:{enabled:true,canManage:true}})
    .mockResolvedValueOnce({items:[meta]})
    .mockResolvedValueOnce({...meta,draftId:'d',catalog:{},slots:[],blocked:[],warnings:[]})
  const view=mount(FormAdmin)
  await flushPromises()
  expect(view.text()).not.toContain('本机处理')
  const source=view.get('[data-test="form-file"]')
  const sample=view.findAll('input[type=file]')[1]
  const upload=async (element:typeof source, filename:string)=>{
    Object.defineProperty(element.element,'files',{value:[new File(['x'],filename)],configurable:true})
    await element.trigger('change')
  }
  await upload(source,'旧原件.docx')
  await upload(sample,'上一个客户的脱敏成稿.docx')
  await view.get('[title="使用此名称发布新版本"]').trigger('click')
  await upload(source,'新版原件.docx')
  expect((view.get('[data-test="form-name"]').element as HTMLInputElement).value).toBe('样单')
  await view.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(()=>expect(send).toHaveBeenCalledTimes(3))
  const body=send.mock.calls[2][1]!.body as {name:string;sampleBase64?:string}
  expect(body.name).toBe('样单')
  expect(body.sampleBase64).toBeUndefined()
})


it('requires one populated row and only the required cells of rows that were started',async()=>{
  const view=mount(FormEntry,{props:{kind:'entrust',number:'N1'}})
  await flushPromises()
  const fields=[1,2,3].flatMap(i=>[1,2].map(j=>({key:'c'+i+j,source:'extra',type:'text',rowSet:'batch',group:'行'+i,label:'列'+j,count:1,required:j===2})))
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,values:{},fields})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  const generate=view.get('[data-test="generate-form"]')
  expect(generate.attributes()).toHaveProperty('disabled')
  expect(view.text()).toContain('缺 1 个必填项')
  await view.get('[data-field="c22"]').setValue('填第二行')
  expect(generate.attributes()).not.toHaveProperty('disabled')
  await view.get('[data-field="c31"]').setValue('也填第三行')
  expect(generate.attributes()).toHaveProperty('disabled')
  await view.get('[data-field="c32"]').setValue('第三行已全')
  expect(generate.attributes()).not.toHaveProperty('disabled')
  expect(view.text()).toContain('空行')
})

it('describes non-text verification failures without claiming zero changes',async()=>{
  const view=mount(FormEntry,{props:{kind:'report',number:'R9'}})
  await flushPromises()
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,copyId:'abc123'})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  const field=view.get('[data-test="check-file"]')
  Object.defineProperty(field.element,'files',{value:[new File(['x'],'layout.docx')]})
  await field.trigger('change')
  send.mockResolvedValueOnce({same:false,count:0,flags:['页眉图形已变化'],diff:[]})
  await view.get('[data-test="check-form"]').trigger('click')
  await vi.waitFor(()=>expect(view.get('[data-test="form-result"]').text()).toContain('页眉图形已变化'))
  expect(view.get('[data-test="form-result"]').text()).not.toContain('0 处差异')
  expect(view.find('[data-test="accepted-form"]').exists()).toBe(false)
})


it('copies an edited definition within one proposed column and supports undo before release',async()=>{
  const view=mount(FormAdmin)
  await flushPromises()
  send.mockResolvedValueOnce({...meta,draftId:'d',catalog:{},blocked:[],warnings:[],slots:
    Array.from({length:7},(_,i)=>({id:'s'+i,where:'坐标'+i,group:'项'+i,source:i===5?'locked':i===6?'standard':'extra',key:i===6?'A':'',
      type:'text',choices:[],label:'分析指标',required:false,columnGroup:i===3||i===4?'second':'first'}))})
  const field=view.get('[data-test="form-file"]')
  Object.defineProperty(field.element,'files',{value:[new File(['x'],'分析.docx')]})
  await field.trigger('change')
  await view.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(()=>expect(view.text()).toContain('坐标0'))
  const control=(n:number)=>view.get('[aria-label="坐标'+n+'字段名"]')
  const title=(n:number)=>(control(n).element as HTMLInputElement).value
  await control(0).setValue('改名')
  await view.get('[aria-label="坐标0字段类型"]').setValue('number')
  await view.get('[data-test="confirm"]').setValue(true)
  const action=()=>view.get('[data-test=apply-column]')
  expect(action().text()).toContain('3')
  await action().trigger('click')
  expect(title(2)).toBe('改名')
  expect(title(3)).toBe('分析指标')
  expect((view.get('[aria-label="坐标1字段类型"]').element as HTMLSelectElement).value).toBe('number')
  expect((view.get('[data-test=confirm]').element as HTMLInputElement).checked).toBe(false)
  await view.get('[data-test=undo-column]').trigger('click')
  expect(title(0)).toBe('改名')
  expect(title(2)).toBe('分析指标')
  await action().trigger('click')
  await view.get('[data-test="confirm"]').setValue(true)
  await view.get('[data-test="publish"]').trigger('click')
  await flushPromises()
  const body=send.mock.calls.find(([p])=>p.endsWith('/publish'))![1]!.body as {changes:Record<string,unknown>}
  expect(Object.keys(body.changes).sort()).toEqual(['s0','s1','s2'])
  expect(body.changes.s1).toMatchObject({label:'改名',type:'number'})
})

it('does not show mandatory prompts on unused rows',async()=>{
  const view=mount(FormEntry,{props:{kind:'entrust',number:'N2'}})
  await flushPromises()
  const fields=[1,2,3].flatMap(i=>[1,2].map(j=>({key:'v'+i+j,source:'extra',type:'text',rowSet:'lot',group:'行'+i,label:'列'+j,count:1,required:j===2})))
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,values:{},fields})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  const v=(n:number)=>view.get('[data-field="v'+n+'"]')
  expect(v(12).attributes('aria-required')).toBe('true')
  expect(v(22).attributes('placeholder')).not.toBe('必填')
  await v(21).setValue('只填第二行')
  expect(v(12).attributes('aria-required')).not.toBe('true')
  expect(v(22).attributes('aria-required')).toBe('true')
  expect(v(22).attributes('placeholder')).toBe('必填')
  await v(22).setValue('已完成')
  expect(v(32).attributes('aria-required')).not.toBe('true')
})


it('presents a suggested layout as a new draft and clears it when the input changes',async()=>{
  const view=mount(FormEntry,{props:{kind:'report',number:'R5'}})
  await flushPromises()
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,copyId:'current'})
  await view.get('[data-test=open-forms]').trigger('click')
  await flushPromises()
  const file=view.get('[data-test=check-file]')
  Object.defineProperty(file.element,'files',{value:[new File(['x'],'working.docx')]})
  await file.trigger('change')
  send.mockResolvedValueOnce({same:false,accepted:false,count:0,flags:['图形已变化'],diff:[],
    layoutDraft:{versionId:'v1',copyId:'current',contentBase64:'eA==',paragraphs:3,sha256:'f1'}})
  await view.get('[data-test=check-form]').trigger('click')
  await vi.waitFor(()=>expect(view.find('[data-test=layout-draft]').exists()).toBe(true))
  expect(view.text()).toContain('3 个段落')
  expect(view.text()).toContain('重新上传')
  expect(view.find('[data-test=attach-form]').exists()).toBe(false)
  await file.trigger('change')
  expect(view.find('[data-test=layout-draft]').exists()).toBe(false)
})


it('accepts a preserved single checkbox without inventing a second option',async()=>{
  const view=mount(FormAdmin)
  await flushPromises()
  send.mockResolvedValueOnce({...meta,draftId:'d',catalog:{},blocked:[],warnings:[],slots:[
    {id:'s0',type:'multi',where:'附加服务',label:'其他',marks:[0],choices:['加急处理'],source:'extra'}]})
  const source=view.get('[data-test=form-file]')
  Object.defineProperty(source.element,'files',{value:[new File(['a'],'test.docx')]})
  await source.trigger('change')
  await view.get('[data-test=inspect]').trigger('click')
  await vi.waitFor(()=>expect(view.text()).toContain('加急处理'))
  await view.get('[data-test=confirm]').setValue(true)
  expect(view.get('[data-test=publish]').attributes('disabled')).toBeUndefined()
  expect(view.get('[aria-label="附加服务字段类型"]').findAll('option')).toHaveLength(1)
})

it('directs the user back to the business record for a required standard value',async()=>{
  const view=mount(FormEntry,{props:{kind:'entrust',number:'N3'}})
  await flushPromises()
  const fields=[{...schema.fields[0],required:true}]
  send.mockResolvedValueOnce({items:[meta]}).mockResolvedValueOnce({...schema,values:{},fields,context:{SampleName:''}})
  await view.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  expect(view.get('[data-test=generate-form]').attributes('disabled')).toBeDefined()
  expect(view.text()).toContain('请先在原单据补填')
  expect(view.text()).toContain('样品名称')
})
