<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {planPaste,type Grid,type Values} from './grid'

const props=defineProps<{grid:Grid;values:Values;readonly:boolean;filter:string;requiredKeys:Set<string>}>()
const emit=defineEmits<{change:[Values]}>()
const note=ref('')
const pending=ref<ReturnType<typeof planPaste>>()
const undo=ref<ReturnType<typeof planPaste>>()
const visible=computed(()=>props.grid.rows.filter(row=>row.name.includes(props.filter)||row.fields.some(f=>f.label.includes(props.filter))))
watch(()=>[props.grid.id,props.readonly,props.filter,props.values],()=>{
  pending.value=undefined
  undo.value=undefined
  note.value=''
})

function edit(key:string,event:Event){
  undo.value=pending.value=undefined
  if (!props.readonly)emit('change',{[key]:(event.target as HTMLInputElement).value})
}
function paste(event:ClipboardEvent,row:number,col:number) {
  const text=event.clipboardData?.getData('text/plain')
  if(!text||!/\t|\r|\n/.test(text))return
  event.preventDefault()
  if(props.readonly)return
  pending.value=undefined
  note.value=''
  if(props.filter){
    note.value='批量粘贴前请清空筛选，以免覆盖隐藏的行'
    return
  }
  try {
    pending.value=planPaste(text,props.grid.rows,row,col,props.values)
  } catch(error) {
    note.value=error instanceof Error?error.message:'请检查粘贴内容'
  }
}

function apply(){
  if(!pending.value||props.readonly)return
  undo.value=pending.value
  emit('change',pending.value.after)
  pending.value=undefined
}
function restore(){
  if(!undo.value||props.readonly)return
  emit('change',undo.value.before)
  undo.value=undefined
}
</script>

<template>
  <section v-if="visible.length" class="my-3 border rounded">
    <div class="px-3 py-2 d-flex align-items-center flex-wrap gap-2 bg-light">
      <strong>填写明细 · {{ visible.length }} 行</strong>
      <span v-if="!readonly" class="small text-secondary">可从电子表格复制数据，选中起始格后粘贴。请跳过表头和行名。</span>
      <button v-if="undo" type="button" class="btn btn-sm btn-light ms-auto" data-test="undo-paste" @click="restore">撤销上次粘贴</button>
    </div>
    <div class="table-responsive grid-scroll">
      <table class="table table-vcenter table-sm mb-0" data-test="field-grid">
        <thead class="sticky-top bg-body"><tr><th>原表行名或位置</th>
          <th v-for="f in grid.rows[0].fields" :key="f.key">{{ f.label }}</th></tr></thead>
        <tbody>
          <tr v-for="(row,i) in visible" :key="row.fields[0].key">
            <td class="text-wrap ps-3">{{ row.name }}</td>
            <td v-for="(f,j) in row.fields" :key="f.key" class="grid-cell">
              <input :value="values[f.key]" :data-field="f.key" class="form-control form-control-sm"
                :type="f.type==='date'?'date':'text'" :inputmode="f.type==='number'?'decimal':'text'" maxlength="4000"
                :disabled="readonly" :aria-label="row.name+' '+f.label" :aria-required="requiredKeys.has(f.key)"
                :placeholder="requiredKeys.has(f.key)?'必填':''" @input="edit(f.key,$event)" @paste="paste($event,i,j)"/>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-if="note" class="alert alert-warning mb-0" role="alert">{{ note }}</div>
    <div v-if="pending" class="p-3 bg-blue-lt d-flex flex-wrap gap-2 align-items-center">
      <div><strong>从 {{ pending.start }} 开始粘贴 {{ pending.height }} 行 × {{ pending.width }} 列</strong>
        <span v-if="pending.overwrite" class="ms-2 text-danger">将覆盖 {{ pending.overwrite }} 个已有值</span>
        <div class="small text-break">首行　{{ pending.first.slice(0,120) }}</div>
      </div>
      <button type="button" data-test="apply-paste" class="btn btn-sm btn-primary ms-auto" @click="apply">确认填入</button>
      <button type="button" class="btn btn-sm btn-light" @click="pending=undefined">取消</button>
    </div>
  </section>
</template>

<style scoped>
.grid-scroll{max-height:24rem}
.grid-cell{min-width:10rem}
.grid-scroll td:first-child{min-width:13rem;max-width:25rem}
</style>
