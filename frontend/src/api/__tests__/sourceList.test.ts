import { AxiosError, CanceledError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../client'
import { getSourceList } from '../sources'
import { assertSourceListResponse } from '../responseGuards'
import { sourceStatusPresentation } from '../../features/sources/statusPresentation'

const item = { source_id: '123e4567-e89b-12d3-a456-426614174000', filename: '笔记.md', status: 'awaiting_confirm', created_at: '2026-11-02T10:30:45.123456+00:00' }
const response = { items: [item], total: 42, page: 1, page_size: 20 }
const ok = (data: unknown): AxiosResponse => ({ data, status: 200, statusText: 'OK', headers: {}, config: {} as InternalAxiosRequestConfig })

afterEach(() => vi.restoreAllMocks())

describe('source list API contract', () => {
  it('uses GET /sources with server pagination defaults and forwards the abort signal', async () => {
    const request = vi.spyOn(apiClient, 'request').mockResolvedValue(ok(response))
    const controller = new AbortController()
    await expect(getSourceList({}, { signal: controller.signal })).resolves.toEqual(response)
    expect(request).toHaveBeenCalledExactlyOnceWith({ method: 'GET', url: '/sources', params: { page: 1, page_size: 20 }, signal: controller.signal })
    expect(request.mock.calls[0][0]).not.toHaveProperty('data')
    await getSourceList({ page: 2, page_size: 100 })
    expect(request.mock.calls[1][0].params).toEqual({ page: 2, page_size: 100 })
  })

  it('keeps status distinct from parse_status and accepts all known and unknown statuses', () => {
    const statuses = ['pending', 'parsing', 'awaiting_confirm', 'confirmed', 'rejected', 'failed', 'future_state']
    const result = assertSourceListResponse({ ...response, items: statuses.map((status) => ({ ...item, status })) })
    expect(result.items.map((row) => row.status)).toEqual(statuses)
    expect(result.items[0]).not.toHaveProperty('parse_status')
    expect(sourceStatusPresentation(result.items[6].status)).toMatchObject({ label: '未知状态', tone: 'neutral' })
  })

  it('accepts empty results both without records and beyond the last page', () => {
    expect(assertSourceListResponse({ items: [], total: 0, page: 1, page_size: 20 }).items).toEqual([])
    expect(assertSourceListResponse({ items: [], total: 42, page: 99, page_size: 20 }).total).toBe(42)
  })

  it.each([
    '<html>Internal Server Error</html>',
    { ...response, items: null },
    { ...response, total: -1 },
    { ...response, page: 0 },
    { ...response, page_size: 101 },
    { ...response, page: 1.5 },
    { ...response, items: [{ ...item, status: null }] },
    { ...response, items: [{ ...item, status: undefined, parse_status: 'confirmed' }] },
    { ...response, items: [{ ...item, created_at: 'invalid-date' }] },
    { ...response, items: [{ ...item, filename: undefined }] },
    { ...response, total: 0 },
  ])('rejects malformed responses without trusting their contents', (data) => {
    expect(() => assertSourceListResponse(data)).toThrow(expect.objectContaining({ kind: 'invalid_response' }))
  })

  it('preserves validation/transport errors and cancellation without retrying', async () => {
    const request = vi.spyOn(apiClient, 'request').mockRejectedValue(new CanceledError())
    await expect(getSourceList()).rejects.toBeInstanceOf(CanceledError)
    expect(request).toHaveBeenCalledTimes(1)
    request.mockRejectedValue(new AxiosError('timeout', 'ECONNABORTED'))
    await expect(getSourceList()).rejects.toMatchObject({ code: 'ECONNABORTED' })
    request.mockResolvedValue(ok({ detail: [{ loc: ['query', 'page'], msg: 'invalid' }] }))
    await expect(getSourceList()).rejects.toMatchObject({ kind: 'invalid_response' })
  })
})
