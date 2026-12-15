import { beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ReportLayoutAdmin from './ReportLayoutAdmin.vue'
import { layouts } from './reportLayouts'

vi.mock('./reportLayouts', () => ({ layouts: vi.fn() }))
vi.mock('./api', () => ({
  readFile: vi.fn().mockResolvedValue('QQ=='),
  fileFrom: (e: Event) => (e.target as HTMLInputElement).files?.[0],
}))

const call = vi.mocked(layouts)
const catalogData = {
  projects: [{ id: '1', code: 'ENV01', name: '环境监测', department: '环境室' }],
  items: [],
}

beforeEach(() => {
  call.mockReset()
})

async function mountWithFile() {
  const wrapper = mount(ReportLayoutAdmin)
  await flushPromises()
  const input = wrapper.get('[data-test="layout-file"]')
  Object.defineProperty(input.element, 'files', { value: [new File(['doc'], '监测模板.docx')] })
  await input.trigger('change')
  await flushPromises()
  return wrapper
}

it('提示修订记录并在管理员确认接受修订后重新识别', async () => {
  call.mockImplementation(async (op, body) => {
    if (op === 'catalog') return catalogData
    if (op === 'inspect' && !(body as Record<string, unknown>)?.acceptRevisions) {
      return {
        draftId: 'd-rev', blocked: true, needsRevisionAccept: true, revisionCount: 12,
        warning: '检测到 12 处 Word 修订记录', blocks: [], targets: [], slots: [], residuals: [],
        roles: [], regions: {}, catalog: { ProjectName: '项目名称' },
      }
    }
    if (op === 'inspect' && (body as Record<string, unknown>)?.acceptRevisions) {
      return {
        draftId: 'd-clean', blocked: false, revisionsAccepted: 12,
        warning: '已按确认接受 12 处历史修订记录', blocks: [], targets: [],
        slots: [{ id: 'f0', label: '项目名称', key: 'ProjectName', tag: '', hint: 'ProjectName', reason: '', area: 'cover' }],
        residuals: [], roles: ['审核', '签发'], regions: { cover: [0, 5], sign: [6, 8] },
        catalog: { ProjectName: '项目名称' },
      }
    }
    throw new Error(op)
  })

  const wrapper = await mountWithFile()
  await wrapper.get('[data-test="layout-inspect"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('[data-test="layout-revision-box"]').text()).toContain('12')
  expect(wrapper.get('[data-test="layout-publish"]').attributes('disabled')).toBeDefined()

  await wrapper.get('[data-test="layout-accept-revisions"]').trigger('click')
  await flushPromises()
  expect(wrapper.find('[data-test="layout-revision-box"]').exists()).toBe(false)
  expect(wrapper.get('[data-test="layout-publish"]').attributes('disabled')).toBeUndefined()
})

it('存在历史残值时阻断发布，勾选自动清理并一键绑定待确认项后允许启用', async () => {
  call.mockImplementation(async (op) => {
    if (op === 'catalog') return catalogData
    if (op === 'inspect') {
      return {
        draftId: 'd-res', blocked: false, warning: '检测到 1 处历史残值',
        blocks: [], targets: [],
        slots: [
          { id: 'f0', label: '项目名称', key: 'ProjectName', tag: '', hint: 'ProjectName', reason: '', area: 'cover' },
          { id: 'f1', label: '项目负责人', key: '', tag: '', hint: '', reason: '请关联已有字段或新增', area: 'sign' },
        ],
        residuals: [{ id: 'r0', area: 'sign', label: '审核', value: '方建武', preview: '块 12 · 6行 2列　审核 | 方建武', reason: '疑似旧签字人' }],
        roles: ['审核', '签发'], regions: { cover: [0, 5], sign: [6, 6] },
        catalog: { ProjectName: '项目名称' },
      }
    }
    if (op === 'publish') {
      return { id: 'v1', name: '监测模板', version: 1, reportType: '产品报告', language: 'CN', fields: [] }
    }
    throw new Error(op)
  })

  const wrapper = await mountWithFile()
  await wrapper.get('[data-test="layout-inspect"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('[data-test="layout-residuals-box"]').text()).toContain('方建武')
  // Unresolved pending slot + unchecked residual cleanup -> disabled
  expect(wrapper.get('[data-test="layout-publish"]').attributes('disabled')).toBeDefined()

  await wrapper.get('[data-test="layout-pending-extra"]').trigger('click')
  await flushPromises()
  // Still disabled until residual cleanup checkbox is explicitly confirmed
  expect(wrapper.get('[data-test="layout-publish"]').attributes('disabled')).toBeDefined()

  await wrapper.get('[data-test="layout-clear-residuals"]').setValue(true)
  await flushPromises()
  expect(wrapper.get('[data-test="layout-publish"]').attributes('disabled')).toBeUndefined()

  await wrapper.get('[data-test="layout-publish"]').trigger('click')
  await flushPromises()
  const pubCall = call.mock.calls.find(([op]) => op === 'publish')
  expect(pubCall?.[1]).toMatchObject({ draftId: 'd-res', confirmed: true, clearResiduals: true })
  expect(wrapper.get('[data-test="layout-published"]').text()).toContain('V1 已启用')
})
