<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { download, fileFrom, formStatus, readFile, submit, type Binding, type Draft, type FileResult,
  type Kind, type Position, type Version } from './api'

const enabled = ref(false), loading = ref(false), confirmed = ref(false)
const emit=defineEmits<{ available: [] }>()
const released=ref<Version>()
const destination=computed(()=>released.value?
  '#/inspection/'+(released.value.kind==='entrust'?'entrust/registration':'testing/data_entry')+
  '?documentForm='+encodeURIComponent(released.value.id):'')
const kind = ref<Kind>('report'), name = ref(''), error = ref(''), notice = ref('')
const file = ref<File>(), sample = ref<File>(), draft = ref<Draft>()
const replacing = ref(''), sampleInput=ref<HTMLInputElement>()
const versions = ref<Version[]>([]), filter = ref('all'), search = ref('')
const changes = ref<Record<string, Partial<Binding>>>({})
const undoColumn=ref<Record<string,Partial<Binding>>>()
const columnSource=ref('')
const markedTypes = { choice: '单选', multi: '多选' }
const types = { text: '文本', date: '日期', number: '数值', ...markedTypes }
const lastEdit = ref('')
const sources = { review: '待确认', extra: '新增字段', standard: '已有字段', ignore: '保留原样', locked: '审批专用' }
const all = computed(() => draft.value?.slots.map(s => ({ ...s, ...changes.value[s.id] })) || [])
const columnNames = ref<Record<string,string>>({})
const blankColumns = computed(() => {
  const list = new Map<string, NonNullable<Position['series']>>()
  for(const s of all.value) if(s.series && s.source==='ignore') list.set(s.series.id,s.series)
  return Array.from(list.values())
})
const sampleTables = computed(() => {
  const items = new Map<string,NonNullable<Position['sampleTable']>>()
  for(const s of all.value) if(s.sampleTable && s.source==='review')items.set(s.sampleTable.id,s.sampleTable)
  return Array.from(items.values())
})
function decideTable(id:string, source:'extra'|'ignore'){
  for(const pos of all.value) {
    if(pos.sampleTable?.id===id && pos.source==='review')update(pos,{source,key:''})
  }
  lastEdit.value=''
  filter.value=count('review')?'review':'all'
}
function addColumn(id:string) {
  const label=columnNames.value[id]?.trim()
  if (!label) return
  for (const pos of all.value) {
    if(pos.series?.id===id && pos.source==='ignore')update(pos,{source:'extra',label,key:''})
  }
  filter.value='extra'
  search.value=''
}
const shown = computed(() => all.value.filter(s =>
  (s.id===lastEdit.value || (filter.value === 'all' ? !['ignore','locked'].includes(s.source) : s.source === filter.value)) &&
  ('#'+(Number(s.id.slice(1))+1)+s.label+s.where+(s.group||'')+(s.hint||'')+(draft.value?.catalog[s.key] || '')).toLowerCase().includes(search.value.trim().toLowerCase())))
function count(src: string) { return all.value.filter(s => s.source === src).length }
const decisions = computed(() => new Set(all.value.filter(s => s.source==='review')
  .map(s => s.sampleTable?.id || s.id)).size)
const retained = computed(() => all.value.filter(s => s.source==='ignore' && s.hint).length)
function suggestions(row: Position) {
  if (row.typedList || row.marks || row.source === 'locked' || row.source === 'standard') return []
  return (row.evidence?.candidates || []).filter(k =>
    Object.hasOwn(draft.value?.catalog || {}, k) && options(row).includes(k))
}
function resetBinding(row: Position) {
  const next = {...changes.value}
  delete next[row.id]
  changes.value = next
  lastEdit.value = row.id
  undoColumn.value = undefined
  columnSource.value = ''
  confirmed.value = false
}
const incomplete = computed(() => all.value.some(s => s.source === 'review' || (s.source === 'standard' && !s.key)
  || (s.source === 'extra' && (!s.label.trim() || (s.manual && s.label === '未命名位置')
  || (['choice','multi'].includes(s.type) && s.choices.length < (s.marks?.length===1 && s.type==='multi'?1:2))))))
function reset() {
  undoColumn.value=undefined
  columnSource.value=''
  released.value=undefined
  lastEdit.value = ''
  draft.value = undefined
  changes.value = {}
  columnNames.value = {}
  filter.value = 'all'
  confirmed.value = false
  search.value = ''
  notice.value = ''
  error.value = ''
}
function forgetSample() {
  sample.value=undefined
  if(sampleInput.value)sampleInput.value.value=''
}
function replaceVersion(version:Version) {
  reset()
  forgetSample()
  replacing.value=version.name
  name.value=version.name
}
function selectFile(event: Event) {
  reset()
  if (file.value)forgetSample()
  file.value = fileFrom(event)
  name.value = replacing.value || file.value?.name.replace(/\.docx$/i,'') || ''
}
function update(row: Position, patch: Partial<Binding>) {
  undoColumn.value=undefined
  columnSource.value=row.id
  changes.value[row.id] = { ...changes.value[row.id], ...patch }
  confirmed.value = false
}
const peers = computed(() => {
  const cell=all.value.find(s=>s.id===columnSource.value)
  if(!cell?.columnGroup || cell.source!=='extra' || cell.marks || !cell.label.trim())return []
  if(['choice','multi'].includes(cell.type) && cell.choices.length<2)return []
  return all.value.filter(s=>s.columnGroup===cell.columnGroup && s.source==='extra' && !s.marks && !s.options)
})
function applyColumn(row:Position) {
  if(row.id!==columnSource.value || peers.value.length<2)return
  const before=changes.value
  const next={...before}
  for(const pos of peers.value) {
    next[pos.id]={...before[pos.id],label:row.label,type:row.type,required:row.required,choices:[...row.choices]}
  }
  undoColumn.value=before
  changes.value=next
  confirmed.value=false
}
function restoreColumn(){
  if(!undoColumn.value)return
  changes.value=undoColumn.value
  confirmed.value=false
  undoColumn.value=undefined
}
function setSource(row: Position, value: string) {
  lastEdit.value = row.id
  if (value === 'ignore' || value === 'extra') update(row, { source: value, key: '' })
  else update(row, { source: 'standard', key: value })
}
function options(row: Position) {
  return row.options || Object.keys(draft.value?.catalog || {})
}
const valueOf = (e: Event) => (e.target as HTMLInputElement).value
async function run(fn: () => Promise<void>) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  notice.value = ''
  try { await fn() }
  catch (e) { error.value = e instanceof Error ? e.message : '操作失败，请重试' }
  finally { loading.value = false }
}
async function refresh() {
  versions.value = (await submit<{items:Version[]}>('admin/list', {kind:kind.value})).items
}
async function inspect() {
  reset()
  await run(async () => {
    const contentBase64 = await readFile(file.value)
    const sampleBase64 = sample.value ? await readFile(sample.value) : undefined
    draft.value = await submit<Draft>('admin/inspect', { name:name.value.trim(),kind:kind.value,contentBase64,sampleBase64 })
    if (count('review')) filter.value = 'review'
    else if (count('extra')) filter.value = 'extra'
  })
}
function payload() { return {draftId:draft.value?.draftId,changes:changes.value} }
function locate() {
  return run(async () => {
    const out=await submit<FileResult>('admin/preview',{draftId:draft.value?.draftId,positions:true})
    download(out,'位置校样_禁止签发_'+name.value)
  })
}
function preview() {
  return run(async () => {
    const out = await submit<FileResult>('admin/preview',payload())
    download(out,'字段校样_禁止签发_'+name.value)
  })
}
function partialProof() {
  return run(async () => {
    const out = await submit<FileResult>('admin/preview', { ...payload(), partial: true })
    download(out, '已识别项校样_禁止签发_'+name.value)
    notice.value = '校样保留了 '+(out.pending ?? count('review'))+' 处待确认内容，未启用本版。'
  })
}
function publish() {
  return run(async () => {
    if (!confirmed.value || incomplete.value) throw Error('请先确认映射')
    const result = await submit<Version>('admin/publish',{...payload(),confirmed:true})
    reset()
    replacing.value=''
    forgetSample()
    released.value=result
    notice.value = result.name+' · 第 '+result.version+' 版已启用。可在'+(kind.value==='report'?'检测数据录入':'委托登记')+'选用。'
    await refresh()
  })
}
onMounted(async () => {
  const flags = await formStatus().catch(() => undefined)
  enabled.value = Boolean(flags?.enabled && flags.canManage)
  if (enabled.value) {
    emit('available')
    await run(refresh)
  }
})
</script>

<template>
  <section v-if="enabled" class="card mb-4" aria-label="受控模板" data-test="form-admin">
    <header class="card-header">
      <div>
        <h3 class="card-title">受控模板接入</h3>
        <div class="text-secondary mt-1">直接上传机构现用的 Word 空表。系统关联已有数据，为陌生字段生成录入项。</div>
      </div>
      <span class="badge bg-blue-lt ms-auto" v-if="!draft&&!released">1 / 3　上传空表</span>
      <span class="badge bg-orange-lt ms-auto" v-else-if="draft">2 / 3　核对字段</span>
      <span class="badge bg-teal-lt ms-auto" v-else>3 / 3　录入与下载</span>
    </header>
    <div class="card-body">
      <fieldset class="border-0 p-0 m-0" :disabled="loading">
        <div class="row g-3 align-items-end">
          <label class="col-lg-2 col-sm-4"><span class="form-label">单据类型</span>
            <select v-model="kind" class="form-select" data-test="form-kind" @change="reset(); replacing=''; forgetSample(); run(refresh)">
              <option value="report">检测报告</option><option value="entrust">委托单</option>
            </select>
          </label>
          <label class="col-lg-3 col-sm-8"><span class="form-label">受控原件 · DOCX</span>
            <input type="file" accept=".docx" class="form-control" data-test="form-file" @change="selectFile"/>
          </label>
          <label class="col-lg-3 col-sm-6"><span class="form-label">同版脱敏成稿（可选）</span>
            <input ref="sampleInput" type="file" accept=".docx" class="form-control" @change="reset(); sample=fileFrom($event)" />
          </label>
          <label class="col-lg-2 col-sm-6"><span class="form-label">模板名称</span>
            <input v-model="name" class="form-control" maxlength="100" placeholder="同名用于换版" data-test="form-name" @input="reset();replacing=''" />
          </label>
          <div class="col-lg-2"><button type="button" class="btn btn-primary w-100" :disabled="!file || !name.trim()" data-test="inspect" @click="inspect">识别并配表</button></div>
        </div>
        <div v-if="!draft&&!released" class="text-secondary small mt-3">
          每份 DOCX 最大 7 MiB，无需预设占位符。留白不明显时可附同版脱敏成稿。启用前请下载校样检查位置。
        </div>
        <div v-if="draft" class="mt-4">
          <div class="d-flex flex-wrap gap-2 align-items-center mb-3">
            <strong>{{ draft.name }}</strong><span class="text-secondary small">原件 {{ draft.sha.slice(0,12) }}</span>
            <span v-if="draft.previous" class="badge bg-blue-lt">沿用第 {{ draft.previous }} 版配置 {{ all.filter(s=>s.inherited).length }} 处</span>
          </div>
          <div v-for="w in draft.blocked" :key="w" class="alert alert-danger py-2">{{ w }}</div>
          <div v-if="draft.coverage" class="p-3 mb-3 rounded border" data-test="decisions">
            <div class="d-flex flex-wrap align-items-center gap-3">
              <strong :class="decisions?'text-warning':'text-primary'">{{ decisions }} 项待决定</strong>
              <span>关联业务 {{ count('standard') }} 处</span>
              <span>补充录入 {{ count('extra') }} 处</span>
              <span>手动调整 {{ Object.keys(changes).length }} 处</span>
              <span v-if="retained" class="text-warning">另有 {{ retained }} 处原始占位待核对</span>
            </div>
            <div class="text-secondary small mt-1">按已定位的位置统计。请对照校样检查漏项、签批区和原有示例，明细可按列设置。</div>
          </div>
          <div v-if="draft.warnings.length" class="alert alert-warning py-2">
            <ul class="mb-0 ps-3"><li v-for="w in draft.warnings" :key="w">{{ w }}</li></ul>
          </div>
          <div v-for="batch in sampleTables" :key="batch.id" class="d-flex flex-wrap gap-2 align-items-center mb-2 bg-light p-3 rounded">
            <strong>{{ batch.label }} · {{ batch.count }} 处</strong>
            <span class="text-secondary">{{ batch.results?'已有实测结果':batch.total?'已有金额':batch.answers?'已有回答':'已有样品内容' }}</span>
            <button type="button" class="btn btn-sm btn-primary ms-auto" data-test="clear-examples" @click="decideTable(batch.id,'extra')">{{ batch.results?'清除预填结果，逐单录入':batch.total?'清空金额，逐单填写':batch.answers?'清空回答，改为录入项':'清除示例，按行建表' }}</button>
            <button type="button" class="btn btn-sm btn-outline-secondary" @click="decideTable(batch.id,'ignore')">确认为固定内容</button>
          </div>
          <div v-if="blankColumns.length" class="bg-light rounded p-3 mb-3">
            <strong>还有 {{ blankColumns.length }} 组可选位置</strong>
            <span class="ms-2 text-secondary small">按列命名可逐行填写。同一占位符可设置为多处共用。</span>
            <div v-for="col in blankColumns" :key="col.id" class="d-flex gap-2 mt-2 flex-wrap align-items-center">
              <span class="text-break">{{ col.label }}{{ col.shared?' · 重复占位':'' }}</span>
              <input v-model="columnNames[col.id]" maxlength="72" :aria-label="col.label+'字段名'" class="form-control form-control-sm w-auto" data-test="series-title" placeholder="输入字段名称" />
              <button type="button" class="btn btn-sm btn-outline-primary" data-test="series-add" :disabled="!columnNames[col.id]?.trim()" @click="addColumn(col.id)">{{ col.shared?'共用一个值 · '+col.count+' 处':'为整列添加 '+col.count+' 项' }}</button>
            </div>
          </div>
          <div class="d-flex flex-wrap gap-2 mb-2">
            <button type="button" class="btn btn-sm" :class="filter==='all'?'btn-primary':'btn-light'" @click="lastEdit='';filter='all'">填写位置 {{ all.length-count('ignore')-count('locked') }}</button>
            <button v-for="(caption,k) in sources" :key="k" type="button" class="btn btn-sm"
              :class="filter===k?'btn-primary':'btn-light'" @click="lastEdit='';filter=k">{{ caption }} {{ count(k) }}</button>
            <label class="ms-auto"><input v-model="search" class="form-control form-control-sm" placeholder="筛选字段或位置" aria-label="筛选字段或位置" /></label>
          </div>
          <p class="text-secondary small">新增项已按类型选好。可从“保留原样”补选留白。带分组的同名字段独立录入，请核对其余同名项是否共用。</p>
          <div v-if="undoColumn" class="d-flex align-items-center gap-2 mb-2" role="status">
            已统一本列的名称、类型、选项和必填设置，仍按行录入。
            <button type="button" data-test="undo-column" class="btn btn-sm btn-light" @click="restoreColumn">撤销整列设置</button>
          </div>
          <div class="table-responsive form-positions border rounded">
            <table class="table table-vcenter mb-0">
              <thead class="sticky-top bg-body"><tr><th>模板位置</th><th>取值来源</th><th>录入名称与类型</th><th>设置</th></tr></thead>
              <tbody>
                <tr v-for="s in shown" :key="s.id" :data-position="s.id">
                  <td><div class="text-break">{{ s.label }}</div><small class="text-secondary">#{{ Number(s.id.slice(1))+1 }} · {{ s.where }} {{ s.paired?'· 样本定位':'' }} {{ s.hint }}</small>
                    <div v-if="s.evidence" class="small text-secondary text-wrap">
                      {{ [s.evidence.locator,s.evidence.scope,s.evidence.basis].filter(Boolean).join(' · ') }}
                    </div>
                  </td>
                  <td>
                    <span v-if="s.source==='locked'" class="text-secondary">审批专用，保持原样</span>
                    <select v-else class="form-select form-select-sm" :aria-label="s.where+'取值来源'" :value="s.source==='standard'?s.key:s.source" @change="setSource(s,valueOf($event))">
                      <option value="review" disabled>请选择来源</option>
                      <option v-if="!s.options" value="extra">新增录入字段</option>
                      <option v-if="!s.token" value="ignore">保留原样</option>
                      <optgroup v-if="!s.marks && !s.typedList" label="关联现有字段"><option v-for="key in options(s)" :key="key" :value="key">{{ draft.catalog[key] }}</option></optgroup>
                    </select>
                    <div v-if="suggestions(s).length" class="small d-flex gap-1 flex-wrap mt-1 align-items-center">
                      <span class="text-secondary">可选来源</span>
                      <button v-for="key in suggestions(s)" :key="key" type="button" class="btn btn-sm btn-ghost-primary"
                        data-test="pick-key" @click="setSource(s,key)">{{ draft.catalog[key] }}</button>
                    </div>
                    <button v-if="changes[s.id]" class="btn btn-link btn-sm px-0" data-test="reset-binding"
                      type="button" @click="resetBinding(s)">恢复识别结果</button>
                  </td>
                  <td>
                    <div v-if="s.source==='extra'" class="d-flex gap-1">
                      <input :value="s.label" class="form-control form-control-sm" maxlength="72" :aria-label="s.where+'字段名'" @change="update(s,{label:valueOf($event).trim()})" />
                      <select :value="s.type" :disabled="s.typedList" :aria-label="s.where+'字段类型'" class="form-select form-select-sm w-auto" @change="update(s,{type:valueOf($event) as Position['type']})">
                        <option v-for="(label,t) in (s.marks?.length===1?{multi:'勾选'}:s.marks?markedTypes:types)" :key="t" :value="t">{{ label }}</option>
                      </select>
                    </div>
                    <div v-if="s.marks || s.typedList" class="small text-secondary mt-1 text-wrap">{{ s.choices.join('、') }}</div>
                    <input v-else-if="s.source==='extra' && ['choice','multi'].includes(s.type)" class="form-control form-control-sm mt-1" placeholder="选项以逗号分隔" :aria-label="s.where+'选项'" :value="s.choices.join('，')" @change="update(s,{choices:valueOf($event).split(/[,，]/).map(v=>v.trim()).filter(Boolean)})"/>
                    <span v-if="s.source==='standard'" class="text-secondary">来自已保存的业务数据</span>
                  </td>
                  <td>
                    <div v-if="s.source==='extra'" class="d-flex flex-wrap gap-2">
                      <label><input type="checkbox" :checked="s.required" @change="update(s,{required:!s.required})"/> 必填</label>
                      <label v-if="!s.group"><input type="checkbox" :checked="s.separate" @change="update(s,{separate:!s.separate})"/> 分开录入</label>
                      <small v-else>{{ s.group }}</small>
                      <button v-if="s.id===columnSource && peers.length>1 && !undoColumn" type="button" class="btn btn-sm btn-outline-primary"
                        data-test="apply-column" title="将本行的名称、类型、选项和必填设置应用到同一明细表本列的所有新增项" @click="applyColumn(s)">
                        应用到整列 {{ peers.length }} 项
                      </button>
                    </div>
                  </td>
                </tr>
                <tr v-if="!shown.length"><td colspan="4" class="text-secondary text-center">没有符合筛选条件的位置</td></tr>
              </tbody>
            </table>
          </div>
          <div class="d-flex flex-wrap align-items-center gap-3 mt-3">
            <button v-if="count('ignore')||count('review')" class="btn btn-light" type="button" :disabled="!!draft.blocked.length" @click="locate">下载留白位置图</button>
            <button class="btn btn-outline-primary" type="button" :disabled="!!draft.blocked.length||incomplete" @click="preview">下载字段校样</button>
            <button v-if="draft.coverage && decisions && count('standard')+count('extra')" type="button"
              class="btn btn-outline-primary" data-test="partial-proof" :disabled="!!draft.blocked.length"
              @click="partialProof">先看已识别项校样</button>
            <label><input v-model="confirmed" data-test="confirm" type="checkbox"/> 已核对字段、版式和受控区域</label>
            <span v-if="incomplete" class="text-warning">还有位置或选项需要确认</span>
            <button class="btn btn-primary ms-auto" type="button" data-test="publish" :disabled="!confirmed||!!draft.blocked.length||incomplete" @click="publish">启用本版</button>
          </div>
        </div>
      </fieldset>
      <div v-if="loading" role="status" class="text-secondary mt-3">正在处理…</div>
      <div v-if="error" role="alert" class="alert alert-danger mt-3">{{ error }}</div>
      <div v-if="notice" role="status" class="alert alert-success mt-3 d-flex flex-wrap gap-3 align-items-center">
        <span>{{ notice }}</span>
        <a v-if="released" data-test="enter-business" :href="destination" class="btn btn-primary btn-sm ms-auto">
          {{ released.kind==='entrust'?'进入委托登记':'进入检测数据录入' }}
        </a>
      </div>
      <div v-if="versions.length" class="d-flex align-items-center flex-wrap gap-2 border-top pt-3 mt-3">
        <span class="text-secondary">当前启用</span>
        <button v-for="v in versions" :key="v.id" type="button" class="btn btn-light btn-sm" :disabled="loading"
          title="使用此名称发布新版本" @click="replaceVersion(v)">{{ v.name }} · 第 {{ v.version }} 版</button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.form-positions { max-height: 26rem }
.form-positions td:nth-child(1) { min-width: 10rem; max-width: 18rem; white-space: normal }
.form-positions td:nth-child(2) { min-width: 10rem }
.form-positions td:nth-child(3) { min-width: 16rem }
.form-positions td:nth-child(4) { min-width: 10rem }
</style>
