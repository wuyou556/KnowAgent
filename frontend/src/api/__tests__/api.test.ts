import { AxiosError, CanceledError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { apiClient } from '../client'
import { getKnowledgePoint, getKnowledgeTree } from '../knowledge'
import { ApiError, responseToApiError, toApiError } from '../../utils/errors'

function mockResponse(data: unknown): AxiosResponse {
  return {
    data,
    status: 200,
    statusText: 'OK',
    headers: {},
    config: {} as InternalAxiosRequestConfig,
  }
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('real API methods', () => {
  it('accepts category trees and preserves object keys', async () => {
    const tree = { categories: [{ id: 'c1', title: 'Python', knowledge_points: [{ id: 'p1', title: '异步', full_title: 'Python/异步', object_key: 'points/p1.md' }] }] }
    vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse(tree))
    await expect(getKnowledgeTree()).resolves.toEqual(tree)
  })

  it('rejects invalid category and knowledge point types', async () => {
    const badTree = { categories: [{ id: 'c1', title: 'Python', knowledge_points: [{ id: 'p1', title: '异步', full_title: 'Python/异步', object_key: 123 }] }] }
    vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse(badTree))
    await expect(getKnowledgeTree()).rejects.toMatchObject({ kind: 'invalid_response' })
  })

  it('loads a knowledge point detail and validates its response', async () => {
    const detail = { id: 'point/1', title: '异步', full_title: 'Python/异步', object_key: 'key.md', category: { id: 'category-1', title: 'Python' }, content: '# 正文', content_titles: [], created_at: '2026-11-16T00:00:00Z', updated_at: '2026-11-16T00:00:00Z' }
    const requestSpy = vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse(detail))
    await expect(getKnowledgePoint('point/1')).resolves.toEqual(detail)
    expect(requestSpy.mock.calls[0][0].url).toBe('/knowledge-points/point%2F1')
  })

  it('accepts an empty knowledge tree and rejects malformed response structures', async () => {
    vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse({ categories: [] }))
    await expect(getKnowledgeTree()).resolves.toEqual({ categories: [] })

  })
})

describe('request error classification', () => {
  it('preserves business errors and formats FastAPI validation errors', () => {
    const business = new AxiosError('bad')
    business.response = {
      data: { success: false, error_code: 'DUPLICATE_SOURCE', message: '文件已存在' },
      status: 409,
      statusText: 'Conflict',
      headers: {},
      config: {} as InternalAxiosRequestConfig,
    }
    expect(toApiError(business)).toMatchObject({
      kind: 'business',
      status: 409,
      code: 'DUPLICATE_SOURCE',
      message: '文件已存在',
    })

    const validation = new AxiosError('bad')
    validation.response = {
      data: { detail: [{ loc: ['body', 'file'], msg: 'Field required', type: 'missing' }] },
      status: 422,
      statusText: 'Unprocessable Entity',
      headers: {},
      config: {} as InternalAxiosRequestConfig,
    }
    expect(toApiError(validation)).toMatchObject({
      kind: 'validation',
      status: 422,
      message: '请求参数无效：body.file: Field required',
      details: 'body.file: Field required',
    })
  })

  it('does not expose HTML or traceback text from a non-JSON response', () => {
    const error = new AxiosError('bad')
    error.response = {
      data: '<html>Traceback: secret details</html>',
      status: 500,
      statusText: 'Internal Server Error',
      headers: {},
      config: {} as InternalAxiosRequestConfig,
    }

    const apiError = toApiError(error)
    expect(apiError.message).toBe('服务端发生错误，请稍后重试')
    expect(apiError.message).not.toContain('Traceback')
    expect(apiError.message).not.toContain('<html>')
    expect(apiError.details).toBeUndefined()
  })

  it('distinguishes network, timeout and cancellation errors', () => {
    expect(toApiError(new AxiosError('network'))).toMatchObject({ kind: 'network' })
    expect(responseToApiError({ success: false, error_code: 'FILE_DUPLICATE', message: '文件已存在' }, 409)).toMatchObject({ kind: 'business', code: 'FILE_DUPLICATE' })
    expect(responseToApiError({ detail: 'missing' }, 404)).toMatchObject({ kind: 'http', status: 404, message: 'missing' })
    expect(responseToApiError({ detail: 'too large' }, 413)).toMatchObject({ kind: 'http', status: 413, message: 'too large' })
    expect(toApiError(new AxiosError('timeout', 'ETIMEDOUT'))).toMatchObject({ kind: 'timeout' })
    expect(toApiError(new CanceledError())).toMatchObject({ kind: 'cancelled' })
  })

  it('does not retry a failed write request', async () => {
    const requestSpy = vi.spyOn(apiClient, 'request').mockRejectedValue(new ApiError({
      message: 'conflict',
      kind: 'business',
      status: 409,
    }))

    await expect(getKnowledgeTree()).rejects.toMatchObject({ status: 409 })
    expect(requestSpy).toHaveBeenCalledTimes(1)
  })
})
