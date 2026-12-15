import { request } from './http'

export interface QualificationCategoryOption {
  value: string
  label: string
}

export interface QualificationLocationOption {
  id: string
  label: string
  address?: string
  activeCategories?: string[]
  hasCma?: boolean
  hasCnas?: boolean
}

export interface QualificationStatus {
  enabled: boolean
  supportsSearch?: boolean
  categories: QualificationCategoryOption[]
  locales: string[]
  locations: QualificationLocationOption[]
  timeoutSeconds: number
}

export interface QualificationStandard {
  id: string
  raw: string
  name: string
  codeRaw: string
  codeNormalized: string
  editionText: string
  clausesRaw: string
}

export interface QualificationDetail {
  id: string
  effectiveDate: string
  restrictionText: string
  note: string
  restrictionFallback: boolean
  standards: QualificationStandard[]
  calibrationSegments: unknown[]
}

export interface QualificationItem {
  id: string
  lockToken: unknown
  objectNo: string
  itemNo: string
  onsiteAllowed: boolean
  objectName: string
  itemName: string
  note: string
  category: string
  categoryPath: string[]
  locale: string
  matchedLocale: string | null
  requestedLocale: string
  fallback: boolean
  availableLocales: string[]
  details: QualificationDetail[]
  /** Optional commercial compliance snapshot populated when selected from `/api/integrations/qualification/search`. */
  complianceSnapshot?: {
    locationId: string
    locationName: string
    standardCode: string
    codeNormalized: string
    standardName: string
    hasCma: boolean
    hasCnas: boolean
    inYidanYiku: boolean
    yidanYikuVersionMismatch: boolean
    yidanYikuCatalogMonth: string | null
    cmaSealEligible: boolean
    cnasSealEligible: boolean
    badges: string[]
  }
}

export interface QualificationLookupParams {
  locationId: string
  category: string
  date: string
  locale?: string
  page?: number
  pageSize?: number
}

export interface QualificationLookupResponse {
  libraryId: string
  page: number
  pageSize: number
  total: number
  items: QualificationItem[]
}

export interface QualificationFacets {
  asOf: string
  locations: QualificationLocationOption[]
  categories: string[]
  supportedSchemes: string[]
  activeCatalog: {
    configured: boolean
    id: string | null
    catalogMonth: string | null
    effectiveDate: string | null
    entryCount: number
  }
  searchRules: {
    minEffectiveQueryChars: number
    emptyPreviewMaxPageSize: number
    maxPage: number
    maxPageSize: number
  }
}

export interface QualificationSchemeSlot {
  active: boolean
  qualificationCategory: string
  certificateNumber: string
  libraryId: string
  capabilityId: string
  detailId: string
  effectiveDate: string
  expiryDate: string
  detailEffectiveDate: string | null
  clausesRaw: string
  editionText: string
  restrictionText: string
  restrictionFallback: boolean
  note: string
  onsiteAllowed: boolean
}

export interface QualificationSearchItem {
  matchKey: string
  locationId: string
  locationName: string
  objectName: string
  itemName: string
  category: string
  categoryPath: string[]
  standardCode: string
  codeNormalized: string
  standardName: string
  locale: string
  requestedLocale: string
  fallback: boolean
  hasCma: boolean
  hasCnas: boolean
  inYidanYiku: boolean
  yidanYikuVersionMismatch: boolean
  yidanYikuCatalogMonth: string | null
  yidanYikuCatalogEditions: string[]
  cmaSealEligible: boolean
  cnasSealEligible: boolean
  badges: string[]
  hasRestriction: boolean
  schemes: {
    cma: QualificationSchemeSlot | null
    cnas: QualificationSchemeSlot | null
  }
}

export interface QualificationSearchParams {
  query?: string
  mode?: 'all' | 'standard' | 'parameter'
  locationId?: string
  asOf?: string
  scheme?: string
  yidanYikuOnly?: boolean
  cmaSealOnly?: boolean
  locale?: string
  page?: number
  pageSize?: number
}

export interface QualificationSearchResponse {
  asOf: string
  query: string
  mode: string
  previewOnly: boolean
  page: number
  pageSize: number
  maxPage: number
  total: number
  hasMore: boolean
  catalogMeta: {
    configured: boolean
    catalogMonth: string | null
    effectiveDate: string | null
  }
  items: QualificationSearchItem[]
}

export interface QualificationVerifyItemInput {
  locationId: string
  standardCode: string
  objectName: string
  itemName: string
  requireCmaSeal?: boolean
  requireCnasSeal?: boolean
}

export interface QualificationVerifyResult {
  index: number
  locationId: string
  locationName: string
  standardCode: string
  codeNormalized: string
  standardName: string
  objectName: string
  itemName: string
  matched: boolean
  passed: boolean
  hasCma: boolean
  hasCnas: boolean
  inYidanYiku: boolean
  yidanYikuVersionMismatch: boolean
  yidanYikuCatalogEditions: string[]
  cmaSealEligible: boolean
  cnasSealEligible: boolean
  badges: string[]
  reasons: string[]
  warnings: string[]
  schemes: {
    cma: QualificationSchemeSlot | null
    cnas: QualificationSchemeSlot | null
  }
}

export interface QualificationVerifyResponse {
  asOf: string
  catalogMeta: {
    configured: boolean
    catalogMonth: string | null
    effectiveDate: string | null
  }
  allPassed: boolean
  results: QualificationVerifyResult[]
}

export function fetchQualificationStatus(signal?: AbortSignal): Promise<QualificationStatus> {
  return request<QualificationStatus>('/api/integrations/qualification/status', { signal })
}

export function fetchQualificationFacets(asOf?: string, signal?: AbortSignal): Promise<QualificationFacets> {
  const qs = asOf && asOf.trim() ? `?as_of=${encodeURIComponent(asOf.trim())}` : ''
  return request<QualificationFacets>(`/api/integrations/qualification/facets${qs}`, { signal })
}

export function fetchQualificationSearch(
  params: QualificationSearchParams,
  signal?: AbortSignal,
): Promise<QualificationSearchResponse> {
  const query = new URLSearchParams()
  if (params.query) query.set('q', params.query.trim())
  if (params.mode) query.set('mode', params.mode)
  if (params.locationId) query.set('location_id', params.locationId.trim())
  if (params.asOf) query.set('as_of', params.asOf.trim())
  if (params.scheme) query.set('scheme', params.scheme)
  if (params.yidanYikuOnly) query.set('yidan_yiku_only', '1')
  if (params.cmaSealOnly) query.set('cma_seal_only', '1')
  if (params.locale) query.set('locale', params.locale.trim())
  query.set('page', String(params.page ?? 1))
  query.set('page_size', String(params.pageSize ?? 20))
  return request<QualificationSearchResponse>(
    `/api/integrations/qualification/search?${query.toString()}`,
    { signal },
  )
}

export function verifyExternalQualifications(
  payload: { asOf?: string; locale?: string; items: QualificationVerifyItemInput[] },
  signal?: AbortSignal,
): Promise<QualificationVerifyResponse> {
  return request<QualificationVerifyResponse>('/api/integrations/qualification/verify', {
    method: 'POST',
    body: JSON.stringify(payload),
    signal,
  })
}

export function fetchQualificationLookup(
  params: QualificationLookupParams,
  signal?: AbortSignal,
): Promise<QualificationLookupResponse> {
  const query = new URLSearchParams({
    location_id: params.locationId.trim(),
    category: params.category.trim(),
    date: params.date.trim(),
    locale: (params.locale || 'zh-CN').trim(),
    page: String(params.page ?? 1),
    page_size: String(params.pageSize ?? 50),
  })
  return request<QualificationLookupResponse>(
    `/api/integrations/qualification/lookup?${query.toString()}`,
    { signal },
  )
}
