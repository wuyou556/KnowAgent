import { computed, ref } from 'vue'
import { confirmSource, getSourceResult, getSourceStatus, rejectSource } from '../../api/sources'
import type { EditableDraft } from '../../types/draft'
import type { SourceDetailResponse } from '../../types/source'
import { ApiError, toApiError } from '../../utils/errors'
import { adaptParsedResult, DraftValidationError, toConfirmRequest } from './draftAdapter'
import { validateDraftFields } from './draftValidation'

export interface DraftApi {
  getResult: typeof getSourceResult
  getStatus: typeof getSourceStatus
  confirm: typeof confirmSource
  reject: typeof rejectSource
}

const defaultApi: DraftApi = {
  getResult: getSourceResult,
  getStatus: getSourceStatus,
  confirm: confirmSource,
  reject: rejectSource,
}

/** Page-scoped state; reads never replace an existing editable draft. */
export function createDraftSession(sourceId: string, api: DraftApi = defaultApi) {
  const result = ref<SourceDetailResponse | null>(null)
  const draft = ref<EditableDraft | null>(null)
  const loading = ref(false)
  const busy = ref(false)
  const checking = ref(false)
  const loadError = ref<ApiError | null>(null)
  const submitError = ref<ApiError | null>(null)
  const statusError = ref<ApiError | null>(null)
  const needsStatusCheck = ref(false)
  const completed = ref(false)
  const baseline = ref('')
  let readController: AbortController | undefined
  let writeController: AbortController | undefined
  let disposed = false

  const dirty = computed(() => {
    if (!draft.value) return false
    return JSON.stringify(toConfirmRequest(draft.value)) !== baseline.value
  })
  const canWrite = computed(() => !disposed && !loading.value && !busy.value && !checking.value
    && !needsStatusCheck.value && !completed.value && result.value?.parse_status === 'awaiting_confirm')

  async function load() {
    if (disposed || busy.value || checking.value) return
    readController?.abort()
    const controller = new AbortController()
    readController = controller
    loading.value = true
    loadError.value = null
    try {
      const response = await api.getResult(sourceId, { signal: controller.signal })
      if (disposed || controller.signal.aborted) return
      result.value = response
      needsStatusCheck.value = false
      statusError.value = null
      if (!draft.value && response.parse_status === 'awaiting_confirm') {
        draft.value = adaptParsedResult(response.parsed_result)
        if (draft.value) baseline.value = JSON.stringify(toConfirmRequest(draft.value))
      }
    } catch (cause) {
      if (disposed || controller.signal.aborted) return
      loadError.value = cause instanceof DraftValidationError
        ? new ApiError({ kind: 'invalid_response', code: cause.code, message: `解析草稿结构无效：${cause.message}` })
        : toApiError(cause)
    } finally {
      if (readController === controller) {
        readController = undefined
        loading.value = false
      }
    }
  }

  async function checkStatus() {
    if (disposed || loading.value || busy.value || checking.value) return
    const controller = new AbortController()
    readController?.abort()
    readController = controller
    checking.value = true
    statusError.value = null
    try {
      const response = await api.getStatus(sourceId, { signal: controller.signal })
      if (disposed || controller.signal.aborted) return
      if (result.value) result.value = { ...result.value, ...response }
      needsStatusCheck.value = false
    } catch (cause) {
      if (disposed || controller.signal.aborted) return
      statusError.value = toApiError(cause)
      // A failed reconciliation must keep the write locked for every error kind.
      needsStatusCheck.value = true
    } finally {
      if (readController === controller) {
        readController = undefined
        checking.value = false
      }
    }
  }

  async function submit(action: 'confirm' | 'reject'): Promise<boolean> {
    if (!canWrite.value) return false
    if (action === 'confirm' && (!draft.value || Object.keys(validateDraftFields(draft.value)).length > 0)) return false
    const payload = action === 'confirm' ? toConfirmRequest(draft.value!) : undefined
    const controller = new AbortController()
    writeController = controller
    busy.value = true
    submitError.value = null
    statusError.value = null
    try {
      const response = action === 'confirm'
        ? await api.confirm(sourceId, payload!, { signal: controller.signal })
        : await api.reject(sourceId, { signal: controller.signal })
      if (disposed) return false
      result.value = { ...result.value!, ...response }
      const expected = action === 'confirm' ? 'confirmed' : 'rejected'
      if (response.parse_status !== expected) {
        throw new ApiError({ kind: 'invalid_response', message: '服务端返回的操作结果与预期不同，请查询当前状态。' })
      }
      completed.value = true
      needsStatusCheck.value = false
      baseline.value = draft.value ? JSON.stringify(toConfirmRequest(draft.value)) : ''
      return true
    } catch (cause) {
      if (disposed) return false
      const error = toApiError(cause)
      submitError.value = error.kind === 'cancelled'
        ? new ApiError({ kind: 'cancelled', message: '已停止等待提交结果；服务端可能已经完成操作。' })
        : error
      // A write is never retried blindly. Reconcile with the server first.
      needsStatusCheck.value = true
      return false
    } finally {
      if (writeController === controller) {
        writeController = undefined
        busy.value = false
      }
    }
  }

  function dispose() {
    disposed = true
    readController?.abort()
    writeController?.abort()
  }

  return {
    result,
    draft,
    loading,
    busy,
    checking,
    loadError,
    submitError,
    statusError,
    needsStatusCheck,
    completed,
    dirty,
    canWrite,
    load,
    checkStatus,
    submit,
    dispose,
  }
}
