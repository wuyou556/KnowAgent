import { describe, expect, it, vi } from 'vitest'
import { createDraftSession, type DraftApi } from '../draftSession'
import { ApiError } from '../../../utils/errors'
import type { SourceDetailResponse, SourceStatusResponse } from '../../../types/source'

const result = (parsed_result: Record<string, unknown> | null): SourceDetailResponse => ({
  source_id: 'source-1',
  parse_status: 'awaiting_confirm',
  retry_count: 0,
  parse_error: null,
  parsed_result,
})
const status = (): SourceStatusResponse => ({
  source_id: 'source-1',
  parse_status: 'awaiting_confirm',
  retry_count: 0,
  parse_error: null,
})
const parsedDraft = {
  parse_method: 'heading_classification', fallback_reason: null,
  categories: [{ category_id: null, title: '章', knowledge_points: [{ title: '点', content: '内容' }] }],
}

function mockApi(overrides: Partial<Record<keyof DraftApi, unknown>> = {}) {
  return {
    getResult: vi.fn().mockResolvedValue(result(parsedDraft)),
    getStatus: vi.fn().mockResolvedValue(status()),
    confirm: vi.fn().mockResolvedValue(status()),
    reject: vi.fn().mockResolvedValue({ ...status(), parse_status: 'rejected' }),
    ...overrides,
  } as unknown as DraftApi
}

describe('draft session', () => {
  it('clones the server draft and protects local edits after a failed write', async () => {
    const response = result(parsedDraft)
    const original = structuredClone(response.parsed_result)
    const api = mockApi({ confirm: vi.fn().mockRejectedValue(new ApiError({ kind: 'timeout', message: '请求超时' })) })
    const session = createDraftSession('source-1', api)

    await session.load()
    session.draft.value!.categories[0]!.title = '本地修改'
    expect(response.parsed_result).toEqual(original)
    expect(session.dirty.value).toBe(true)

    expect(await session.submit('confirm')).toBe(false)
    expect(session.needsStatusCheck.value).toBe(true)
    expect(session.canWrite.value).toBe(false)
    expect(session.draft.value!.categories[0]!.title).toBe('本地修改')

    await session.checkStatus()
    expect(session.needsStatusCheck.value).toBe(false)
    expect(session.canWrite.value).toBe(true)
    session.dispose()
  })

  it('submits the selected category id and retains no display-only metadata', async () => {
    const api = mockApi({ confirm: vi.fn().mockResolvedValue({ ...status(), parse_status: 'confirmed' }) })
    const session = createDraftSession('source-1', api)
    await session.load()
    session.draft.value!.categories[0]!.categoryId = 'cat-1'
    expect(await session.submit('confirm')).toBe(true)
    expect(api.confirm).toHaveBeenCalledWith('source-1', { categories: [{ category_id: 'cat-1', title: '章', knowledge_points: [{ title: '点', content: '内容' }] }] }, expect.anything())
    session.dispose()
  })

  it('keeps a null parsed result out of the editor', async () => {
    const api = mockApi({ getResult: vi.fn().mockResolvedValue(result(null)) })
    const session = createDraftSession('source-1', api)
    await session.load()
    expect(session.draft.value).toBeNull()
    expect(session.result.value?.parsed_result).toBeNull()
    session.dispose()
  })
})
