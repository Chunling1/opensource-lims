import { platformRequest } from '../../services/platform/http'

export type Kind = 'report' | 'entrust'
export type Source = 'standard' | 'extra' | 'locked' | 'review' | 'ignore'
export type Input = 'text' | 'number' | 'date' | 'choice' | 'multi'
export interface Binding {
  key: string
  label: string
  type: Input
  source: Source
  required: boolean
  choices: string[]
  group?: string
  rowSet?: string
  separate?: boolean
}
export interface Position extends Binding {
  id: string
  anchor?: string
  typedList?: boolean
  evidence?: { basis: string; scope?: string; candidates?: string[]; locator?: string }
  columnGroup?: string
  where: string
  token: boolean
  paired?: boolean
  manual?: boolean
  marks?: number[]
  hint?: string
  series?: {id:string;count:number;label:string;shared?:boolean}
  sampleTable?: {id:string;count:number;label:string;answers?:boolean;total?:boolean;results?:boolean}
  defaultValue?: string
  options?: string[]
  inherited?: boolean
}
export interface Draft {
  coverage?: Coverage
  name: string
  kind: Kind
  sha: string
  draftId: string
  previous: number
  catalog: Record<string, string>
  warnings: string[]
  blocked: string[]
  slots: Position[]
}
export interface Version {
  name: string
  kind: Kind
  version: number
  id: string
  sha: string
  inUse?: boolean
  active?: boolean
}
export interface Entry extends Version {
  notices?: string[]
  fields: Array<Binding & { count: number }>
  context: Record<string, string>
  contextStamp: string
  values: Record<string, string>
  revision: number
  writable: boolean
  accepted: boolean
  copyId: string
}
export interface Coverage {
  schema: string
  decisionCount: number
  unresolvedMarkers: number
  standard: number
  extra: number
  locked: number
  ignore: number
  review: number
}
export interface WriteAudit {
  checkedPositions: number
  filledPositions: number
  missingStandard: string[]
  emptyExtra: number
  status: 'needs_review' | 'checked'
}
export interface FileResult {
  contentBase64: string
  copyId: string
  sha256: string
  pending?: number
  writeAudit?: WriteAudit
}
export interface Verification {
  layoutDraft?: FileResult & { paragraphs: number; versionId: string }
  same: boolean
  accepted: boolean
  count: number
  flags: string[]
  diff: Array<{where: string; before: string; after: string; moved: boolean}>
}

export async function formStatus() {
  const result = await platformRequest<{ documentForms?: { enabled: boolean; canManage: boolean } }>('/api/integrations/status')
  return result.documentForms
}
export function submit<T>(path: string, body: object) {
  return platformRequest<T>('/api/integrations/document-forms/' + path, { method: 'POST', body, signal: AbortSignal.timeout(60000) })
}
export function fileFrom(event: Event) { return (event.target as HTMLInputElement).files?.[0] }
export function readFile(file: File | undefined): Promise<string> {
  if (!file || !/\.docx$/i.test(file.name) || file.size > 7 * 1024 ** 2) throw new Error('请选择不超过 7 MiB 的 DOCX 文件')
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1])
    reader.onerror = () => reject(new Error('文件读取失败'))
    reader.readAsDataURL(file)
  })
}
export function download(file: FileResult, name: string) {
  const bytes = Uint8Array.from(atob(file.contentBase64), c => c.charCodeAt(0))
  const href = URL.createObjectURL(new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }))
  const link = document.createElement('a')
  link.href = href
  link.download = name.replace(/[/\\:*?"<>|]/g, '-') + '.docx'
  link.click()
  setTimeout(() => URL.revokeObjectURL(href), 30000)
}
