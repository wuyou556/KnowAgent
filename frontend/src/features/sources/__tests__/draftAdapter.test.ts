import { describe, expect, it } from 'vitest'

import {
  DraftValidationError,
  adaptParsedResult,
  parseParsedDraft,
  toConfirmRequest,
} from '../draftAdapter'

const serverDraft = {
  major_points: [
    {
      title: '第一章',
      full_title: '第一章',
      level: 1,
      children: [
        {
          title: '第一节',
          full_title: '第一章/第一节',
          level: 2,
          children: [
            {
              title: '知识点',
              full_title: '第一章/第一节/知识点',
              level: 3,
              content: '说明',
            },
          ],
        },
      ],
    },
  ],
}

describe('draft adapter', () => {
  it('treats null parsed_result as not ready and accepts an empty draft', () => {
    expect(adaptParsedResult(null)).toBeNull()
    expect(adaptParsedResult({ major_points: [] })).toEqual({ majorPoints: [] })
  })

  it('validates a three-level draft, clones it, and adds UI-only keys', () => {
    const original = structuredClone(serverDraft)
    const editable = adaptParsedResult(serverDraft)

    expect(serverDraft).toEqual(original)
    expect(editable).toMatchObject({
      majorPoints: [{
        uiKey: expect.any(String),
        title: '第一章',
        children: [{
          uiKey: expect.any(String),
          children: [{ uiKey: expect.any(String), title: '知识点', content: '说明' }],
        }],
      }],
    })
  })

  it('rejects missing required fields and malformed levels', () => {
    expect(() => parseParsedDraft({ major_points: [{ title: '章', children: [] }] })).not.toThrow()
    expect(parseParsedDraft({ major_points: [{ title: '章' }] })).toEqual({
      major_points: [{ title: '章', children: [] }],
    })
    expect(() => parseParsedDraft({})).toThrow(DraftValidationError)
    expect(() => parseParsedDraft({ major_points: [{ title: '章', children: [{ title: '节', children: [{ title: '点' }] }] }] })).toThrow(DraftValidationError)
    expect(() => parseParsedDraft({ major_points: [{ title: '章', children: [], level: '1' }] })).toThrow(DraftValidationError)
  })

  it('converts only editable business fields to the confirm DTO', () => {
    const editable = adaptParsedResult(serverDraft)
    if (!editable) throw new Error('expected editable draft')

    editable.majorPoints[0].title = '修改后的章'
    editable.majorPoints[0].uiKey = 'ui-changed'
    const dto = toConfirmRequest(editable)

    expect(dto).toEqual({
      major_points: [{
        title: '修改后的章',
        children: [{
          title: '第一节',
          children: [{ title: '知识点', content: '说明' }],
        }],
      }],
    })
    expect(JSON.stringify(dto)).not.toContain('uiKey')
    expect(JSON.stringify(dto)).not.toContain('full_title')
    expect(JSON.stringify(dto)).not.toContain('level')
  })
})
