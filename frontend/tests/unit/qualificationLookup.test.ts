// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent } from 'vue'
import {
  fetchQualificationFacets,
  fetchQualificationLookup,
  fetchQualificationSearch,
  fetchQualificationStatus,
  verifyExternalQualifications,
  type QualificationStatus,
} from '../../src/modules/services/qualificationLookup'
import { isListRead } from '../../src/modules/services/listReadState'
import ExternalQualificationPicker from '../../src/modules/components/ExternalQualificationPicker.vue'

const BootstrapModalStub = defineComponent({
  name: 'BootstrapModal',
  props: { open: Boolean, title: String },
  emits: ['close'],
  template: '<div v-if="open" data-testid="modal"><h2>{{ title }}</h2><slot name="toolbar" /><slot /><slot name="footer" /></div>',
})

const ElButtonStub = defineComponent({
  name: 'ElButton',
  props: { disabled: Boolean, type: String },
  emits: ['click'],
  template: '<button type="button" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
})

describe('qualification lookup service & picker', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('recognizes qualification read endpoints as list reads', () => {
    expect(isListRead('/api/integrations/qualification/status', 'GET')).toBe(true)
    expect(isListRead('/api/integrations/qualification/facets', 'GET')).toBe(true)
    expect(isListRead('/api/integrations/qualification/search?q=228', 'GET')).toBe(true)
    expect(isListRead('/api/integrations/qualification/lookup?location_id=x', 'GET')).toBe(true)
  })

  it('fetches status and encodes lookup query parameters cleanly', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          code: 0,
          message: 'ok',
          data: {
            enabled: true,
            categories: [{ value: 'cnas-testing', label: 'CNAS 检测能力' }],
            locales: ['zh-CN', 'en'],
            locations: [{ id: 'loc-1', label: '实验室 1' }],
            timeoutSeconds: 10,
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    const status = await fetchQualificationStatus()
    expect(status.enabled).toBe(true)
    expect(status.locations).toEqual([{ id: 'loc-1', label: '实验室 1' }])
    expect(fetchMock).toHaveBeenCalledWith('/api/integrations/qualification/status', expect.any(Object))

    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          code: 0,
          message: 'ok',
          data: {
            libraryId: 'lib-1',
            page: 2,
            pageSize: 20,
            total: 1,
            items: [],
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    const result = await fetchQualificationLookup({
      locationId: 'loc-1',
      category: 'cnas-testing',
      date: '2026-10-01',
      locale: 'en',
      page: 2,
      pageSize: 20,
    })
    expect(result.libraryId).toBe('lib-1')
    expect(String(fetchMock.mock.calls[1]![0])).toContain(
      '/api/integrations/qualification/lookup?location_id=loc-1&category=cnas-testing&date=2026-10-01&locale=en&page=2&page_size=20',
    )
  })

  it('displays standards, restrictions, fallback markers, handles 404, and emits apply', async () => {
    const status: QualificationStatus = {
      enabled: true,
      categories: [{ value: 'cnas-testing', label: 'CNAS 检测能力' }],
      locales: ['zh-CN', 'en'],
      locations: [{ id: 'loc-small', label: '测试地点' }],
      timeoutSeconds: 10,
    }

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          code: 0,
          message: 'ok',
          data: {
            libraryId: 'lib-1',
            page: 1,
            pageSize: 50,
            total: 1,
            items: [
              {
                id: 'item-1',
                lockToken: 1,
                objectNo: '1',
                itemNo: '1',
                onsiteAllowed: true,
                objectName: '建筑材料',
                itemName: '氧指数',
                note: '',
                category: '一、建筑材料',
                categoryPath: ['一、建筑材料'],
                locale: 'en',
                matchedLocale: 'zh-CN',
                requestedLocale: 'en',
                fallback: true,
                availableLocales: ['zh-CN'],
                details: [
                  {
                    id: 'det-1',
                    effectiveDate: '2026-06-09',
                    restrictionText: '仅测室温条件',
                    note: '',
                    restrictionFallback: true,
                    standards: [
                      {
                        id: 'std-1',
                        raw: 'GB/T 2406.1-2008',
                        name: '塑料 用氧指数法测定燃烧行为',
                        codeRaw: 'GB/T 2406.1-2008',
                        codeNormalized: 'GB/T2406.1-2008',
                        editionText: '2008',
                        clausesRaw: '',
                      },
                    ],
                    calibrationSegments: [],
                  },
                ],
              },
            ],
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    const wrapper = mount(ExternalQualificationPicker, {
      props: { modelValue: true, status, defaultDate: '2026-10-01' },
      global: {
        stubs: { BootstrapModal: BootstrapModalStub, ElButton: ElButtonStub },
      },
    })

    await wrapper.find('form').trigger('submit.prevent')
    await flushPromises()

    expect(wrapper.text()).toContain('氧指数')
    expect(wrapper.text()).toContain('建筑材料')
    expect(wrapper.text()).toContain('GB/T 2406.1-2008')
    expect(wrapper.text()).toContain('仅测室温条件')
    expect(wrapper.text()).toContain('译文回退')
    expect(wrapper.text()).toContain('回退原文限制')

    await wrapper.find('input[type="checkbox"]').setValue(true)
    const applyBtn = wrapper.findAll('button').find((b) => b.text().includes('应用到样品'))!
    await applyBtn.trigger('click')

    const emitted = wrapper.emitted('apply')
    expect(emitted).toHaveLength(1)
    expect(emitted![0]![0]).toHaveLength(1)

    // Verify 404 qualification_not_found friendly empty banner
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({ code: 404, error: 'qualification_not_found', message: '所选日期无有效资质', data: null }),
        { status: 404, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    await wrapper.setProps({ modelValue: true })
    await wrapper.find('form').trigger('submit.prevent')
    await flushPromises()
    expect(wrapper.text()).toContain('所选日期无有效资质')
  })

  it('supports commercial anti-scraping search mode with CMA/CNAS/一单一库 badges and snapshot apply', async () => {
    const status: QualificationStatus = {
      enabled: true,
      supportsSearch: true,
      categories: [{ value: 'cma-testing', label: 'CMA 检测' }],
      locales: ['zh-CN', 'en'],
      locations: [],
      timeoutSeconds: 10,
    }

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            code: 0,
            message: 'ok',
            data: {
              asOf: '2026-10-01',
              locations: [{ id: 'loc-dz', label: '实验室A', hasCma: true, hasCnas: true }],
              categories: ['金属材料'],
              supportedSchemes: ['all', 'cma', 'cnas'],
              activeCatalog: { configured: true, id: 'yy-1', catalogMonth: '2026-07', effectiveDate: '2026-07-01', entryCount: 895 },
              searchRules: { minEffectiveQueryChars: 2, emptyPreviewMaxPageSize: 20, maxPage: 5, maxPageSize: 50 },
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            code: 0,
            message: 'ok',
            data: {
              asOf: '2026-10-01',
              query: '拉伸',
              mode: 'all',
              previewOnly: false,
              page: 1,
              pageSize: 20,
              maxPage: 5,
              total: 1,
              hasMore: false,
              catalogMeta: { configured: true, catalogMonth: '2026-07', effectiveDate: '2026-07-01' },
              items: [
                {
                  matchKey: 'loc-dz|GB/T228.1-2021|金属材料|拉伸试验',
                  locationId: 'loc-dz',
                  locationName: '实验室A',
                  objectName: '金属材料',
                  itemName: '拉伸试验',
                  category: '金属材料',
                  categoryPath: ['金属材料'],
                  standardCode: 'GB/T 228.1-2021',
                  codeNormalized: 'GB/T228.1-2021',
                  standardName: '金属材料拉伸试验',
                  locale: 'zh-CN',
                  requestedLocale: 'zh-CN',
                  fallback: false,
                  hasCma: true,
                  hasCnas: true,
                  inYidanYiku: false,
                  yidanYikuVersionMismatch: false,
                  yidanYikuCatalogMonth: '2026-07',
                  yidanYikuCatalogEditions: [],
                  cmaSealEligible: false,
                  cnasSealEligible: true,
                  badges: ['CMA资质', '非一单一库', 'CNAS资质'],
                  hasRestriction: true,
                  schemes: {
                    cma: {
                      active: true,
                      qualificationCategory: 'cma-testing',
                      certificateNumber: 'CMA-1',
                      libraryId: 'l1',
                      capabilityId: 'c1',
                      detailId: 'd1',
                      effectiveDate: '2026-01-01',
                      expiryDate: '2028-12-31',
                      detailEffectiveDate: null,
                      clausesRaw: '',
                      editionText: '2021',
                      restrictionText: '仅测室温拉伸',
                      restrictionFallback: false,
                      note: '',
                      onsiteAllowed: false,
                    },
                    cnas: {
                      active: true,
                      qualificationCategory: 'cnas-testing',
                      certificateNumber: 'CNAS-1',
                      libraryId: 'l2',
                      capabilityId: 'c2',
                      detailId: 'd2',
                      effectiveDate: '2026-01-01',
                      expiryDate: '2028-12-31',
                      detailEffectiveDate: null,
                      clausesRaw: '第7章',
                      editionText: '2021',
                      restrictionText: '不含高温拉伸',
                      restrictionFallback: false,
                      note: '',
                      onsiteAllowed: true,
                    },
                  },
                },
              ],
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )

    const wrapper = mount(ExternalQualificationPicker, {
      props: { modelValue: true, status, defaultDate: '2026-10-01' },
      global: { stubs: { BootstrapModal: BootstrapModalStub, ElButton: ElButtonStub } },
    })
    await flushPromises()
    expect(wrapper.text()).toContain('一单一库清单：2026-07（895 条）')

    // 1-char query blocked client-side before sending network request
    await wrapper.find('#ext-qual-search-q').setValue('拉')
    await wrapper.find('form').trigger('submit.prevent')
    await flushPromises()
    expect(wrapper.text()).toContain('至少包含 2 个有效字符')
    expect(fetchMock).toHaveBeenCalledTimes(1)

    // 2-char query hits /api/integrations/qualification/search
    await wrapper.find('#ext-qual-search-q').setValue('拉伸')
    await wrapper.find('form').trigger('submit.prevent')
    await flushPromises()
    expect(wrapper.text()).toContain('CMA资质')
    expect(wrapper.text()).toContain('非一单一库')
    expect(wrapper.text()).toContain('CNAS资质')
    expect(wrapper.text()).toContain('不可加盖 CMA 章')
    expect(wrapper.text()).toContain('仅测室温拉伸')
    expect(wrapper.text()).toContain('不含高温拉伸')

    const checkboxes = wrapper.findAll('tbody input[type="checkbox"]')
    await checkboxes[0]!.setValue(true)
    const applyBtn = wrapper.findAll('button').find((b) => b.text().includes('应用到样品'))!
    await applyBtn.trigger('click')
    const emitted = wrapper.emitted('apply')
    expect(emitted).toHaveLength(1)
    const applied = emitted![0]![0] as Array<{ complianceSnapshot?: { badges: string[]; cmaSealEligible: boolean } }>
    expect(applied[0]!.complianceSnapshot?.badges).toEqual(['CMA资质', '非一单一库', 'CNAS资质'])
    expect(applied[0]!.complianceSnapshot?.cmaSealEligible).toBe(false)

    // Verify service helpers call expected paths cleanly
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ code: 0, message: 'ok', data: { asOf: '2026-10-01', allPassed: true, results: [], catalogMeta: { configured: true, catalogMonth: '2026-07', effectiveDate: '2026-07-01' } } }), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    const ver = await verifyExternalQualifications({
      asOf: '2026-10-01',
      items: [{ locationId: 'loc-dz', standardCode: 'GB/T 228.1-2021', objectName: '金属材料', itemName: '拉伸试验', requireCmaSeal: true }],
    })
    expect(ver.allPassed).toBe(true)
    expect(typeof fetchQualificationFacets).toBe('function')
    expect(typeof fetchQualificationSearch).toBe('function')
  })
})
