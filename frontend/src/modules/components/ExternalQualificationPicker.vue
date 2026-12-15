<template>
  <BootstrapModal
    v-if="modelValue"
    :open="modelValue"
    :title="useSearchMode ? '外部资质库智能检索（CMA / CNAS / 一单一库）' : '外部资质库范围查询'"
    size="xl"
    scrollable
    fullscreen-mobile
    fill-height
    body-class="p-0 mx-3"
    @close="emit('update:modelValue', false)"
  >
    <template #toolbar>
      <!-- Commercial on-demand anti-scraping search toolbar -->
      <form v-if="useSearchMode" class="row g-2 align-items-end py-3" @submit.prevent="searchFromFirstPage">
        <div class="col-12 col-md-4">
          <label for="ext-qual-search-q" class="form-label small mb-1">标准号 / 检测参数关键词</label>
          <input
            id="ext-qual-search-q"
            v-model="searchQuery"
            type="text"
            class="form-control form-control-sm"
            placeholder="输入至少2个有效字符（空词可预览第1页）"
          />
        </div>
        <div class="col-6 col-md-2">
          <label for="ext-qual-search-mode" class="form-label small mb-1">检索字段</label>
          <select id="ext-qual-search-mode" v-model="searchMode" class="form-select form-select-sm">
            <option value="all">标准 + 参数</option>
            <option value="standard">仅按标准号/名称</option>
            <option value="parameter">仅按对象/参数</option>
          </select>
        </div>
        <div class="col-6 col-md-2">
          <label for="ext-qual-search-loc" class="form-label small mb-1">实验室地点</label>
          <select id="ext-qual-search-loc" v-model="locationId" class="form-select form-select-sm">
            <option value="">全部地点</option>
            <option v-for="loc in effectiveLocations" :key="loc.id" :value="loc.id">
              {{ loc.label }}
            </option>
          </select>
        </div>
        <div class="col-6 col-md-2">
          <label for="ext-qual-search-scheme" class="form-label small mb-1">资质类别</label>
          <select id="ext-qual-search-scheme" v-model="schemeFilter" class="form-select form-select-sm">
            <option value="all">全部（CMA + CNAS）</option>
            <option value="cma">仅 CMA 资质</option>
            <option value="cnas">仅 CNAS 资质</option>
            <option v-for="cat in categoryOptions" :key="cat.value" :value="cat.value">
              {{ cat.label }}
            </option>
          </select>
        </div>
        <div class="col-6 col-md-2">
          <label for="ext-qual-date" class="form-label small mb-1">业务日期</label>
          <input
            id="ext-qual-date"
            v-model="businessDate"
            type="date"
            class="form-control form-control-sm"
            required
          />
        </div>
        <div class="col-12 d-flex flex-wrap align-items-center justify-content-between gap-2 pt-1">
          <div class="d-flex flex-wrap align-items-center gap-3 small">
            <label class="form-check form-check-inline mb-0">
              <input v-model="yidanYikuOnly" class="form-check-input" type="checkbox" />
              <span class="form-check-label">仅看「一单一库」在库标准</span>
            </label>
            <label class="form-check form-check-inline mb-0">
              <input v-model="cmaSealOnly" class="form-check-input" type="checkbox" />
              <span class="form-check-label">仅看可盖 CMA 章</span>
            </label>
            <span v-if="catalogMonthLabel" class="badge bg-info-subtle text-info-emphasis">
              {{ catalogMonthLabel }}
            </span>
          </div>
          <div class="d-flex align-items-center gap-2">
            <select v-model="locale" aria-label="语言" class="form-select form-select-sm w-auto">
              <option v-for="loc in localeOptions" :key="loc" :value="loc">{{ loc }}</option>
            </select>
            <button type="submit" class="btn btn-sm btn-primary" :disabled="loading">
              <i class="ti ti-search me-1" aria-hidden="true"></i>搜索资质
            </button>
          </div>
        </div>
      </form>

      <!-- Legacy lookup toolbar (kept for backward compatibility) -->
      <form v-else class="row g-2 align-items-end py-3" @submit.prevent="searchFromFirstPage">
        <div v-if="status.locations.length" class="col-12 col-md-4">
          <label for="ext-qual-location-select" class="form-label small mb-1">预设实验室地点</label>
          <select
            id="ext-qual-location-select"
            v-model="locationId"
            class="form-select form-select-sm"
          >
            <option value="">请选择或下方手动输入 ID</option>
            <option v-for="loc in status.locations" :key="loc.id" :value="loc.id">
              {{ loc.label }}
            </option>
          </select>
        </div>
        <div class="col-12" :class="status.locations.length ? 'col-md-3' : 'col-md-4'">
          <label for="ext-qual-location-id" class="form-label small mb-1">地点 ID（location_id）</label>
          <input
            id="ext-qual-location-id"
            v-model="locationId"
            type="text"
            class="form-control form-control-sm"
            placeholder="输入实验室地点 UUID"
            required
          />
        </div>
        <div class="col-6 col-md-2">
          <label for="ext-qual-category" class="form-label small mb-1">资质类别</label>
          <select id="ext-qual-category" v-model="category" class="form-select form-select-sm">
            <option v-for="cat in categoryOptions" :key="cat.value" :value="cat.value">
              {{ cat.label }}
            </option>
          </select>
        </div>
        <div class="col-6 col-md-2">
          <label for="ext-qual-date" class="form-label small mb-1">业务日期</label>
          <input
            id="ext-qual-date"
            v-model="businessDate"
            type="date"
            class="form-control form-control-sm"
            required
          />
        </div>
        <div class="col-6 col-md-1">
          <label for="ext-qual-locale" class="form-label small mb-1">语言</label>
          <select id="ext-qual-locale" v-model="locale" class="form-select form-select-sm">
            <option v-for="loc in localeOptions" :key="loc" :value="loc">{{ loc }}</option>
          </select>
        </div>
        <div class="col-6 col-md-auto ms-auto d-flex gap-2">
          <button type="submit" class="btn btn-sm btn-primary" :disabled="loading">
            <i class="ti ti-search me-1" aria-hidden="true"></i>查询资质
          </button>
        </div>
      </form>
    </template>

    <div class="d-flex flex-column h-100 pb-2">
      <div class="border rounded flex-grow-1 overflow-auto">
        <div v-if="loading" class="p-4 text-body" role="status">正在检索外部资质库…</div>
        <div v-else-if="notFoundMessage" class="alert alert-warning m-3" role="status">
          {{ notFoundMessage }}
        </div>
        <div v-else-if="errorMessage" class="alert alert-danger m-3" role="alert">
          {{ errorMessage }}
          <button type="button" class="btn btn-sm btn-outline-danger ms-2" @click="runQuery">
            重试
          </button>
        </div>
        <div v-else-if="!hasSearched" class="p-5 text-center text-body">
          <template v-if="useSearchMode">
            输入标准号或参数关键词点击「搜索资质」（至少 2 个有效字符支持翻页，留空可预览第 1 页），系统将实时展示 CMA / CNAS 与一单一库盖章合规标识，仅回写您勾选的条目快照。
          </template>
          <template v-else>
            填写地点 ID、资质类别与业务日期后点击「查询资质」，仅返回当天合法生效能力（不落库私有密钥）。
          </template>
        </div>

        <!-- Commercial Search Results Table -->
        <table
          v-else-if="useSearchMode"
          class="table table-hover align-middle mb-0"
          aria-label="外部资质智能检索结果"
        >
          <thead class="table-light sticky-top">
            <tr>
              <th scope="col" style="width: 44px">选择</th>
              <th scope="col">地点 / 对象 / 参数</th>
              <th scope="col">依据标准与合规标识</th>
              <th scope="col">CMA / CNAS 限制说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in searchItems" :key="row.matchKey">
              <td>
                <input
                  type="checkbox"
                  class="form-check-input"
                  :checked="selectedSearchKeys.has(row.matchKey)"
                  :aria-label="`选择 ${row.objectName} ${row.itemName} ${row.standardCode}`"
                  @change="toggleSelectSearch(row)"
                />
              </td>
              <td>
                <div class="d-flex flex-wrap align-items-center gap-1">
                  <span class="fw-medium">{{ row.itemName }}</span>
                  <span v-if="row.objectName" class="badge bg-light text-body">{{ row.objectName }}</span>
                </div>
                <div class="small text-muted mt-1">
                  地点：{{ row.locationName || row.locationId }}
                  <span v-if="row.category"> · {{ row.category }}</span>
                </div>
              </td>
              <td>
                <div class="fw-medium small">{{ row.standardCode }}</div>
                <div v-if="row.standardName" class="small text-muted">{{ row.standardName }}</div>
                <div class="d-flex flex-wrap gap-1 mt-1">
                  <span
                    v-for="badge in row.badges"
                    :key="badge"
                    class="badge"
                    :class="badgeClass(badge)"
                  >
                    {{ badge }}
                  </span>
                </div>
                <div
                  v-if="row.hasCma && !row.cmaSealEligible"
                  class="small text-danger mt-1"
                >
                  未纳入一单一库，不可加盖 CMA 章
                  <span v-if="row.yidanYikuCatalogEditions.length">
                    （库内版本：{{ row.yidanYikuCatalogEditions.join('、') }}）
                  </span>
                </div>
              </td>
              <td class="small">
                <div v-if="row.schemes.cma" class="mb-1">
                  <span class="fw-semibold">CMA：</span>
                  <span v-if="row.schemes.cma.clausesRaw" class="text-muted">条款 {{ row.schemes.cma.clausesRaw }} · </span>
                  <span v-if="row.schemes.cma.restrictionText" class="text-warning-emphasis bg-warning-subtle px-1 rounded">
                    {{ row.schemes.cma.restrictionText }}
                  </span>
                  <span v-else class="text-muted">无特殊限制</span>
                </div>
                <div v-if="row.schemes.cnas">
                  <span class="fw-semibold">CNAS：</span>
                  <span v-if="row.schemes.cnas.clausesRaw" class="text-muted">条款 {{ row.schemes.cnas.clausesRaw }} · </span>
                  <span v-if="row.schemes.cnas.restrictionText" class="text-warning-emphasis bg-warning-subtle px-1 rounded">
                    {{ row.schemes.cnas.restrictionText }}
                  </span>
                  <span v-else class="text-muted">无特殊限制</span>
                </div>
              </td>
            </tr>
            <tr v-if="!searchItems.length">
              <td colspan="4" class="text-center text-body py-5">未检索到符合条件的有效资质记录。</td>
            </tr>
          </tbody>
        </table>

        <!-- Legacy Lookup Table -->
        <table v-else class="table table-hover align-middle mb-0" aria-label="外部资质能力查询结果">
          <thead class="table-light sticky-top">
            <tr>
              <th scope="col" style="width: 44px">选择</th>
              <th scope="col">检测对象 / 项目</th>
              <th scope="col">依据标准与生效限制条件</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.id">
              <td>
                <input
                  type="checkbox"
                  class="form-check-input"
                  :checked="selectedIds.has(item.id)"
                  :aria-label="`选择 ${item.objectName} ${item.itemName}`"
                  @change="toggleSelect(item)"
                />
              </td>
              <td>
                <div class="d-flex flex-wrap align-items-center gap-2">
                  <span class="fw-medium">{{ item.itemName }}</span>
                  <span v-if="item.objectName" class="badge bg-light text-body">{{ item.objectName }}</span>
                  <span v-if="item.onsiteAllowed" class="badge bg-info-subtle text-info">允许现场</span>
                  <span v-if="item.fallback" class="badge bg-warning-subtle text-warning-emphasis">
                    译文回退{{ item.matchedLocale ? ` (${item.matchedLocale})` : '' }}
                  </span>
                </div>
                <div v-if="item.categoryPath.length" class="small text-muted mt-1">
                  {{ item.categoryPath.join(' / ') }}
                </div>
                <div v-if="item.note" class="small text-body mt-1">{{ item.note }}</div>
              </td>
              <td>
                <div v-for="detail in item.details" :key="detail.id" class="mb-2 last:mb-0">
                  <div class="small text-muted">
                    生效日期：{{ detail.effectiveDate || '—' }}
                  </div>
                  <ul v-if="detail.standards.length" class="list-unstyled mb-1 small">
                    <li v-for="std in detail.standards" :key="std.id">
                      <span class="fw-medium">{{ std.codeRaw || std.codeNormalized }}</span>
                      <span v-if="std.name"> · {{ std.name }}</span>
                      <span v-if="std.clausesRaw" class="text-muted">（{{ std.clausesRaw }}）</span>
                    </li>
                  </ul>
                  <div
                    v-if="detail.restrictionText"
                    class="small text-warning-emphasis bg-warning-subtle px-2 py-1 rounded mt-1"
                  >
                    <strong>限制条件：</strong>{{ detail.restrictionText }}
                    <span v-if="detail.restrictionFallback" class="badge bg-warning text-dark ms-1">
                      回退原文限制
                    </span>
                  </div>
                  <div v-if="detail.note" class="small text-muted mt-1">{{ detail.note }}</div>
                </div>
              </td>
            </tr>
            <tr v-if="!items.length">
              <td colspan="3" class="text-center text-body py-5">未查询到符合条件的有效资质明细。</td>
            </tr>
          </tbody>
        </table>
      </div>

      <footer class="d-flex flex-wrap align-items-center justify-content-between gap-2 pt-3">
        <span class="small text-body">
          共 {{ total }} 项能力
          <span v-if="useSearchMode && previewOnly" class="text-muted">（无词预览仅限第 1 页）</span>
          · 已勾选 {{ selectedCount }} 项
        </span>
        <div class="d-flex align-items-center gap-2">
          <select
            v-model.number="pageSize"
            aria-label="每页条数"
            class="form-select form-select-sm w-auto"
            @change="searchFromFirstPage"
          >
            <option :value="20">20 条/页</option>
            <option :value="50">50 条/页</option>
            <option v-if="!useSearchMode" :value="100">100 条/页</option>
          </select>
          <button
            type="button"
            class="btn btn-sm btn-light"
            :disabled="loading || page <= 1"
            @click="goPage(page - 1)"
          >
            上一页
          </button>
          <span class="small">{{ page }} / {{ effectivePageCount }}</span>
          <button
            type="button"
            class="btn btn-sm btn-light"
            :disabled="loading || page >= effectivePageCount || (useSearchMode && previewOnly)"
            @click="goPage(page + 1)"
          >
            下一页
          </button>
        </div>
      </footer>
    </div>

    <template #footer>
      <span class="me-auto small text-body" role="status">
        选中项的标准号、合规标识及限制条件快照将写入样品信息（不缓存整库）
      </span>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :disabled="!selectedCount" @click="applySelection">
        应用到样品（{{ selectedCount }}）
      </el-button>
    </template>
  </BootstrapModal>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import BootstrapModal from '../../components/common/BootstrapModal.vue'
import { ApiError } from '../services/http'
import {
  fetchQualificationFacets,
  fetchQualificationLookup,
  fetchQualificationSearch,
  type QualificationFacets,
  type QualificationItem,
  type QualificationLocationOption,
  type QualificationSearchItem,
  type QualificationStatus,
} from '../services/qualificationLookup'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    status: QualificationStatus
    defaultDate?: string
  }>(),
  { defaultDate: '' },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  apply: [items: QualificationItem[]]
}>()

const DEFAULT_CATEGORIES = [
  { value: 'cnas-testing', label: 'CNAS 检测能力' },
  { value: 'cnas-inspection', label: 'CNAS 检验能力' },
  { value: 'cnas-calibration', label: 'CNAS 校准能力' },
  { value: 'cma-testing', label: 'CMA 资质认定检测能力' },
]

const useSearchMode = computed(() => Boolean(props.status.supportsSearch))
const categoryOptions = computed(() =>
  props.status.categories.length ? props.status.categories : DEFAULT_CATEGORIES,
)
const localeOptions = computed(() =>
  props.status.locales.length ? props.status.locales : ['zh-CN', 'en'],
)

const facets = ref<QualificationFacets | null>(null)
const effectiveLocations = computed<QualificationLocationOption[]>(() =>
  facets.value?.locations.length ? facets.value.locations : props.status.locations,
)
const catalogMonthLabel = computed(() => {
  const cat = facets.value?.activeCatalog
  if (!cat) return ''
  return cat.configured && cat.catalogMonth
    ? `一单一库清单：${cat.catalogMonth}（${cat.entryCount} 条）`
    : '一单一库清单：未配置（CMA 默认按非一单一库拦截）'
})

const searchQuery = ref('')
const searchMode = ref<'all' | 'standard' | 'parameter'>('all')
const schemeFilter = ref('all')
const yidanYikuOnly = ref(false)
const cmaSealOnly = ref(false)
const previewOnly = ref(false)
const maxPage = ref(5)

const locationId = ref('')
const category = ref('cnas-testing')
const businessDate = ref('')
const locale = ref('zh-CN')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const items = ref<QualificationItem[]>([])
const searchItems = ref<QualificationSearchItem[]>([])
const loading = ref(false)
const hasSearched = ref(false)
const errorMessage = ref('')
const notFoundMessage = ref('')
const selectedMap = ref<Map<string, QualificationItem>>(new Map())
const selectedSearchMap = ref<Map<string, QualificationSearchItem>>(new Map())

const selectedIds = computed(() => new Set(selectedMap.value.keys()))
const selectedSearchKeys = computed(() => new Set(selectedSearchMap.value.keys()))
const selectedCount = computed(() => (useSearchMode.value ? selectedSearchMap.value.size : selectedMap.value.size))
const effectivePageCount = computed(() => {
  const raw = Math.max(1, Math.ceil(total.value / pageSize.value))
  return useSearchMode.value ? Math.min(raw, maxPage.value) : raw
})

let activeController: AbortController | undefined

function todayIso(): string {
  return new Date().toISOString().slice(0, 10)
}

function badgeClass(badge: string): string {
  if (badge === '一单一库') return 'bg-success-subtle text-success-emphasis'
  if (badge === '非一单一库') return 'bg-danger-subtle text-danger-emphasis'
  if (badge === '标准版本不符') return 'bg-warning-subtle text-warning-emphasis'
  if (badge === 'CMA资质') return 'bg-primary-subtle text-primary-emphasis'
  if (badge === 'CNAS资质') return 'bg-info-subtle text-info-emphasis'
  return 'bg-light text-body'
}

async function loadFacetsIfNeeded() {
  if (!useSearchMode.value) return
  try {
    facets.value = await fetchQualificationFacets(businessDate.value)
  } catch {
    // Non-fatal: fallback to status.locations if facets is temporarily unreachable.
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      if (!businessDate.value) {
        businessDate.value = (props.defaultDate || '').slice(0, 10) || todayIso()
      }
      if (!useSearchMode.value) {
        pageSize.value = 50
        if (!locationId.value && props.status.locations.length) {
          locationId.value = props.status.locations[0]!.id
        }
        if (!categoryOptions.value.some((c) => c.value === category.value)) {
          category.value = categoryOptions.value[0]?.value || 'cnas-testing'
        }
      } else {
        pageSize.value = 20
        void loadFacetsIfNeeded()
      }
      selectedMap.value = new Map()
      selectedSearchMap.value = new Map()
    } else {
      activeController?.abort()
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => activeController?.abort())

async function runQuery() {
  const dt = businessDate.value.trim()
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dt)) {
    errorMessage.value = '请选择有效的业务日期（YYYY-MM-DD）'
    return
  }

  if (useSearchMode.value) {
    const cleanQ = searchQuery.value.trim()
    const effLen = cleanQ.replace(/\s+/g, '').length
    if (effLen === 1) {
      errorMessage.value = '搜索词须至少包含 2 个有效字符（不含空格），或留空查看第 1 页预览'
      return
    }
    activeController?.abort()
    const controller = new AbortController()
    activeController = controller
    loading.value = true
    hasSearched.value = true
    errorMessage.value = ''
    notFoundMessage.value = ''
    try {
      const res = await fetchQualificationSearch(
        {
          query: cleanQ,
          mode: searchMode.value,
          locationId: locationId.value.trim() || undefined,
          asOf: dt,
          scheme: schemeFilter.value,
          yidanYikuOnly: yidanYikuOnly.value,
          cmaSealOnly: cmaSealOnly.value,
          locale: locale.value,
          page: page.value,
          pageSize: effLen === 0 ? Math.min(pageSize.value, 20) : pageSize.value,
        },
        controller.signal,
      )
      if (controller !== activeController) return
      searchItems.value = res.items
      total.value = res.total
      page.value = res.page
      previewOnly.value = res.previewOnly
      maxPage.value = res.maxPage
    } catch (err) {
      if (controller !== activeController || controller.signal.aborted) return
      searchItems.value = []
      total.value = 0
      errorMessage.value = err instanceof Error ? err.message : '检索外部资质库失败'
    } finally {
      if (controller === activeController) loading.value = false
    }
    return
  }

  const loc = locationId.value.trim()
  if (!loc) {
    errorMessage.value = '请先选择或输入实验室地点 ID'
    return
  }
  activeController?.abort()
  const controller = new AbortController()
  activeController = controller
  loading.value = true
  hasSearched.value = true
  errorMessage.value = ''
  notFoundMessage.value = ''
  try {
    const res = await fetchQualificationLookup(
      {
        locationId: loc,
        category: category.value,
        date: dt,
        locale: locale.value,
        page: page.value,
        pageSize: pageSize.value,
      },
      controller.signal,
    )
    if (controller !== activeController) return
    items.value = res.items
    total.value = res.total
    page.value = res.page
  } catch (err) {
    if (controller !== activeController || controller.signal.aborted) return
    items.value = []
    total.value = 0
    if (err instanceof ApiError && err.status === 404) {
      notFoundMessage.value = err.message || '该地点在所选业务日期无有效已发布资质'
    } else {
      errorMessage.value = err instanceof Error ? err.message : '查询外部资质库失败'
    }
  } finally {
    if (controller === activeController) loading.value = false
  }
}

function searchFromFirstPage() {
  page.value = 1
  void runQuery()
}

function goPage(nextPage: number) {
  page.value = nextPage
  void runQuery()
}

function toggleSelect(item: QualificationItem) {
  const next = new Map(selectedMap.value)
  if (next.has(item.id)) next.delete(item.id)
  else next.set(item.id, item)
  selectedMap.value = next
}

function toggleSelectSearch(row: QualificationSearchItem) {
  const next = new Map(selectedSearchMap.value)
  if (next.has(row.matchKey)) next.delete(row.matchKey)
  else next.set(row.matchKey, row)
  selectedSearchMap.value = next
}

function searchItemToQualificationItem(row: QualificationSearchItem): QualificationItem {
  const details = []
  for (const [label, slot] of [
    ['CMA', row.schemes.cma],
    ['CNAS', row.schemes.cnas],
  ] as const) {
    if (!slot) continue
    details.push({
      id: slot.detailId || `${row.matchKey}:${label}`,
      effectiveDate: slot.detailEffectiveDate || slot.effectiveDate,
      restrictionText: slot.restrictionText ? `[${label}] ${slot.restrictionText}` : '',
      note: slot.note,
      restrictionFallback: slot.restrictionFallback,
      standards: [
        {
          id: `${slot.detailId || row.matchKey}:std`,
          raw: row.standardCode,
          name: row.standardName,
          codeRaw: row.standardCode,
          codeNormalized: row.codeNormalized,
          editionText: slot.editionText,
          clausesRaw: slot.clausesRaw,
        },
      ],
      calibrationSegments: [],
    })
  }
  return {
    id: row.matchKey,
    lockToken: null,
    objectNo: '',
    itemNo: '',
    onsiteAllowed: Boolean(row.schemes.cma?.onsiteAllowed || row.schemes.cnas?.onsiteAllowed),
    objectName: row.objectName,
    itemName: row.itemName,
    note: row.badges.length ? `资质标签：${row.badges.join(' / ')}` : '',
    category: row.category,
    categoryPath: row.categoryPath,
    locale: row.locale,
    matchedLocale: null,
    requestedLocale: row.requestedLocale,
    fallback: row.fallback,
    availableLocales: [row.locale],
    details,
    complianceSnapshot: {
      locationId: row.locationId,
      locationName: row.locationName,
      standardCode: row.standardCode,
      codeNormalized: row.codeNormalized,
      standardName: row.standardName,
      hasCma: row.hasCma,
      hasCnas: row.hasCnas,
      inYidanYiku: row.inYidanYiku,
      yidanYikuVersionMismatch: row.yidanYikuVersionMismatch,
      yidanYikuCatalogMonth: row.yidanYikuCatalogMonth,
      cmaSealEligible: row.cmaSealEligible,
      cnasSealEligible: row.cnasSealEligible,
      badges: row.badges,
    },
  }
}

function applySelection() {
  if (useSearchMode.value) {
    if (!selectedSearchMap.value.size) return
    const converted = [...selectedSearchMap.value.values()].map(searchItemToQualificationItem)
    emit('apply', converted)
    emit('update:modelValue', false)
    return
  }
  if (!selectedMap.value.size) return
  emit('apply', [...selectedMap.value.values()])
  emit('update:modelValue', false)
}
</script>
