import type { Entry } from './api'

export type Field = Entry['fields'][number]
export interface Row { name: string; fields: Field[] }
export interface Grid { id: string; rows: Row[] }
export type Values = Record<string,string>

export function partition(fields:Field[]) {
  const groups:Row[]=[]
  const grids:Grid[]=[]
  const assigned=new Set<string>()
  let previous: Row|undefined
  for(const f of fields) {
    if (!f.group || !['text','number','date'].includes(f.type)) {
      previous=undefined
      continue
    }
    if (!previous || previous.name !== f.group){
      previous={name:f.group,fields:[]}
      groups.push(previous)
    }
    previous.fields.push(f)
  }
  const signature=(row:Row)=>JSON.stringify(row.fields.map(f=>[f.label,f.type]))
  let start=0
  while(start<groups.length){
    let end=start+1
    const schema=signature(groups[start])
    while(end<groups.length&&signature(groups[end])===schema)end++
    if(end-start>=2){
      const rows=groups.slice(start,end)
      grids.push({id:rows[0].fields[0].key,rows})
      for(const row of rows)for(const f of row.fields)assigned.add(f.key)
    }
    start=end
  }
  return {plain:fields.filter(f=>!assigned.has(f.key)),grids}
}

export function planPaste(text:string,rows:Row[],top:number,left:number,values:Values){
  if(text.length>500000)throw Error('粘贴内容过大，请分段录入')
  const lines=text.replace(/\r\n?/g,'\n').replace(/\n$/,'').split('\n').map(line=>line.split('\t'))
  if (top+lines.length>rows.length) throw Error('行数超过当前明细范围')
  const width=lines[0].length
  if (lines.some(cells=>cells.length!==width)||width+left>rows[0].fields.length)throw Error('粘贴列数不一致或超出当前表格')
  const before:Values={},after:Values={}
  let overwrite=0
  lines.forEach((cells,y)=>cells.forEach((v,x)=>{
    const f=rows[y+top].fields[left+x]
    const where=rows[y+top].name+' · '+f.label
    if(v.length>4000||/[\x00-\x08\x0b-\x1f]|{{|{%/.test(v))throw Error(where+' 内容无效')
    if(v&&f.type==='number'&&!/^[+-]?\d+(?:\.\d+)?$/.test(v))throw Error(where+' 需要数值')
    if(v&&f.type==='date'&&(!/^\d{4}-\d\d-\d\d$/.test(v)||isNaN(Date.parse(v))||
       new Date(v).toISOString().slice(0,10)!==v))throw Error(where+' 日期格式应为 YYYY-MM-DD')
    before[f.key]=values[f.key]||''
    if(before[f.key]&&before[f.key]!==v)overwrite++
    after[f.key]=v
  }))
  return {before,after,overwrite,width,height:lines.length,start:rows[top].name,first:lines[0].join(' ｜ ')}
}
