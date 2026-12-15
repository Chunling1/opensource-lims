import { beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import FormAdmin from './DocumentFormAdmin.vue'
import FormEntry from './DocumentFormEntry.vue'
import { platformRequest } from '../../services/platform/http'

vi.mock('../../services/platform/http', () => ({ platformRequest: vi.fn() }))
vi.mock('./api', async original => ({ ...await original<typeof import('./api')>(), download: vi.fn() }))
const send = vi.mocked(platformRequest)
const meta = { id: 'ver', version: 1, kind: 'report', sha: 'AA', name: '空表' }
const pos = { type: 'text', key: '', choices: [], required: false }
const coverage = { schema: 'document-form/2', standard: 1, extra: 1, review: 1, locked: 1,
  ignore: 1, decisionCount: 1, unresolvedMarkers: 1 }
const mockDraft = { ...meta, draftId: 'd', catalog: { SampleNo: '样品编号', ReportNo: '报告编号' },
  coverage, warnings: [], blocked: [], slots: [
    { ...pos, id: 's0', where: '段1', source: 'review', label: '编号',
      evidence: { scope: '试件组', basis: '标题有分歧', locator: '行内标题', candidates: ['SampleNo', 'ReportNo', 'Unknown'] }},
    { ...pos, id: 's1', where: '段2', source: 'extra', label: '状态', type: 'choice',
      typedList: true, choices: ['干燥', '潮湿'] },
    { ...pos, id: 's2', where: '段3', source: 'standard', key: 'ReportNo', label: '报告号' },
    { ...pos, id: 's3', where: '段4', source: 'locked', label: '签章' },
    { ...pos, id: 's4', where: '段5', source: 'ignore', label: '待定', manual: true, hint: '原占位 XX' },
  ] }

beforeEach(() => {
  send.mockReset().mockImplementation(async path => {
    if (path.endsWith('/status')) return { documentForms: { enabled: true, canManage: true } }
    if (path.endsWith('/list')) return { items: [meta] }
    if (path.endsWith('/inspect')) return mockDraft
    if (path.endsWith('/preview')) return { pending: 1, proofOnly: true }
    if (path.endsWith('/open')) return { ...meta, revision: 1, writable: true, values: {}, context: { SampleNo: '' },
      fields: [{ ...pos, source: 'standard', key: 'SampleNo', label: '样品编号', count: 2 }] }
    if (path.endsWith('/generate')) return { copyId: 'id1', writeAudit: {
      checkedPositions: 2, filledPositions: 0, missingStandard: ['样品编号'], emptyExtra: 0, status: 'needs_review' } }
    throw Error(path)
  })
})

async function inspect() {
  const v = mount(FormAdmin)
  await flushPromises()
  const input = v.get('[data-test="form-file"]')
  Object.defineProperty(input.element, 'files', { value: [new File(['example'], '空表.docx')] })
  await input.trigger('change')
  await v.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(() => expect(v.text()).toContain('段1'))
  return v
}

it('explains uncertain matches and permits only explicitly selected provider keys', async () => {
  const view = await inspect()
  expect(view.get('[data-test="decisions"]').text()).toContain('1 项待决定')
  expect(view.text()).toContain('标题有分歧')
  expect(view.text()).toContain('试件组')
  expect(view.findAll('[data-test="pick-key"]').map(x => x.text())).toEqual(['样品编号', '报告编号'])
  expect(view.get('[data-test="publish"]').attributes('disabled')).toBeDefined()
  await view.get('[data-test="partial-proof"]').trigger('click')
  await flushPromises()
  expect(send.mock.calls.find(([url]) => url.endsWith('/preview'))?.[1]?.body).toEqual({
    draftId: 'd', changes: {}, partial: true })
  expect(view.get('[data-test="publish"]').attributes('disabled')).toBeDefined()
  await view.get('[data-test="pick-key"]').trigger('click')
  expect(view.get('[data-test="decisions"]').text()).toContain('0 项待决定')
  expect(view.get('[data-test="decisions"]').text()).toContain('手动调整 1 处')
  await view.get('[data-test="reset-binding"]').trigger('click')
  expect(view.get('[data-test="decisions"]').text()).toContain('1 项待决定')
})

it('keeps native dropdown choices intact', async () => {
  const view = await inspect()
  await view.findAll('button').find(b => b.text().startsWith('新增字段'))!.trigger('click')
  expect(view.text()).toContain('干燥、潮湿')
  expect(view.find('input[aria-label="段2选项"]').exists()).toBe(false)
  expect(view.find('select[aria-label="段2取值来源"] optgroup').exists()).toBe(false)
})

it('separates empty data and actual write count and clears results on a new record', async () => {
  const v = mount(FormEntry, { props: { kind: 'report', number: 'ABC' } })
  await flushPromises()
  await v.get('[data-test="open-forms"]').trigger('click')
  await flushPromises()
  expect(v.get('[data-test="source-gaps"]').text()).toContain('样品编号')
  await v.get('[data-test="generate-form"]').trigger('click')
  await flushPromises()
  const audit = v.get('[data-test="write-audit"]').text()
  expect(audit).toContain('0 / 2')
  expect(audit).toContain('样品编号')
  expect(audit).not.toContain('通过')
  await v.setProps({ number: 'DEF' })
  expect(v.find('[data-test="write-audit"]').exists()).toBe(false)
})


it('discloses populated results and clears them by one decision without reusing a saved value', async () => {
  const view = mount(FormAdmin)
  await flushPromises()
  const table = { id: 'g', count: 4, label: '检测表', results: true }
  send.mockResolvedValueOnce({ ...mockDraft, slots: Array.from({length: 4}, (_, i) => ({
    ...pos, id: 's'+i, label: '结果', where: '表位'+i, source: 'review', sampleTable: table,
    group: '行'+i, columnGroup: 'c1', type: 'text',
  })) })
  const input = view.get('[data-test="form-file"]')
  Object.defineProperty(input.element, 'files', {value: [new File(['demo'], '检测.docx')]})
  await input.trigger('change')
  await view.get('[data-test="inspect"]').trigger('click')
  await vi.waitFor(() => expect(view.find('[data-test="clear-examples"]').exists()).toBe(true))
  expect(view.get('[data-test="decisions"]').text()).toContain('1 项待决定')
  expect(view.get('[data-test="clear-examples"]').text()).toContain('清除预填结果')
  await view.get('[data-test="clear-examples"]').trigger('click')
  expect(view.get('[data-test="decisions"]').text()).toContain('0 项待决定')
  expect(view.get('[data-test="decisions"]').text()).toContain('手动调整 4 处')
  expect(view.text()).toContain('补充录入 4 处')
})
