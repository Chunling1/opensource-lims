<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import WorkspaceLayout from './components/layout/WorkspaceLayout.vue'
import ErrorBoundary from './components/common/ErrorBoundary.vue'
import ErrorPage from './components/common/ErrorPage.vue'
import { fatalError, failApplication, navigationError, failedDestination } from './stores/errorState'
import { refreshIdentity } from './stores/session'
import { profile } from './services/platform/auth'
import { normalizeError } from './services/common/errors'
import { router } from './router/index'
import { useThemeStore } from './stores/theme/index'

const startupPreloader = useThemeStore().settings.preloader === 'enable'
const documentLoading = ref(document.readyState !== 'complete')
function documentLoaded() { documentLoading.value = false }
const ready = ref(false), busy = ref(false), route = useRoute()
const routeLoading = ref(false)
const routeSlowHint = ref(false)
let slowTimer: ReturnType<typeof setTimeout> | undefined
let stopBeforeEach: (() => void) | undefined
let stopAfterEach: (() => void) | undefined
let stopOnError: (() => void) | undefined

function beginRouteLoading() {
  routeLoading.value = true
  clearTimeout(slowTimer)
  slowTimer = setTimeout(() => {
    if (routeLoading.value) routeSlowHint.value = true
  }, 180)
}

function endRouteLoading() {
  clearTimeout(slowTimer)
  routeLoading.value = false
  routeSlowHint.value = false
}

async function initialize() {
  if (busy.value) return
  busy.value = true
  try {
    if (!profile.value) {
      await refreshIdentity(true, !ready.value && !fatalError.value)
    }
    if (failedDestination.value) await router.replace(failedDestination.value)
    await router.isReady()
    fatalError.value = undefined
    ready.value = true
  } catch (e) {
    const error = normalizeError(navigationError.value || e)
    if (error.code === 'UNAUTHORIZED') {
      await router.replace('/identity')
      navigationError.value = error
      ready.value = true
      fatalError.value = undefined
    } else {
      failApplication(error)
    }
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  if (document.readyState === 'complete') documentLoaded()
  else window.addEventListener('load', documentLoaded, { once: true })
  stopBeforeEach = router.beforeEach(() => { beginRouteLoading() })
  stopAfterEach = router.afterEach(() => { endRouteLoading() })
  stopOnError = router.onError(() => { endRouteLoading() })
  void initialize()
})
onBeforeUnmount(() => {
  window.removeEventListener('load', documentLoaded)
  clearTimeout(slowTimer)
  stopBeforeEach?.()
  stopAfterEach?.()
  stopOnError?.()
})
</script>

<template>
  <div v-if="routeLoading" class="position-fixed top-0 start-0 w-100" style="height: 3px; z-index: 2050; background: linear-gradient(90deg, #206bc4 0%, #4299e1 50%, #206bc4 100%);" role="progressbar" aria-label="页面切换中"></div>
  <div v-if="routeSlowHint" class="position-fixed top-0 start-50 translate-middle-x mt-2 px-3 py-1 rounded-pill bg-dark text-white small shadow-sm d-flex align-items-center gap-2" style="z-index: 2051; opacity: 0.92;" role="status" aria-live="polite">
    <span class="spinner-border spinner-border-sm" aria-hidden="true"></span>
    <span>正在加载模块，请稍候…</span>
  </div>
  <div v-if="documentLoading && startupPreloader && !fatalError" id="preloader" role="status" aria-label="正在加载工作空间">
    <div id="status"><div class="spinner-border text-primary" aria-hidden="true"></div></div>
  </div>
  <ErrorPage v-if="fatalError" :error="fatalError" standalone retry :busy="busy" @retry="initialize" />
  <ErrorBoundary v-else-if="ready" standalone>
    <RouterView v-if="route.meta.layout === 'standalone'" />
    <WorkspaceLayout v-else />
  </ErrorBoundary>
</template>
