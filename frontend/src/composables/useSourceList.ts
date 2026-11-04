import { computed, onScopeDispose, ref, shallowRef } from 'vue'
import { getSourceList } from '../api/sources'
import type { SourceListResponse } from '../types/source'
import { toApiError, type ApiError } from '../utils/errors'

/** One server page at a time; the last successful page survives refresh failures. */
export function useSourceList() {
  const result = shallowRef<SourceListResponse | null>(null)
  const loading = ref(false)
  const error = shallowRef<ApiError | null>(null)
  const page = computed(() => result.value?.page ?? 1)
  const totalPages = computed(() => Math.max(1, Math.ceil((result.value?.total ?? 0) / (result.value?.page_size ?? 20))))
  let controller: AbortController | undefined
  let disposed = false

  async function load(targetPage = page.value) {
    if (disposed) return
    controller?.abort()
    const current = new AbortController()
    controller = current
    loading.value = true
    error.value = null
    try {
      let response = await getSourceList({ page: targetPage, page_size: 20 }, { signal: current.signal })
      if (disposed || current.signal.aborted) return
      // Records may change between page requests; recover an out-of-range page once.
      const lastPage = Math.max(1, Math.ceil(response.total / response.page_size))
      if (response.page > lastPage) {
        response = await getSourceList({ page: lastPage, page_size: 20 }, { signal: current.signal })
      }
      if (!disposed && !current.signal.aborted) result.value = response
    } catch (cause) {
      const apiError = toApiError(cause)
      if (!disposed && !current.signal.aborted && apiError.kind !== 'cancelled') error.value = apiError
    } finally {
      if (controller === current) {
        loading.value = false
        controller = undefined
      }
    }
  }

  onScopeDispose(() => { disposed = true; controller?.abort() })
  void load()
  return { result, loading, error, page, totalPages, load }
}
