import { describe, expect, it } from 'vitest'
import { adaptParsedResult, DraftValidationError, parseParsedDraft, toConfirmRequest } from '../draftAdapter'

const serverDraft = { categories: [{ title: 'Python', knowledge_points: [{ title: '异步编程', content: '# 内容' }] }] }
describe('draft adapter', () => {
  it('handles null and an empty draft', () => {
    expect(adaptParsedResult(null)).toBeNull()
    expect(adaptParsedResult({ categories: [] })).toEqual({ categories: [] })
  })
  it('clones two-level data and adds UI-only keys', () => {
    const original = structuredClone(serverDraft)
    expect(adaptParsedResult(serverDraft)).toMatchObject({ categories: [{ uiKey: expect.any(String), title: 'Python', knowledgePoints: [{ uiKey: expect.any(String), title: '异步编程', content: '# 内容' }] }] })
    expect(serverDraft).toEqual(original)
  })
  it('validates required fields and rejects the old structure', () => {
    expect(parseParsedDraft({ categories: [{ title: 'Python' }] })).toEqual({ categories: [{ title: 'Python', knowledge_points: [] }] })
    expect(() => parseParsedDraft({ major_points: [] })).toThrow(DraftValidationError)
    expect(() => parseParsedDraft({ categories: [{ title: 'Python', knowledge_points: [{ title: '异步' }] }] })).toThrow(DraftValidationError)
  })
  it('sends only business fields', () => {
    const draft = adaptParsedResult(serverDraft)!
    draft.categories[0]!.title = '修改分类'
    expect(toConfirmRequest(draft)).toEqual({ categories: [{ title: '修改分类', knowledge_points: [{ title: '异步编程', content: '# 内容' }] }] })
    expect(JSON.stringify(toConfirmRequest(draft))).not.toContain('uiKey')
  })
})
