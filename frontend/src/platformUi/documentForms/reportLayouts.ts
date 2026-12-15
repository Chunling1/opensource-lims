import { computed, ref, watch, type Ref } from 'vue'
import { formStatus, submit } from './api'

export type ProjectInfo = { id:string; code:string; name:string; department:string }
export type Field = {key:string; label:string; source:'standard'|'extra'}
export type Version = {
  id:string; project:string; reportType:string; name:string; version:number
  language:string; variant:string; fields:Field[]; active?:boolean; projectInfo:ProjectInfo
}
export type Binding = {versionId:string; values:Record<string,string>}
type Sample = {
  reportType:string; reportLanguage:string; reportTemplateVariant:string; reportCategory:string
  schemeCode:string; schemeName:string; testDept:string; layoutBinding:Binding|null
}
export const layouts = <T>(op:string, data:object={}) => submit<T>('layouts/'+op,data)
export const title = (v:Version) => [v.reportType,v.language==='EN'?'英文':'中文',v.variant==='Extended'?'扩展版':'标准版',v.name,'V'+v.version].join(' · ')
const sampling = new Set(['InspectedUnit','SampleArrivalDate','SamplingDate','SamplingUnit','SamplingQuantity','SamplingPlace','SamplingBase','SealingCondition','TaskSource','SampleGrade'])

export function useLayouts(s:Sample, open:()=>boolean, loading:Ref<boolean>) {
  const options=ref<Version[]>([]), issue=ref(''), waiting=ref(false)
  const enabled=ref(false)
  let epoch=0
  let cache:Record<string,Record<string,string>>={}
  const matches=computed(()=>s.reportCategory!=='普通'?[]:options.value.filter(v=>
    v.projectInfo.code===s.schemeCode && (!s.testDept || !v.projectInfo.department || v.projectInfo.department===s.testDept) && (!s.schemeName || v.projectInfo.name===s.schemeName)))
  const selected=computed(()=>matches.value.find(v=>v.id===s.layoutBinding?.versionId))
  const configured=computed(()=>options.value.length>0)
  const extras=computed(()=>selected.value?.fields.filter(f=>f.source==='extra')||[])
  const hasSampling=computed(()=>!selected.value || selected.value.fields.some(f=>sampling.has(f.key)))
  function pick(id:string) {
    const v=matches.value.find(x=>x.id===id)
    if(s.layoutBinding)cache[s.layoutBinding.versionId]={...s.layoutBinding.values}
    if(!v){s.layoutBinding=null;return}
    s.reportType=v.reportType
    s.reportLanguage=v.language
    s.reportTemplateVariant=v.variant
    s.layoutBinding={versionId:id,values:Object.fromEntries(v.fields.filter(f=>f.source==='extra').map(f=>[f.key,cache[id]?.[f.key]||'']))}
  }
  function reconcile() {
    if(!open()||loading.value||waiting.value||issue.value)return
    if(selected.value)return
    if(s.layoutBinding && !options.value.some(v=>v.id===s.layoutBinding?.versionId)){
      issue.value='当前模板版本无法载入，请重新打开样品核对。';return
    }
    if(s.layoutBinding)pick('')
    const active=matches.value.filter(v=>v.active!==false)
    if(active.length===1)pick(active[0]!.id)
  }
  async function refresh(){
    const run=++epoch
    options.value=[];issue.value='';waiting.value=false;cache={}
    if(!open()||loading.value)return
    waiting.value=true
    try {
      const status=await formStatus()
      if(run!==epoch)return
      enabled.value=!!status?.enabled
      if(!enabled.value)return
      const r=await layouts<{items:Version[]}>('options',s.layoutBinding?{versionId:s.layoutBinding.versionId}:{})
      if(run===epoch)options.value=r.items
    }catch(e){
      if(run===epoch)issue.value=e instanceof Error?e.message:'无法加载模板配置'
    }finally{
      if(run===epoch){waiting.value=false;reconcile()}
    }
  }
  watch([open,loading],refresh,{immediate:true,flush:'post'})
  watch(()=>[s.schemeCode,s.schemeName,s.testDept,s.reportCategory],reconcile,{flush:'post'})
  function validate(){
    // An optional service discovery must not lock an unbound local sample.
    if(!enabled.value && !s.layoutBinding)return ''
    if(waiting.value)return '请等待报告模板加载完成'
    if(s.schemeCode && issue.value)return issue.value
    if(s.layoutBinding && (!selected.value||issue.value))return issue.value||'请核对样品绑定的模板'
    if(matches.value.length && !selected.value)return '请选择本项目要出具的报告类型和模板'
    return ''
  }
  return { configured, matches, selected, extras, hasSampling, issue, pick, validate }
}
