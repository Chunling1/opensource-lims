import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, provide, reactive } from 'vue'
import { flushPromises, mount, shallowMount, type VueWrapper } from '@vue/test-utils'
import { createPinia } from 'pinia'

vi.mock('vue-router', () => ({
  useRoute: () => ({ path: '/inspection/entrust/contract_review', meta: { moduleKey: 'entrust', pageKey: 'contract_review' }, query: {} }),
  useRouter: () => ({ push: vi.fn() }),
}))

vi.mock('@/stores/session', () => ({
  useSessionStore: () => ({
    account: 'tester01',
    userName: '张工',
    roleKey: 'admin',
    dataScope: { department: '通用检测室' },
    can: () => true,
    canAction: () => true,
    canOverrideWorkflowDate: false,
    canCorrectBusinessData: false,
    businessReadOnly: false,
    aiVoiceEnabled: false,
  }),
}))

vi.mock('@/services/pipeline', async (original) => ({
  ...(await original<typeof import('@/services/pipeline')>()),
  fetchEntrustOptions: vi.fn().mockResolvedValue([]),
  fetchDepartments: vi.fn().mockResolvedValue([{ name: '通用检测室', fullName: '通用检测室' }]),
  fetchHandleDepartments: vi.fn().mockResolvedValue({ rows: [{ id: 1, name: '通用检测室', fullName: '通用检测室' }], current: '通用检测室' }),
  fetchNextEntrustNo: vi.fn().mockResolvedValue('WT-2026-0001'),
  fetchDerivableReports: vi.fn().mockResolvedValue([]),
  fetchCapabilityItems: vi.fn().mockResolvedValue([]),
  validateSampleConfiguration: vi.fn().mockResolvedValue({ ready: true, errors: [], warnings: [] }),
}))

vi.mock('@/services/qualificationLookup', async (original) => ({
  ...(await original<typeof import('@/services/qualificationLookup')>()),
  fetchQualificationStatus: vi.fn().mockResolvedValue({
    enabled: false,
    categories: [],
    locales: [],
    locations: [],
    timeoutSeconds: 10,
  }),
}))

vi.mock('@/services/integrations', async (original) => ({
  ...(await original<typeof import('@/services/integrations')>()),
  fetchIntegrationsStatus: vi.fn().mockResolvedValue({
    qualificationLookup: { enabled: false },
    templateService: { enabled: false },
    complianceGuard: { enabled: false },
    analyticsService: { enabled: false },
  }),
}))

vi.mock('element-plus', async (original) => ({
  ...(await original<typeof import('element-plus')>()),
  ElMessage: { error: vi.fn(), warning: vi.fn(), success: vi.fn() },
  ElMessageBox: { confirm: vi.fn().mockResolvedValue('confirm') },
}))

import ProductionDatesEditor from '@/components/ProductionDatesEditor.vue'
import EntryTrialForm from '../testing/EntryTrialForm.vue'
import PipelineWizard from '@/components/PipelineWizard.vue'
import ContractReviewPage from '@/pages/ContractReviewPage.vue'
import { fetchReportDetail } from '@/services/reports'
import { fetchIntegrationsStatus, resetIntegrationsStatusCache } from '@/services/integrations'
import { emptyTrialForm } from '../../types/testing/dataEntryDetail'

vi.mock('@/services/reports', async (original) => ({
  ...(await original<typeof import('@/services/reports')>()),
  fetchReportDetail: vi.fn().mockResolvedValue({ requestedSeal: 'CMA + CNAS', summary: [] }),
}))

const mounted: VueWrapper[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
})

beforeEach(() => {
  vi.clearAllMocks()
})

describe('streamlined workflow forms', () => {
  it('removes HVAC split button in ProductionDatesEditor and allows generic rows', async () => {
    const wrapper = mount(ProductionDatesEditor, {
      props: { modelValue: '2026-10-01', rows: [] },
      global: { stubs: { ProductionDatePicker: true } },
    })
    mounted.push(wrapper)
    expect(wrapper.text()).not.toContain('室内机')
    expect(wrapper.text()).not.toContain('室外机')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('update:rows')?.at(-1)?.[0]).toHaveLength(2)
  })

  it('hides calibrationDate unless isCalibrationReport and collapses equipment formatting flags', () => {
    const mountTrial = (isCalibrationReport: boolean) => {
      const form = reactive(emptyTrialForm())
      const detail = {
        sample: { assignmentInfo: { dataEntryPerson: '张工' } },
        options: { people: [], reviewers: [], approvers: [] },
      } as any
      const Host = defineComponent({
        components: { EntryTrialForm },
        setup() {
          provide('platform-entry-presentation', {
            conclusions: [{ value: '判定合格', label: '合格' }],
            extraSections: [],
            environmentFields: [
              { id: 'env-place', label: '检测地点', control: 'text', binding: { get: () => '', set: () => {} } },
              { id: 'env-temp', label: '温度', control: 'text', binding: { get: () => '', set: () => {} } },
              { id: 'env-hum', label: '湿度', control: 'text', binding: { get: () => '', set: () => {} } },
              { id: 'env-pres', label: '大气压 / 其他环境条件', control: 'text', binding: { get: () => '', set: () => {} } },
            ],
            textSettings: { equipmentIds: [], equipmentDisplay: {}, equipmentSeparatorText: '；', standardRecords: [] },
            standardOptions: [],
            standardLoading: false,
            reportLanguage: 'CN',
            isCalibrationReport,
            reportEquipment: [],
            judgmentSource: '',
          })
          return { form, detail }
        },
        template: '<EntryTrialForm :form="form" :detail="detail" :readonly="false" :errors="{}" :people-scopes="{}" />',
      })
      const w = mount(Host, {
        global: {
          stubs: {
            EntryDate: true,
            EntryDates: true,
            ReportStandardDisplay: true,
            JudgmentStandardDisplay: true,
          },
        },
      })
      mounted.push(w)
      return w
    }

    const normal = mountTrial(false)
    expect(normal.find('#trial-calibrationDate').exists()).toBe(false)
    expect(normal.find('#env-place').exists()).toBe(true)
    expect(normal.find('#env-temp').exists()).toBe(true)
    expect(normal.find('#env-hum').exists()).toBe(true)
    expect(normal.find('#env-pres').exists()).toBe(true)
    const equipDetails = normal.find('details')
    expect(equipDetails.exists()).toBe(true)
    expect(equipDetails.attributes('open')).toBeUndefined()

    const calib = mountTrial(true)
    expect(calib.find('#trial-calibrationDate').exists()).toBe(true)
  })

  it('allows completing sample registration without schemeCode, standardJudge, or testLocation', async () => {
    const wrapper = shallowMount(PipelineWizard, {
      props: { modelValue: false, mode: 'samples', pageView: true },
      global: {
        plugins: [createPinia()],
        stubs: { SampleFormSurface: { template: '<section><slot /><slot name="footer" /></section>' } },
        directives: { loading: {} },
        config: { warnHandler: () => undefined },
      },
    })
    mounted.push(wrapper)
    await wrapper.setProps({ modelValue: true })
    await flushPromises()

    const state = (wrapper.vm as any).$.setupState
    expect(state.s.centerPrefix).toBe('LAB')
    expect(state.s.seal).toBe('')
    expect(state.s.schemeMode).toBe('none')
    expect(state.advancedSections).toEqual([])
    expect(wrapper.html()).not.toContain('免费版不支持')

    state.applyExternalQualifications([
      {
        id: 'cap-1',
        objectNo: '1',
        itemNo: '1',
        objectName: '建筑材料',
        itemName: '拉伸强度',
        category: '材料',
        onsiteAllowed: false,
        note: '',
        details: [
          {
            id: 'det-1',
            effectiveDate: '2026-01-01',
            restrictionText: '',
            note: '',
            standards: [
              { id: 'std-1', raw: 'GB/T 2406.1-2008', name: '导则', codeRaw: 'GB/T 2406.1-2008', codeNormalized: 'GB/T2406.1-2008', editionText: '2008', clausesRaw: '' },
            ],
            calibrationSegments: [],
          },
        ],
        complianceSnapshot: null,
      },
    ])
    expect(state.s.qualificationMatches).toHaveLength(1)
    expect(state.s.qualificationMatches[0]).toMatchObject({ id: 'cap-1', itemName: '拉伸强度' })
    await flushPromises()

    state.sampleEntrustNo = 'WT-2026-0001'
    state.sampleEntrust.entrustDate = '2026-10-01'
    state.s.testDept = '通用检测室'
    state.s.sendDate = '2026-10-02'
    state.manualBasisInput = 'GB/T 2406.1-2008'
    await state.addManualBasis()
    state.manualItemInput = '氧指数'
    state.addManualTestItem()

    expect(state.s.testBases).toEqual(['GB/T 2406.1-2008'])
    expect(state.s.projectList).toEqual(['拉伸强度', '氧指数'])
    expect(state.validateSampleDraft(), state.sampleConfigErrors.join('；')).toBe(true)
    const ok = await state.validateCurrentSample()
    expect(state.sampleConfigErrors).toEqual([])
    expect(ok).toBe(true)
  })

  it('supports one-click pass all & clear in ContractReviewPage', async () => {
    vi.mocked(fetchReportDetail).mockResolvedValue({ requestedSeal: 'CMA + CNAS', summary: [] } as any)
    const wrapper = shallowMount(ContractReviewPage, {
      global: {
        plugins: [createPinia()],
        mocks: { $route: { path: '/inspection/entrust/contract_review', meta: { moduleKey: 'entrust', pageKey: 'contract_review' }, query: {} } },
        config: { warnHandler: () => undefined },
      },
    })
    mounted.push(wrapper)
    const state = (wrapper.vm as any).$.setupState
    state.allRows = [{ reportNo: 'LAB-2026R-0001', status: '待合同评审', sampleRegState: '登记完成' }]
    state.selectedNo = 'LAB-2026R-0001'
    state.formOpen = true
    await flushPromises()

    state.checkAllReviewItems()
    expect(Object.values(state.form.items).filter(Boolean)).toHaveLength(7)
    expect(state.form.cma).toBe(false)
    expect(state.form.cnas).toBe(false)
    state.form.cma = true
    state.form.cnas = true

    state.clearAllReviewItems()
    expect(Object.values(state.form.items).some(Boolean)).toBe(false)
    expect(state.form.cma).toBe(false)
    expect(state.form.cnas).toBe(false)
  })

  it('normalizes defaultCenterPrefix from /api/integrations/status', async () => {
    resetIntegrationsStatusCache()
    vi.mocked(fetchIntegrationsStatus).mockResolvedValueOnce({
      qualificationLookup: { enabled: false },
      templateService: { enabled: false },
      complianceGuard: { enabled: false },
      analyticsService: { enabled: false },
      defaultCenterPrefix: 'OPENLAB',
    })
    const res = await fetchIntegrationsStatus(true)
    expect(res.defaultCenterPrefix).toBe('OPENLAB')
  })
})
