<script setup lang="ts">
import { computed, inject, onMounted, ref, watch } from 'vue'
import { routeLocationKey } from 'vue-router'
import { partition } from './grid'
import FormGrid from './FormGrid.vue'
import { download, fileFrom, formStatus, readFile, submit, type Entry, type FileResult, type Kind,
  type Verification, type Version } from './api'

const props = defineProps<{kind:Kind; number:string; readonly?:boolean}>()
const route = inject(routeLocationKey,null)
const visible = ref(false), expanded = ref(false), busy = ref(false)
const error = ref(''), notice = ref(''), selected = ref('')
const versions = ref<Version[]>([]), form = ref<Entry>(), values = ref<Record<string,string>>({})
interface Sample { number:string; sampleNo:string }
interface Listing {items:Version[];samples?:Sample[]}
const samples = ref<Sample[]>([]), sampleNo = ref('')
const revised = ref<File>(), verified = ref<Verification>(), filter = ref('')
const compact=ref(false)
const pending = computed(() => (form.value?.fields || []).filter(f=>f.source==='extra'))
const standard = computed(() => (form.value?.fields || []).filter(f=>f.source==='standard'))
const missingStandard = computed(()=>standard.value.filter(f=>f.required && !form.value?.context[f.key]?.trim()))
const optionalGaps = computed(()=>standard.value.filter(f=>!f.required && !form.value?.context[f.key]?.trim()))
const writeAudit = ref<FileResult['writeAudit']>()
const requiredKeys = computed(() => {
  const started = new Map<string,Set<string>>()
  const first = new Map<string,string>()
  for (const field of pending.value) {
    if (!field.rowSet || !field.group) continue
    if (!first.has(field.rowSet)) first.set(field.rowSet,field.group)
    if (!values.value[field.key]?.trim()) continue
    if (!started.has(field.rowSet)) started.set(field.rowSet,new Set())
    started.get(field.rowSet)!.add(field.group)
  }
  return new Set(pending.value.filter(f=>{
    if (!f.required) return false
    if (!f.rowSet || !f.group) return true
    return started.get(f.rowSet)?.has(f.group) ?? (first.get(f.rowSet)===f.group)
  }).map(f=>f.key))
})
const missing = computed(()=>pending.value.filter(f=>requiredKeys.value.has(f.key) && !values.value[f.key]?.trim()))
const dirty = computed(() => pending.value.some(f=>(values.value[f.key] || '')!==(form.value?.values[f.key] || '')))
const writable = computed(() => form.value?.writable && !props.readonly)
const layout = computed(()=>partition(pending.value))
const fields = computed(() => layout.value.plain.filter(f=> (f.label+(f.group || '')).includes(filter.value.trim())))
function checkedValues(key:string): string[] {
  const raw=values.value[key]
  if(!raw)return []
  const parsed=JSON.parse(raw)
  return Array.isArray(parsed)?parsed:[]
}
function toggleValue(key:string, choice:string, options:string[]) {
  const chosen=new Set(checkedValues(key))
  if (chosen.has(choice))chosen.delete(choice)
  else chosen.add(choice)
  values.value[key]=chosen.size?JSON.stringify(options.filter(x=>chosen.has(x))):''
}
let epoch = 0
watch(() => [props.kind,props.number], () => {
  ++epoch
  writeAudit.value = undefined
  expanded.value = false
  busy.value = false
  selected.value = error.value = notice.value = filter.value = ''
  form.value = revised.value = verified.value = undefined
  versions.value = []
  samples.value = []
  sampleNo.value = ''
  values.value = {}
})
onMounted(async () => {visible.value = Boolean((await formStatus().catch(()=>undefined))?.enabled)})
function request<T>(op: string, body: object = {}) {
  return submit<T>('entry/'+op,{kind:props.kind,number:props.number,
    ...(sampleNo.value?{sampleReportNo:sampleNo.value}:{}),...body})
}
async function run(fn:(current:number)=>Promise<void>) {
  if (busy.value) return
  const current = ++epoch
  busy.value = true
  error.value = notice.value = ''
  try { await fn(current) }
  catch (e) { if(current===epoch) error.value = e instanceof Error ? e.message : '操作失败' }
  finally { if(current===epoch) busy.value = false }
}
async function open(current:number) {
  writeAudit.value = undefined
  form.value = undefined
  verified.value = undefined
  revised.value = undefined
  filter.value = ''
  compact.value=false
  if (!selected.value) return
  const result = await request<Entry>('open',{versionId:selected.value})
  if(current!==epoch)return
  form.value = result
  values.value = Object.fromEntries(result.fields.filter(f=>f.source==='extra').map(f=>[f.key,result.values[f.key]||'']))
}
async function loadVersions(current:number, initial=false) {
  form.value=undefined
  verified.value=undefined
  revised.value=undefined
  versions.value=[]
  let list=await request<Listing>('list')
  if(current!==epoch)return
  samples.value=list.samples||[]
  if(initial && !sampleNo.value && samples.value.length===1 && !list.items.some(v=>v.inUse)){
    sampleNo.value=samples.value[0].number
    list=await request<Listing>('list')
    if(current!==epoch)return
  }
  versions.value=list.items
  const requested=route?.query.documentForm
  const matching=versions.value.find(v=>v.active!==false && v.id===requested)
  selected.value=(versions.value.find(v=>v.inUse) || matching || versions.value[0])?.id || ''
  await open(current)
}
function toggle() {
  expanded.value = !expanded.value
  if(!expanded.value || form.value) return
  return run(current=>loadVersions(current,true))
}
async function save(current:number) {
  const item=form.value!
  const result=await request<Pick<Entry,'revision'|'values'>>('save',{versionId:item.id,revision:item.revision,values:values.value})
  if(current!==epoch)return
  if(item.revision!==result.revision){
    writeAudit.value = undefined
    item.accepted=false
    item.copyId=''
    verified.value=undefined
    revised.value=undefined
  }
  item.revision=result.revision
  item.values={...result.values}
  values.value={...result.values}
  notice.value='本单字段已保存'
}
function generate() {
  return run(async current=>{
    if(dirty.value || !form.value?.revision)await save(current)
    if(current!==epoch)return
    const item=form.value!
    const result=await request<FileResult>('generate',{versionId:item.id,revision:item.revision,contextStamp:item.contextStamp,compact:compact.value})
    if(current!==epoch)return
    item.copyId=result.copyId
    writeAudit.value = result.writeAudit
    item.accepted=false
    verified.value=undefined
    revised.value=undefined
    download(result,props.number+'_'+item.name+'_填写稿_'+item.copyId.slice(0,8))
    notice.value='已生成填写稿，请使用本次下载的文件调整排版并核对分页。'
  })
}
function check() {
  return run(async current=>{
    const item=form.value!
    verified.value=undefined
    const contentBase64=await readFile(revised.value)
    if(current!==epoch)return
    const result=await request<Verification>('check',{versionId:item.id,revision:item.revision,copyId:item.copyId,contentBase64})
    if(current!==epoch)return
    verified.value=result
    if(result.accepted)item.accepted=true
  })
}
function retrieveLayout(){
  const item=form.value, draft=verified.value?.layoutDraft
  if(!item||!draft||draft.copyId!==item.copyId||draft.versionId!==item.id)return
  download(draft,props.number+'_'+item.name+'_待复核_'+item.copyId.slice(0,8))
}
function attach() {
  return run(async current=>{
    const item=form.value!
    const result=await request<{name:string;reused?:boolean}>('attach',{versionId:item.id,revision:item.revision,copyId:item.copyId})
    if(current===epoch)notice.value=(result.reused?'已在':'已保存至')+'本报告的其他附件 · '+result.name+'。请在原附件列表查看，正式正文保持不变。'
  })
}
function accepted() {
  return run(async current=>{
    const item=form.value!
    const result=await request<FileResult>('accepted',{versionId:item.id,revision:item.revision,copyId:item.copyId})
    if(current===epoch)download(result,props.number+'_'+item.name+'_校核稿')
  })
}
</script>

<template>
  <section v-if="visible" class="card mb-3" data-test="form-entry">
    <header class="card-header d-flex flex-wrap gap-2">
      <div class="d-flex align-items-center gap-2">
        <i class="ti ti-file-type-docx text-primary fs-2" aria-hidden="true"></i>
        <h3 class="card-title">受控{{ kind==='entrust'?'委托单':'报告' }}</h3>
      </div>
      <span class="text-secondary text-break">{{ number || '请在下方选择一份委托单' }}</span>
      <button type="button" class="btn btn-outline-primary btn-sm ms-auto" data-test="open-forms"
        :aria-expanded="expanded" :disabled="busy||!number" @click="toggle">{{ expanded?'收起表单':'录入与下载' }}</button>
    </header>
    <div v-if="expanded" class="card-body">
      <div v-if="busy" class="text-secondary mb-2" role="status">正在处理…</div>
      <div v-if="!busy&&!error&&!versions.length" class="text-secondary">还没有可用模板，请管理员在“系统管理 → 模板与字段映射”中上传并启用。</div>
      <fieldset :disabled="busy" class="m-0 p-0 border-0">
        <div v-if="versions.length" class="row align-items-end g-2 mb-3">
          <label v-if="samples.length" class="col-lg-4"><span class="form-label">取值与保存范围</span>
            <select v-model="sampleNo" class="form-select" data-test="form-sample" :disabled="dirty" @change="run(loadVersions)">
              <option value="">整份委托单</option>
              <option v-for="s in samples" :key="s.number" :value="s.number">{{ s.sampleNo || '样品' }} · {{ s.number }}</option>
            </select>
          </label>
          <label class="col-lg-5"><span class="form-label">选用版本</span>
            <select v-model="selected" class="form-select" data-test="form-version" :disabled="dirty" @change="run(open)">
              <option v-for="v in versions" :key="v.id" :value="v.id">{{ v.name }} · 第 {{ v.version }} 版 {{ v.inUse?'（本单已用）':'' }}</option>
            </select>
          </label>
          <div class="col-auto"><button type="button" class="btn btn-light" :disabled="dirty" @click="run(open)">刷新已保存信息</button></div>
          <div v-if="dirty" class="col-auto"><button type="button" class="btn btn-link" @click="run(open)">放弃未保存修改</button></div>
        </div>
        <template v-if="form">
          <p v-if="samples.length>1&&!sampleNo" class="text-warning">本单有多个关联样品。当前使用委托单原始信息，选择样品后可按样品分别保存。</p>
          <p class="text-secondary">使用本单已保存的数据。先在业务页面保存原信息，再刷新表单。校核稿供核样，正式审批仍按原流程办理。</p>
          <p v-if="pending.some(f=>f.rowSet&&f.required)" class="text-secondary">有必填列的明细至少填写一行，其余空行可留空。已填行需要补齐必填项。</p>
          <div v-if="form.notices?.length" class="alert alert-warning d-block" role="status" data-test="form-notices">
            <strong>本版需要逐单核对</strong>
            <ul class="mb-0"><li v-for="noticeText in form.notices" :key="noticeText">{{ noticeText }}</li></ul>
          </div>
          <div v-if="missingStandard.length" class="alert alert-warning" role="status">
            请先在原单据补填 {{ missingStandard.map(f=>f.label).join('、') }}，保存后刷新已保存信息。
          </div>
          <div v-if="optionalGaps.length" data-test="source-gaps" class="alert alert-warning py-2" role="status">
            原单据有 {{ optionalGaps.length }} 项空值（{{ optionalGaps.map(f=>f.label).join('、') }}）。下载时将留空，如本单适用请先补录并刷新。
          </div>
          <details v-if="standard.length" class="mb-3 bg-light rounded p-3" open>
            <summary class="fw-semibold">已关联 {{ standard.length }} 个业务字段</summary>
            <div class="row g-2 mt-1">
              <div v-for="f in standard" :key="f.key" class="col-sm-6 col-lg-4">
                <small class="text-secondary">{{ f.label }}{{ f.count>1?' · '+f.count+' 处':'' }}</small>
                <div class="text-break" :class="!form.context[f.key]?'text-warning':''">{{ form.context[f.key]||'原单据未填写' }}</div>
              </div>
            </div>
          </details>
          <div v-if="pending.length" class="d-flex flex-wrap gap-2 mb-3 align-items-center">
            <strong>本模板补充信息 · {{ pending.length }} 项</strong>
            <span v-if="missing.length" class="badge bg-orange-lt">缺 {{ missing.length }} 个必填项</span>
            <small v-if="missing[0]" class="text-warning">{{ missing[0].group }} {{ missing[0].label }}</small>
            <div v-if="pending.length>8" class="ms-auto"><input v-model="filter" class="form-control form-control-sm" aria-label="查找补充字段" placeholder="按名称或行号查找"/></div>
          </div>
          <div class="row g-3">
            <div v-for="f in fields" :key="f.key" :class="f.type==='multi'?'col-12':'col-md-6 col-xl-4'">
              <label class="form-label text-break" :for="'field-'+f.key" :class="{ required: requiredKeys.has(f.key) }">{{ f.group?f.group+' · ':'' }}{{ f.label }}{{ f.count>1?' · '+f.count+' 处':'' }}</label>
              <div v-if="f.type==='multi'" :data-field="f.key" role="group" :aria-label="f.label" class="d-flex gap-3 flex-wrap">
                <label v-for="c in f.choices" :key="c" class="form-check mb-0">
                  <input type="checkbox" class="form-check-input" :disabled="!writable" :checked="checkedValues(f.key).includes(c)" @change="toggleValue(f.key,c,f.choices)" />
                  <span class="form-check-label">{{ c }}</span>
                </label>
              </div>
              <select v-else-if="f.type==='choice'" :id="'field-'+f.key" v-model="values[f.key]" :data-field="f.key" class="form-select" :disabled="!writable">
                <option value="">请选择</option><option v-for="v in f.choices" :key="v">{{ v }}</option>
              </select>
              <input v-else :id="'field-'+f.key" v-model="values[f.key]" :data-field="f.key" class="form-control" :disabled="!writable"
                :type="f.type==='date'?'date':'text'" :inputmode="f.type==='number'?'decimal':'text'" :placeholder="f.type==='number'?'请输入数值':''" maxlength="4000"/>
            </div>
          </div>
          <FormGrid v-for="grid in layout.grids" :key="grid.id" :grid="grid" :values="values" :required-keys="requiredKeys" :filter="filter.trim()" :readonly="!writable" @change="Object.assign(values,$event)" />
          <div v-if="writable" class="d-flex flex-wrap gap-2 align-items-center mt-3">
            <label class="form-check mb-0">
              <input class="form-check-input" type="radio" v-model="compact" :value="false" />
              <span class="form-check-label">原版式</span>
            </label>
            <label class="form-check mb-0" title="仅调整本次下载稿的段间距、行距和表格行高，受控原件保持不变。请核对分页和遮挡。">
              <input class="form-check-input" type="radio" v-model="compact" :value="true" data-test="compact" />
              <span class="form-check-label">紧凑排版</span>
            </label>
            <button type="button" class="btn btn-light" data-test="save-form" @click="run(save)">保存本单字段</button>
            <button type="button" class="btn btn-primary" data-test="generate-form" :disabled="!!missing.length||!!missingStandard.length" @click="generate">保存并下载 DOCX</button>
            <span v-if="dirty" class="text-warning">有未保存的输入</span>
          </div>
          <p v-else class="text-secondary mt-2">本单当前为只读状态。</p>
          <div v-if="form.copyId && !dirty" :key="form.copyId" class="border-top mt-3 pt-3">
            <div v-if="writeAudit" role="status" data-test="write-audit" class="mb-2 p-3 rounded bg-light">
              <strong>已写入 {{ writeAudit.filledPositions }} / {{ writeAudit.checkedPositions }} 处</strong>
              <span v-if="writeAudit.missingStandard.length" class="text-warning ms-2">业务缺值 {{ writeAudit.missingStandard.join('、') }}</span>
              <span v-if="writeAudit.emptyExtra" class="ms-2">补充项留空 {{ writeAudit.emptyExtra }} 项</span>
              <div class="text-secondary small mt-1">已回读配置位置。请核对原件漏项、留空是否适用及实际分页。填写稿仅供复核。</div>
            </div>
            <div class="d-flex gap-2 align-items-center flex-wrap">
              <strong>版式回传 · {{ form.copyId.slice(0,8) }}</strong>
              <button v-if="form.accepted" type="button" data-test="accepted-form" class="btn btn-outline-primary btn-sm" @click="accepted">下载已校核稿</button>
              <button v-if="form.accepted && writable && kind==='report'" type="button" data-test="attach-form" class="btn btn-outline-primary btn-sm" @click="attach">另存到报告其他附件</button>
            </div>
            <div v-if="writable" class="row align-items-center mt-2 g-2">
              <div class="col-lg-6"><input type="file" class="form-control" accept=".docx" aria-label="调整排版后的 DOCX" data-test="check-file" @change="revised=fileFrom($event);verified=undefined"/></div>
              <div class="col-auto"><button type="button" class="btn btn-primary" :disabled="!revised" data-test="check-form" @click="check">核对并保存回传稿</button></div>
            </div>
            <div v-if="verified" class="mt-3" data-test="form-result">
              <div class="alert" :class="verified.same?'alert-success':'alert-warning'" role="status">{{ verified.same?'核对范围内内容一致，已保留回传稿。请另核分页和文字遮挡。':verified.count?'没有保存本次回传。发现 '+verified.count+' 处差异。':'没有保存本次回传。请按提示复核文档并重新上传。' }} {{ verified.flags.join(' · ') }}</div>
              <div v-if="!verified.same && verified.layoutDraft" class="p-3 border rounded mb-2">
                <strong>可用原稿恢复受控对象</strong>
                <p v-if="verified.layoutDraft.paragraphs" class="my-2">
                  已从 {{ verified.layoutDraft.paragraphs }} 个段落迁移可确认的基础排版。文字、图片、页眉页脚和编号沿用下载稿，其他编辑可能丢失。
                </p>
                <p v-else class="my-2">没有找到可迁移的排版设置，可重新取回本次下载稿。</p>
                <button type="button" class="btn btn-outline-primary btn-sm me-2" data-test="layout-draft" @click="retrieveLayout">
                  {{ verified.layoutDraft.paragraphs?'下载待复核稿':'取回本次下载稿' }}
                </button>
                请查看文件，核对排版并重新上传。此稿尚未保存为校核稿。
              </div>
              <div v-for="(diff,i) in verified.diff" :key="i" class="mb-2 text-break">
                <strong>{{ diff.where }} {{ diff.moved?'· 位置发生变化':'' }}</strong>
                <div>下载稿　{{ diff.before||'空' }}</div><div>回传稿　{{ diff.after||'空' }}</div>
              </div>
            </div>
          </div>
        </template>
      </fieldset>
      <div v-if="notice" class="mt-3 text-success" role="status">{{ notice }}</div>
      <div v-if="error" class="alert alert-danger mt-3" role="alert">{{ error }}</div>
    </div>
  </section>
</template>
