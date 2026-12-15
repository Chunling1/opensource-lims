<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { download, fileFrom, formStatus, readFile, type FileResult } from './api'
import { layouts } from './reportLayouts'
const props=defineProps<{number:string;readonly:boolean}>()
type Status={bound:boolean; name:string; reportType:string; version:number; missing:string[]; writable:boolean; copyId:string; accepted:boolean}
type Verdict={accepted:boolean; flags:string[]}
const archived=ref(false)
const info=ref<Status>(),busy=ref(false),error=ref(''),verdict=ref<Verdict>(),legacy=ref(false)
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await action()}catch(e){error.value=e instanceof Error?e.message:'处理失败'}finally{busy.value=false}
}
async function load(){
  if(!(await formStatus())?.enabled){legacy.value=true;return}
  info.value=await layouts<Status>('status',{number:props.number})
  legacy.value=!info.value.bound
}
async function getFile(accepted:boolean){
  if(!info.value)return
  const r=await layouts<FileResult>(accepted?'accepted':'generate',{number:props.number,...(accepted?{copyId:info.value.copyId}:{})})
  if(!accepted){archived.value=false;verdict.value=undefined;info.value.copyId=r.copyId;info.value.accepted=false}
  download(r,props.number+(accepted?'-已核对稿':'-校对稿'))
}
async function archive(){
  if(!info.value?.accepted)return
  await layouts('attach',{number:props.number,copyId:info.value.copyId})
  archived.value=true
}
async function check(e:Event){
  const file=fileFrom(e)
  ;(e.target as HTMLInputElement).value=''
  if(!file||!info.value)return
  archived.value=false
  verdict.value=undefined
  verdict.value=await layouts<Verdict>('check',{number:props.number,copyId:info.value.copyId,contentBase64:await readFile(file)})
  info.value.accepted=verdict.value.accepted
}
onMounted(()=>run(load))
</script>
<template>
  <slot v-if="legacy"/>
  <section v-else-if="info?.bound || error" class="card card-body my-2" data-test="layout-entry">
    <div v-if="error" role="alert" class="alert alert-danger">{{ error }} <button class="btn btn-sm btn-light" @click="run(load)">刷新</button></div>
    <template v-if="info?.bound">
      <div class="d-flex align-items-center gap-2"><strong>{{ number }} · {{ info.reportType }}</strong><span>{{ info.name }} V{{ info.version }}</span></div>
      <div class="text-secondary mt-1">仅核对封面、信息首页和签字区。可用 Word 或 WPS 编辑正文，保留受控区域及书签。重新生成会替换当前批次。校对稿不用于签发。</div>
      <div v-if="info.missing.length" class="text-warning mt-2">尚未填写，生成时留空　{{ info.missing.join('、') }}</div>
      <fieldset v-if="info.writable && !readonly" :disabled="busy" class="d-flex flex-wrap align-items-center gap-2 mt-2">
        <button class="btn btn-sm btn-primary" data-test="layout-generate" @click="run(()=>getFile(false))">{{ info.copyId?'重新生成':'下载校对稿' }}</button>
        <label v-if="info.copyId" class="btn btn-sm btn-outline-primary mb-0">回传并核查<input hidden type="file" accept=".docx" data-test="layout-check" @change="run(()=>check($event))"></label>
        <button v-if="info.accepted" class="btn btn-sm btn-outline-success" data-test="layout-accepted" @click="run(()=>getFile(true))">下载已核对稿</button>
        <button v-if="info.accepted" class="btn btn-sm btn-outline-primary" :disabled="archived" data-test="layout-attach" @click="run(archive)">{{ archived?'已保存到报告附件':'保存为报告附件' }}</button>
      </fieldset>
      <div v-else class="text-secondary mt-2">当前阶段只读</div>
      <div v-if="verdict || info.accepted" data-test="layout-verdict" role="status" class="mt-2" :class="info.accepted?'text-success':'text-danger'">{{ info.accepted?'受控区域核查通过，已保存本次回传文件。':verdict?.flags.join('；') }}</div>
    </template>
  </section>
</template>
