<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { readFile, fileFrom } from './api'
import { layouts, type ProjectInfo, type Version } from './reportLayouts'
type Slot = {id:string;label:string;key:string;tag:string;hint:string;reason:string;area:string;target?:string}
type Residual = {id:string;area:string;label:string;value:string;preview:string;reason:string}
type Draft = {blocks?:Block[];targets?:Target[];warning?:string;blocked?:boolean;needsRevisionAccept?:boolean;revisionCount?:number;revisionsAccepted?:number;residuals?:Residual[];draftId:string;slots:Slot[];catalog:Record<string,string>;roles:string[];regions:Record<string,number[]>}
const project=ref(''), name=ref(''), reportType=ref('产品报告'),language=ref('CN'),variant=ref('Standard')
const projects=ref<ProjectInfo[]>([]),versions=ref<Version[]>([]),draft=ref<Draft>()
const file=ref<File>(),busy=ref(false),error=ref(''),note=ref(''),all=ref(false),clearResiduals=ref(false)
const changes=ref<Record<string,string>>({})
const pending=computed(()=>draft.value?.slots.filter(s=>!changes.value[s.id])||[])
const visible=computed(()=>all.value?draft.value?.slots:pending.value)
const options=computed(()=>Object.entries(draft.value?.catalog||{}).filter(([k])=>!['ReportNo','SampleNo','EntrustNo'].includes(k)))
const fixed=(s:Slot)=>['ReportNo','SampleNo','EntrustNo'].includes(s.key)
type Block={index:number;text:string;roles:string[];table:boolean}
type Target={id:string;preview:string;block:number;area:string}
type Edit={target:string;move?:string;label?:string;key?:string}
const edits=ref<Edit[]>([]), start=ref<Record<string,number>>({}), end=ref<Record<string,number>>({})
const zones={cover:'封面或合并首页',info:'信息首页',sign:'签字区或含签字的表格'}
const areaName=(s:string)=>zones[s as keyof typeof zones]||s
const target=ref(''),label=ref(''),binding=ref(''),move=ref(''),query=ref('')
const targets=computed(()=>draft.value?.targets||[])
const choices=computed(()=>targets.value.filter(p=>!query.value||p.preview.includes(query.value)))
const preview=(id?:string)=>targets.value.find(t=>t.id===id)?.preview||''
function addEdit(){
  if(!target.value || (!move.value && !(label.value.trim() && binding.value)))return
  edits.value.push(move.value?{target:target.value,move:move.value}:{target:target.value,label:label.value.trim(),key:binding.value})
  move.value='';target.value='';label.value='';binding.value=''
}
async function rescope(){
  const scope:Record<string,number[]>={}
  for(const k of Object.keys(zones)){
    const a=start.value[k]||0,b=end.value[k]||0
    if(a||b)scope[k]=[a-1,b-1]
  }
  await inspect(scope)
}
function reset(){draft.value=undefined;edits.value=[];target.value='';query.value='';move.value='';binding.value='';label.value='';error.value='';note.value='';changes.value={};clearResiduals.value=false}
function select(e:Event){reset();file.value=fileFrom(e);name.value=file.value?.name.replace(/\.docx$/i,'').slice(0,80)||''}
function bindPendingExtra(){
  for(const s of pending.value){changes.value[s.id]='extra'}
}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value='';note.value=''
  try{await action()}catch(e){error.value=e instanceof Error?e.message:'处理失败'}finally{busy.value=false}
}
async function load(){
  const r=await layouts<{projects:ProjectInfo[];items:Version[]}>('catalog')
  projects.value=r.projects;versions.value=r.items
  if(!project.value&&projects.value.length===1)project.value=projects.value[0]!.id
}
async function inspect(scope?:Record<string,number[]>,acceptRevisions=false){
  const data=await layouts<Draft>('inspect',{project:project.value,name:name.value.trim(),reportType:reportType.value,
    language:language.value,variant:variant.value,review:true,scope,acceptRevisions,contentBase64:await readFile(file.value)})
  reset()
  for(const k of Object.keys(zones)){
    start.value[k]=(data.regions[k]?.[0]??-1)+1
    end.value[k]=(data.regions[k]?.[1]??-1)+1
  }
  draft.value=data;changes.value=Object.fromEntries(data.slots.map(s=>[s.id,s.key]));all.value=!pending.value.length
}
async function publish(){
  if(!draft.value||pending.value.length||(draft.value.residuals?.length&&!clearResiduals.value))return
  const v=await layouts<Version>('publish',{project:project.value,draftId:draft.value.draftId,confirmed:true,
    edits:edits.value,changes:changes.value,clearResiduals:clearResiduals.value})
  reset();note.value=v.name+' V'+v.version+' 已启用，请在样品登记选择对应的检测方案。'
  await load()
}
onMounted(()=>run(load))
</script>

<template>
  <section data-test="layout-admin" class="card card-body p-4">
    <div class="d-flex align-items-center justify-content-between mb-2"><h4>报告模板处理</h4><span class="badge text-bg-light">按项目管理 · Word</span></div>
    <p class="text-secondary">上传机构受控空表。核对封面、信息首页和签字区，正文与结果明细由 Word 或 WPS 编辑。请先清除旧数据和旧签章。</p>
    <div v-if="error" role="alert" class="alert alert-danger">{{ error }}</div>
    <div v-if="note" role="status" class="alert alert-success" data-test="layout-published">{{ note }}</div>
    <fieldset :disabled="busy" class="row g-3">
      <label class="col-md-5">项目编号 / 检测方案<select v-model="project" class="form-select" data-test="layout-project" @change="reset"><option value="">请选择项目</option><option v-for="p in projects" :key="p.id" :value="p.id">{{ p.code }} · {{ p.name }} · {{ p.department }}</option></select></label>
      <label class="col-md-3">报告类型<select v-model="reportType" class="form-select" data-test="layout-type" @change="reset"><option v-for="t in ['产品报告','抽样报告','工程报告','检验报告','校准证书']" :key="t">{{ t }}</option></select></label>
      <label class="col-md-2">语言<select v-model="language" class="form-select" data-test="layout-lang" @change="reset"><option value="CN">中文</option><option value="EN">英文</option></select></label>
      <label class="col-md-2">版式<select v-model="variant" class="form-select" data-test="layout-variant" @change="reset"><option value="Standard">标准版</option><option value="Extended">扩展版</option></select></label>
      <label class="col-md-5">受控原件<input type="file" accept=".docx" class="form-control" data-test="layout-file" @change="select"></label>
      <label class="col-md-5">模板名称 · 同项目同名生成新版<input v-model="name" maxlength="80" class="form-control" data-test="layout-name" @input="reset"></label>
      <div class="col-md-2 align-self-end"><button class="btn btn-primary w-100" data-test="layout-inspect" :disabled="!file||!project||!name.trim()" @click="run(inspect)">识别与配表</button></div>
    </fieldset>
    <div v-if="draft" class="mt-4" data-test="layout-draft">
      <div v-if="draft.warning" class="alert alert-warning">{{ draft.warning }}</div>
      <div v-if="draft.needsRevisionAccept" class="alert alert-danger d-flex align-items-center justify-content-between gap-3" data-test="layout-revision-box">
        <span>检测到 {{ draft.revisionCount }} 处 Word 修订记录。建议先在 Word/WPS 中审阅修订，或确认接受当前全部修订生成干净母版后继续识别。</span>
        <button class="btn btn-sm btn-warning flex-shrink-0" :disabled="busy" data-test="layout-accept-revisions" @click="run(()=>inspect(undefined,true))">接受全部修订并继续识别</button>
      </div>
      <div v-if="draft.residuals?.length" class="alert alert-danger" data-test="layout-residuals-box">
        <div class="fw-semibold mb-1">检测到 {{ draft.residuals.length }} 处历史残留内容（禁止带入新报告）：</div>
        <ul class="mb-2 ps-3"><li v-for="r in draft.residuals" :key="r.id">{{ areaName(r.area) }} · {{ r.preview }}（{{ r.reason }}）</li></ul>
        <label class="form-check-label d-flex align-items-center gap-2">
          <input v-model="clearResiduals" type="checkbox" class="form-check-input mt-0" data-test="layout-clear-residuals">
          <span>确认以上为制作母版时遗留的历史内容，并在启用模板前自动清空</span>
        </label>
      </div>
      <details v-if="draft.blocks?.length" :open="draft.blocked" class="border rounded p-3 mb-3">
        <summary>核对或调整范围 · 按 Word 原文顺序</summary>
        <p class="text-secondary mt-2">每个段落或整张表占一块。起止都填 0 表示不单列，合并首页可只选封面。请覆盖所有签字及签发日期。</p>
        <div class="row g-3">
          <div class="col-md-7 overflow-auto" style="max-height:260px"><div v-for="block in draft.blocks" :key="block.index" class="border-bottom py-1">
            <b>{{ block.index+1 }} {{ block.table?'表格':'段落' }}</b>　{{ block.text }}
            <strong class="text-primary">{{ block.roles.join(' / ') }}</strong>
          </div></div>
          <div class="col-md-5">
            <label v-for="(title,k) in zones" :key="k" class="mb-2 d-flex align-items-center gap-2">
              <span class="flex-fill">{{ title }}</span><input type="number" min="0" :max="draft.blocks.length" class="form-control w-25" :aria-label="title+'起始块'" v-model.number="start[k]"> 至
              <input type="number" min="0" :max="draft.blocks.length" class="form-control w-25" :aria-label="title+'结束块'" v-model.number="end[k]">
            </label>
            <button class="btn btn-outline-primary" :disabled="busy" data-test="layout-rescope" @click="run(rescope)">按范围重新识别并重置配表</button>
          </div>
        </div>
      </details>
      <details v-if="!draft.blocked && targets.length" class="border rounded p-3 mb-3">
        <summary>补录漏项或移动填写位置 · {{ edits.length }} 项修正</summary>
        <p class="text-secondary mt-2">▏表示写入点。移动编号保留系统赋号。签名和章位不可补填。</p>
        <fieldset :disabled="busy" class="row g-2">
          <div class="col-md-4"><select v-model="move" aria-label="选择移动字段" class="form-select"><option value="">补录一个新位置</option><option v-for="s in draft.slots" :key="s.id" :value="s.id">{{ areaName(s.area) }} · {{ s.label }} · {{ s.id }}</option></select></div>
          <template v-if="!move"><div class="col-md-4"><input class="form-control" placeholder="原件字段名称" v-model="label" maxlength="40"></div>
          <div class="col-md-4"><select class="form-select" aria-label="补录字段来源" v-model="binding"><option value="">选择对应字段</option><option v-for="(title,k) in draft.catalog" :key="k" :value="k">{{ title }}</option><option value="extra">新增样品录入项</option></select></div></template>
          <div class="col-md-4"><input class="form-control" v-model="query" @input="target=''" placeholder="查找块号或原文"></div>
          <div class="col-md-6"><select class="form-select" aria-label="选择原文落点" v-model="target"><option value="">选择原文落点</option><option v-for="p in choices" :key="p.id" :value="p.id">{{ p.id }} · {{ p.preview }}</option></select></div>
          <div class="col-md-2"><button class="btn btn-outline-primary" :disabled="!target||(!move&&(!binding||!label.trim()))" @click="addEdit">加入修正</button></div>
        </fieldset>
        <div v-for="(e,i) in edits" :key="i" class="mt-2">{{ e.move?'移动 '+e.move:e.label+' · '+(draft.catalog[e.key||'']||'新增样品项') }} → {{ preview(e.target) }} <button class="btn btn-sm" @click="edits.splice(i,1)">撤销</button></div>
      </details>
      <div v-if="!draft.blocked" class="alert alert-info">
        {{ Object.keys(draft.regions).map(areaName).join('、') }}　·　签字区锁定　{{ draft.roles.join(' / ') }}　·　共 {{ draft.slots.length }} 个填写位置
      </div>
      <div class="d-flex gap-2 mb-2"><button class="btn btn-sm" :class="all?'btn-light':'btn-primary'" @click="all=false">待确认 {{ pending.length }}</button><button class="btn btn-sm" :class="all?'btn-primary':'btn-light'" @click="all=true">全部位置</button><button v-if="pending.length" class="btn btn-sm btn-outline-secondary ms-auto" data-test="layout-pending-extra" @click="bindPendingExtra">待确认项全部设为新增样品录入项</button></div>
      <div class="table-responsive" style="max-height:410px"><table class="table align-middle"><thead><tr><th>区域</th><th>模板字段</th><th>原标记 / 核对事项</th><th>对应位置</th></tr></thead><tbody>
        <tr v-for="s in visible" :key="s.id"><td>{{ areaName(s.area) }} · {{ s.id }}</td><td>{{ s.label }}</td><td>{{ s.tag }} {{ s.reason }} <small class="d-block text-secondary">{{ preview(s.target) }}</small></td>
          <td><span v-if="fixed(s)">{{ draft.catalog[s.key] }} · 系统编号</span><select v-else v-model="changes[s.id]" class="form-select" :aria-label="s.label" :data-slot="s.id">
            <option value="">请选择</option><option v-for="[key,label] in options" :key="key" :value="key">{{ label }}{{ key===s.hint?'（建议）':'' }}</option>
            <option value="extra">新增样品录入项</option><option value="hold">保留位置，不自动填写</option>
          </select></td></tr>
      </tbody></table></div>
      <button class="btn btn-success my-2" data-test="layout-publish" :disabled="busy||draft.blocked||pending.length>0||(!!draft.residuals?.length&&!clearResiduals)||(!draft.slots.length&&!edits.length)" @click="run(publish)">确认对应并启用模板</button>
    </div>
    <h5 class="mt-4">已启用模板</h5><table class="table"><thead><tr><th>项目编号</th><th>名称</th><th>类型</th><th>版本</th><th>去重字段</th></tr></thead>
      <tbody><tr v-for="v in versions" :key="v.id"><td>{{ projects.find(p=>p.id===v.project)?.code }}</td><td>{{ v.name }}</td><td>{{ v.reportType }} / {{ v.language }}</td><td>V{{ v.version }}</td><td>{{ v.fields.length }}</td></tr></tbody></table>
  </section>
</template>
