import { request } from './http'

export interface IntegrationToggle {
  enabled: boolean
}

export interface PdfConverterStatus {
  engine: string
  ready: boolean
}

export interface IntegrationsStatus {
  qualificationLookup: IntegrationToggle
  templateService: IntegrationToggle
  complianceGuard: IntegrationToggle
  analyticsService: IntegrationToggle
  defaultCenterPrefix: string
  pdfConverter?: PdfConverterStatus
}

interface RawIntegrationsStatus {
  qualification?: { enabled?: boolean }
  qualificationLookup?: { enabled?: boolean }
  template?: { enabled?: boolean }
  templateService?: { enabled?: boolean }
  compliance?: { enabled?: boolean }
  complianceGuard?: { enabled?: boolean }
  analytics?: { enabled?: boolean }
  analyticsService?: { enabled?: boolean }
  lab?: { defaultCenterPrefix?: string }
  pdfConverter?: { engine?: string; ready?: boolean }
}

const CACHE_TTL_MS = 30_000
let cachedStatus: { value: IntegrationsStatus; fetchedAt: number } | null = null
let inflightStatus: Promise<IntegrationsStatus> | null = null

export function defaultIntegrationsStatus(): IntegrationsStatus {
  return {
    qualificationLookup: { enabled: false },
    templateService: { enabled: false },
    complianceGuard: { enabled: false },
    analyticsService: { enabled: false },
    defaultCenterPrefix: 'LAB',
    pdfConverter: { engine: 'unconfigured', ready: false },
  }
}

export function resetIntegrationsStatusCache() {
  cachedStatus = null
  inflightStatus = null
}

function normalizeStatus(raw: RawIntegrationsStatus | null | undefined): IntegrationsStatus {
  const defaults = defaultIntegrationsStatus()
  if (!raw || typeof raw !== 'object') return defaults
  const rawPrefix = String(raw.lab?.defaultCenterPrefix || 'LAB').trim().toUpperCase()
  return {
    qualificationLookup: {
      enabled: Boolean(raw.qualificationLookup?.enabled ?? raw.qualification?.enabled),
    },
    templateService: {
      enabled: Boolean(raw.templateService?.enabled ?? raw.template?.enabled),
    },
    complianceGuard: {
      enabled: Boolean(raw.complianceGuard?.enabled ?? raw.compliance?.enabled),
    },
    analyticsService: {
      enabled: Boolean(raw.analyticsService?.enabled ?? raw.analytics?.enabled),
    },
    defaultCenterPrefix: rawPrefix || 'LAB',
    pdfConverter: raw.pdfConverter
      ? {
          engine: String(raw.pdfConverter.engine || 'unconfigured'),
          ready: Boolean(raw.pdfConverter.ready),
        }
      : defaults.pdfConverter,
  }
}

export async function fetchIntegrationsStatus(forceRefresh = false): Promise<IntegrationsStatus> {
  if (!forceRefresh && cachedStatus && Date.now() - cachedStatus.fetchedAt < CACHE_TTL_MS) {
    return cachedStatus.value
  }
  if (!forceRefresh && inflightStatus) {
    return inflightStatus
  }
  const pending = request<RawIntegrationsStatus>('/api/integrations/status')
    .then((raw) => {
      const normalized = normalizeStatus(raw)
      cachedStatus = { value: normalized, fetchedAt: Date.now() }
      return normalized
    })
    .catch(() => defaultIntegrationsStatus())
    .finally(() => {
      if (inflightStatus === pending) inflightStatus = null
    })
  inflightStatus = pending
  return pending
}
