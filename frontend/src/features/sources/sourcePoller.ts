import type { SourceStatusResponse } from '../../types/source'
import type { PollingState } from '../../types/request'
import { toApiError, type ApiError } from '../../utils/errors'

export function isParsing(status: string): boolean {
  return status === 'pending' || status === 'parsing'
}

export interface SourcePollerOptions {
  fetchStatus: (signal: AbortSignal) => Promise<SourceStatusResponse>
  onStatus: (status: SourceStatusResponse) => void
  onError: (error: ApiError | null) => void
  onState: (state: PollingState) => void
}

/** One in-flight read at a time, including while an aborted request is settling. */
export function createSourcePoller(options: SourcePollerOptions) {
  let enabled = false
  let disposed = false
  let generation = 0
  let active: AbortController | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  let queued = false
  let latest: SourceStatusResponse | null = null
  let failures = 0
  const backoff = [5_000, 10_000, 20_000, 30_000]

  function clearTimer() {
    if (timer !== undefined) clearTimeout(timer)
    timer = undefined
  }

  function schedule(delay: number) {
    clearTimer()
    if (!enabled || disposed) return
    options.onState('polling')
    timer = setTimeout(() => void read(), delay)
  }

  async function read() {
    clearTimer()
    if (disposed || !enabled) return
    if (active) { queued = true; return }
    queued = false
    const requestGeneration = generation
    const controller = new AbortController()
    active = controller
    options.onState('loading')
    try {
      const result = await options.fetchStatus(controller.signal)
      if (disposed || requestGeneration !== generation || !enabled) return
      latest = result
      failures = 0
      options.onError(null)
      options.onStatus(result)
      if (isParsing(result.parse_status)) schedule(3_000)
      else { enabled = false; queued = false; options.onState('stopped') }
    } catch (cause) {
      if (disposed || requestGeneration !== generation || !enabled) return
      const error = toApiError(cause)
      if (error.kind === 'cancelled') { enabled = false; options.onState('paused'); return }
      options.onError(error)
      const transient = error.kind === 'network' || error.kind === 'timeout' || (error.status ?? 0) >= 500
      if (transient && failures < backoff.length) schedule(backoff[failures++]!)
      else { enabled = false; options.onState('error') }
    } finally {
      if (active === controller) active = undefined
      if (queued && enabled && !disposed) { queued = false; void read() }
    }
  }

  function pause() {
    generation += 1
    enabled = false
    queued = false
    clearTimer()
    active?.abort()
    if (!disposed) options.onState('paused')
  }

  function resume(force = false) {
    if (disposed) return
    if (!force && latest && !isParsing(latest.parse_status)) { options.onState('stopped'); return }
    enabled = true
    failures = 0
    options.onError(null)
    void read()
  }

  function dispose() {
    pause()
    disposed = true
  }

  return { pause, resume, retry: () => resume(true), dispose }
}
