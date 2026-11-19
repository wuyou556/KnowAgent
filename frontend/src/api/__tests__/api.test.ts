import { AxiosError, CanceledError, type AxiosProgressEvent, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { apiClient } from '../client'
import { getKnowledgePoint, getKnowledgeTree } from '../knowledge'
import { confirmSource, getSourceResult, getSourceStatus, rejectSource } from '../sources'
import { uploadMarkdown } from '../upload'
import { ApiError, responseToApiError, toApiError } from '../../utils/errors'

const statusResponse = {
  source_id: 'source-1',
  parse_status: 'awaiting_confirm',
  retry_count: 0,
  parse_error: null,
}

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
  it('uses the upload path, multipart file field, progress callback and abort signal', async () => {
    const requestSpy = vi.spyOn(apiClient, 'request').mockResolvedValue(mockResponse({
      success: true,
      message: 'ok',
      source_id: 'source-1',
      filename: 'note.md',
      size: 100,
      content_hash: 'hash',
      parse_status: 'pending',
      created_at: '2026-10-27T00:00:00Z',
    }))
    const file = new File(['# note'], 'note.md', { type: 'text/markdown' })
    const controller = new AbortController()
    const progress = vi.fn()

    await uploadMarkdown(file, { signal: controller.signal, onProgress: progress })

    const config = requestSpy.mock.calls[0][0]
    expect(config.method).toBe('POST')
    expect(config.url).toBe('/upload/markdown')
    expect(config.signal).toBe(controller.signal)
    expect(config.data).toBeInstanceOf(FormData)
    expect((config.data as FormData).get('file')).toBe(file)
    expect(config.headers).toBeUndefined()

    config.onUploadProgress?.({ loaded: 50, total: 100, progress: 0.5 } as AxiosProgressEvent)
    expect(progress).toHaveBeenCalledWith({ loaded: 50, total: 100, percentage: 50 })
  })

  it('maps every source and knowledge API to the recorded method and path', async () => {
    const requestSpy = vi.spyOn(apiClient, 'request')
      .mockResolvedValueOnce(mockResponse(statusResponse))
      .mockResolvedValueOnce(mockResponse({ ...statusResponse, parsed_result: null }))
      .mockResolvedValueOnce(mockResponse(statusResponse))
      .mockResolvedValueOnce(mockResponse(statusResponse))
      .mockResolvedValueOnce(mockResponse({ categories: [] }))
    const payload = { categories: [] }

    await getSourceStatus('source/1')
    await getSourceResult('source-1')
    await confirmSource('source-1', payload)
    await rejectSource('source-1')
    await getKnowledgeTree()

    expect(requestSpy.mock.calls.map(([config]) => [config.method, config.url])).toEqual([
      ['GET', '/sources/source%2F1'],
      ['GET', '/sources/source-1/result'],
      ['POST', '/sources/source-1/confirm'],
      ['POST', '/sources/source-1/reject'],
      ['GET', '/knowledge-points'],
    ])
    expect(requestSpy.mock.calls[2][0].data).toEqual(payload)
    expect(Object.prototype.hasOwnProperty.call(requestSpy.mock.calls[3][0], 'data')).toBe(false)
  })

  it('accepts category trees with nullable sources and preserves object keys', async () => {
    const tree = { categories: [{ id: 'c1', title: 'Python', node_type: 'category', full_title: 'Python', source: null, knowledge_points: [{ id: 'p1', title: '异步', node_type: 'knowledge_point', full_title: 'Python/异步', object_key: 'points/p1.md' }] }] }
    vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse(tree))
    await expect(getKnowledgeTree()).resolves.toEqual(tree)
  })

  it('rejects invalid category and knowledge point types', async () => {
    const badTree = { categories: [{ id: 'c1', title: 'Python', node_type: 'category', full_title: 'Python', source: null, knowledge_points: [{ id: 'p1', title: '异步', node_type: 'category', full_title: 'Python/异步', object_key: 'x' }] }] }
    vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse(badTree))
    await expect(getKnowledgeTree()).rejects.toMatchObject({ kind: 'invalid_response' })
  })

  it('loads a knowledge point detail and validates its response', async () => {
    const detail = { id: 'point/1', title: '异步', node_type: 'knowledge_point', full_title: 'Python/异步', object_key: 'key.md', category: { id: 'category-1', title: 'Python' }, source: null, content: '# 正文', content_titles: [], created_at: '2026-11-16T00:00:00Z', updated_at: '2026-11-16T00:00:00Z' }
    const requestSpy = vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse(detail))
    await expect(getKnowledgePoint('point/1')).resolves.toEqual(detail)
    expect(requestSpy.mock.calls[0][0].url).toBe('/knowledge-points/point%2F1')
  })

  it('accepts an empty knowledge tree and rejects malformed response structures', async () => {
    vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse({ categories: [] }))
    await expect(getKnowledgeTree()).resolves.toEqual({ categories: [] })

    vi.spyOn(apiClient, 'request').mockResolvedValueOnce(mockResponse({
      ...statusResponse,
      parsed_result: 'not-an-object',
    }))
    await expect(getSourceResult('source-1')).rejects.toMatchObject({
      kind: 'invalid_response',
      code: 'INVALID_RESPONSE',
    })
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

    await expect(confirmSource('source-1', { categories: [] })).rejects.toMatchObject({ status: 409 })
    expect(requestSpy).toHaveBeenCalledTimes(1)
  })
})
