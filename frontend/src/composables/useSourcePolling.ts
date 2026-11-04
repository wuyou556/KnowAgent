import { onBeforeUnmount, onMounted, ref } from 'vue'
import { getSourceStatus } from '../api/sources'
import { createSourcePoller } from '../features/sources/sourcePoller'
import type { SourceStatusResponse } from '../types/source'
import type { PollingState } from '../types/request'
import type { ApiError } from '../utils/errors'

export function useSourcePolling(sourceId: string) {
  const status = ref<SourceStatusResponse | null>(null)
  const state = ref<PollingState>('idle')
  const error = ref<ApiError | null>(null)
  const poller = createSourcePoller({
    fetchStatus: (signal) => getSourceStatus(sourceId, { signal }),
    onStatus: (value) => { status.value = value },
    onState: (value) => { state.value = value },
    onError: (value) => { error.value = value },
  })
  function synchronize() {
    if (document.hidden || !navigator.onLine) poller.pause()
    else poller.resume()
  }
  function retry() {
    if (!document.hidden && navigator.onLine) poller.retry()
    else poller.pause()
  }
  onMounted(() => {
    document.addEventListener('visibilitychange', synchronize)
    window.addEventListener('online', synchronize)
    window.addEventListener('offline', synchronize)
    synchronize()
  })
  onBeforeUnmount(() => {
    poller.dispose()
    document.removeEventListener('visibilitychange', synchronize)
    window.removeEventListener('online', synchronize)
    window.removeEventListener('offline', synchronize)
  })
  // AppShell keys RouterView by route.path: a changed source ID creates a fresh scope.
  return { status, state, error, retry }
}
