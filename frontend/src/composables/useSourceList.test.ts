import { effectScope } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { getSourceList } from '../api/sources'
import type { SourceListResponse } from '../types/source'
import { ApiError } from '../utils/errors'
import { useSourceList } from './useSourceList'

vi.mock('../api/sources', () => ({ getSourceList: vi.fn() }))
const request = vi.mocked(getSourceList)
const scopes: ReturnType<typeof effectScope>[] = []
const pageResult = (page = 1, total = 42): SourceListResponse => ({
  items: [{ source_id: `source-${page}`, filename: `page-${page}.md`, status: 'parsing', created_at: '2026-11-02T00:00:00Z' }],
  page, page_size: 20, total,
})
const flush = async () => { await Promise.resolve(); await Promise.resolve() }
function start() {
  const scope = effectScope()
  scopes.push(scope)
  return scope.run(() => useSourceList())!
}
function deferred() {
  let resolve!: (value: SourceListResponse) => void
  const promise = new Promise<SourceListResponse>((done) => { resolve = done })
  return { promise, resolve }
}
afterEach(() => { scopes.splice(0).forEach((scope) => scope.stop()); vi.resetAllMocks() })

describe('server source list lifecycle', () => {
  it('loads page one without a local source session and uses server pagination metadata', async () => {
    request.mockResolvedValue(pageResult())
    const list = start()
    expect(list.loading.value).toBe(true)
    await flush()
    expect(request).toHaveBeenCalledWith({ page: 1, page_size: 20 }, { signal: expect.any(AbortSignal) })
    expect(list.result.value).toEqual(pageResult())
    expect(list.totalPages.value).toBe(3)
    request.mockResolvedValue(pageResult(2))
    await list.load(2)
    expect(list.page.value).toBe(2)
    expect(list.result.value?.items[0].filename).toBe('page-2.md')
  })

  it('aborts superseded requests and ignores late results', async () => {
    const first = deferred()
    request.mockReturnValueOnce(first.promise).mockResolvedValueOnce(pageResult(2))
    const list = start()
    const signal = request.mock.calls[0][1]?.signal
    await list.load(2)
    expect(signal?.aborted).toBe(true)
    first.resolve(pageResult(1))
    await flush()
    expect(list.page.value).toBe(2)
    expect(list.loading.value).toBe(false)
  })

  it('cancels on scope disposal and never writes a late response', async () => {
    const pending = deferred()
    request.mockReturnValue(pending.promise)
    const list = start()
    const signal = request.mock.calls[0][1]?.signal
    scopes[0].stop()
    expect(signal?.aborted).toBe(true)
    pending.resolve(pageResult())
    await flush()
    expect(list.result.value).toBeNull()
    await list.load(2)
    expect(request).toHaveBeenCalledTimes(1)
  })

  it('keeps the successful page on refresh failure and supports manual recovery', async () => {
    request.mockResolvedValueOnce(pageResult()).mockRejectedValueOnce(new ApiError({ kind: 'network', message: '网络异常' })).mockResolvedValueOnce(pageResult())
    const list = start()
    await flush()
    await list.load()
    expect(list.result.value).toEqual(pageResult())
    expect(list.error.value?.kind).toBe('network')
    expect(request).toHaveBeenCalledTimes(2)
    await list.load()
    expect(list.error.value).toBeNull()
    expect(list.loading.value).toBe(false)
  })

  it('recovers an out-of-range page with server metadata instead of showing a false empty state', async () => {
    request.mockResolvedValueOnce(pageResult()).mockResolvedValueOnce({ items: [], total: 5, page: 3, page_size: 20 }).mockResolvedValueOnce(pageResult(1, 5))
    const list = start()
    await flush()
    await list.load(3)
    expect(request.mock.calls.map(([query]) => query?.page)).toEqual([1, 3, 1])
    expect(list.page.value).toBe(1)
    expect(list.totalPages.value).toBe(1)
  })

  it('supports initial errors, empty lists and safe cancellation', async () => {
    request.mockRejectedValueOnce(new ApiError({ kind: 'http', status: 500, message: '服务暂时不可用' }))
    const list = start()
    await flush()
    expect(list.error.value?.status).toBe(500)
    expect(list.result.value).toBeNull()
    request.mockResolvedValueOnce({ items: [], total: 0, page: 1, page_size: 20 })
    await list.load()
    expect(list.result.value?.total).toBe(0)
    expect(list.totalPages.value).toBe(1)
    request.mockRejectedValueOnce(new ApiError({ kind: 'cancelled', message: '取消' }))
    await list.load()
    expect(list.error.value).toBeNull()
  })
})
