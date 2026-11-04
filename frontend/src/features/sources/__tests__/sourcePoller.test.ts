import { describe, expect, it, vi } from 'vitest'
import { createSourcePoller, isParsing } from '../sourcePoller'
import type { SourceStatusResponse } from '../../../types/source'
import { ApiError } from '../../../utils/errors'

const status = (parse_status: string): SourceStatusResponse => ({ source_id: 'source-1', parse_status, retry_count: 0, parse_error: null })
const flush = async () => { await Promise.resolve(); await Promise.resolve() }

describe('source poller', () => {
  it('polls pending/parsing only after the previous request completes', async () => {
    vi.useFakeTimers()
    let resolve: ((value: SourceStatusResponse) => void) | undefined
    const fetchStatus = vi.fn(() => new Promise<SourceStatusResponse>((resolvePromise) => { resolve = resolvePromise }))
    const poller = createSourcePoller({ fetchStatus, onStatus: () => {}, onError: () => {}, onState: () => {} })
    poller.resume()
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    resolve?.(status('pending'))
    await flush()
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(2_999)
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(fetchStatus).toHaveBeenCalledTimes(2)
    poller.dispose()
    vi.useRealTimers()
  })

  it.each(['confirmed', 'rejected', 'failed', 'unknown'])('stops after terminal/unknown status: %s', async (parseStatus) => {
    vi.useFakeTimers()
    const fetchStatus = vi.fn().mockResolvedValue(status(parseStatus))
    const poller = createSourcePoller({ fetchStatus, onStatus: () => {}, onError: () => {}, onState: () => {} })
    poller.resume()
    await flush()
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    poller.dispose()
    vi.useRealTimers()
  })

  it('does not overlap resume calls while a read is in flight', () => {
    const fetchStatus = vi.fn(() => new Promise<SourceStatusResponse>(() => {}))
    const poller = createSourcePoller({ fetchStatus, onStatus: () => {}, onError: () => {}, onState: () => {} })
    poller.resume()
    poller.resume()
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    poller.dispose()
  })

  it('pauses by aborting the active request and does not report cancellation as an error', async () => {
    const errors: Array<ApiError | null> = []
    let observedSignal: AbortSignal | undefined
    const fetchStatus = vi.fn((signal: AbortSignal) => {
      observedSignal = signal
      return new Promise<SourceStatusResponse>((_resolve, reject) => {
        signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
      })
    })
    const poller = createSourcePoller({ fetchStatus, onStatus: () => {}, onError: (error) => errors.push(error), onState: () => {} })
    poller.resume()
    poller.pause()
    await flush()
    expect(observedSignal?.aborted).toBe(true)
    expect(errors.filter(Boolean)).toEqual([])
    poller.dispose()
  })

  it('backs off transient failures and can be retried manually', async () => {
    vi.useFakeTimers()
    const fetchStatus = vi.fn()
      .mockRejectedValueOnce(new ApiError({ kind: 'network', message: '网络失败' }))
      .mockResolvedValueOnce(status('confirmed'))
    const poller = createSourcePoller({ fetchStatus, onStatus: () => {}, onError: () => {}, onState: () => {} })
    poller.resume()
    await flush()
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(4_999)
    expect(fetchStatus).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    await flush()
    expect(fetchStatus).toHaveBeenCalledTimes(2)
    poller.retry()
    expect(fetchStatus).toHaveBeenCalledTimes(3)
    poller.dispose()
    vi.useRealTimers()
  })

  it('classifies unknown statuses as inactive', () => {
    expect(isParsing('unknown')).toBe(false)
  })
})

