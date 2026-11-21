import { describe, expect, it } from 'vitest'
import { adaptParsedResult, DraftValidationError, parseParsedDraft, toConfirmRequest } from '../draftAdapter'

const serverDraft = { parse_method: 'heading_classification', fallback_reason: null, categories: [
  { category_id: 'cat-1', title: 'Python', knowledge_points: [{ title: '异步编程', content: '# 内容' }] },
  { category_id: null, title: '新分类', knowledge_points: [{ title: '网络', content: '正文' }] },
] }
describe('draft adapter', () => {
  it('handles null and an empty draft', () => {
    expect(adaptParsedResult(null)).toBeNull()
    expect(adaptParsedResult({ ...serverDraft, categories: [] })).toEqual({ categories: [], parseMethod: 'heading_classification', fallbackReason: null })
  })
  it('preserves target and fallback metadata without mutating the response', () => {
    const fallback = { ...serverDraft, parse_method: 'full_text_fallback', fallback_reason: '无标题' }
    const original = structuredClone(fallback)
    expect(adaptParsedResult(fallback)).toMatchObject({ parseMethod: 'full_text_fallback', fallbackReason: '无标题', categories: [{ categoryId: 'cat-1' }, { categoryId: null }] })
    expect(fallback).toEqual(original)
  })
  it('rejects malformed fields and the old structure', () => {
    expect(() => parseParsedDraft({ major_points: [] })).toThrow(DraftValidationError)
    expect(() => parseParsedDraft({ ...serverDraft, categories: [{ title: 'Python' }] })).toThrow(DraftValidationError)
    expect(() => parseParsedDraft({ ...serverDraft, parse_method: 'unknown' })).toThrow(DraftValidationError)
    expect(() => parseParsedDraft({ ...serverDraft, categories: [{ category_id: null, title: 'Python', knowledge_points: [{ title: '异步' }] }] })).toThrow(DraftValidationError)
  })
  it('sends only business fields, including explicit category ids', () => {
    const draft = adaptParsedResult(serverDraft)!
    draft.categories[1]!.title = '修改分类'
    expect(toConfirmRequest(draft)).toEqual({ categories: [
      { category_id: 'cat-1', title: 'Python', knowledge_points: [{ title: '异步编程', content: '# 内容' }] },
      { category_id: null, title: '修改分类', knowledge_points: [{ title: '网络', content: '正文' }] },
    ] })
    expect(JSON.stringify(toConfirmRequest(draft))).not.toContain('uiKey')
    expect(JSON.stringify(toConfirmRequest(draft))).not.toContain('parseMethod')
  })
})
