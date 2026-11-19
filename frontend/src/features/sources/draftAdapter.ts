import type { ConfirmRequest } from '../../types/source'
import type { EditableDraft, ParsedDraft } from '../../types/draft'

export class DraftValidationError extends Error {
  readonly code = 'INVALID_PARSED_DRAFT'
  constructor(message: string, readonly path?: string) { super(path ? `${path}: ${message}` : message); this.name = 'DraftValidationError' }
}
function record(value: unknown, path: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) throw new DraftValidationError('必须是对象', path)
  return value as Record<string, unknown>
}
function string(value: unknown, path: string): string {
  if (typeof value !== 'string') throw new DraftValidationError('必须是字符串', path)
  return value
}
function array(value: unknown, path: string): unknown[] {
  if (!Array.isArray(value)) throw new DraftValidationError('必须是数组', path)
  return value
}
export function parseParsedDraft(value: unknown): ParsedDraft {
  const data = record(value, 'parsed_result')
  return { categories: array(data.categories, 'categories').map((value, i) => {
    const category = record(value, `categories[${i}]`)
    return { title: string(category.title, `categories[${i}].title`), knowledge_points: array(category.knowledge_points ?? [], `categories[${i}].knowledge_points`).map((value, j) => {
      const point = record(value, `categories[${i}].knowledge_points[${j}]`)
      return { title: string(point.title, `categories[${i}].knowledge_points[${j}].title`), content: string(point.content, `categories[${i}].knowledge_points[${j}].content`) }
    }) }
  }) }
}
let nextUiId = 0
export function createDraftUiKey(): string { nextUiId += 1; return `draft-node-${nextUiId}` }
export function toEditableDraft(draft: ParsedDraft): EditableDraft {
  return { categories: draft.categories.map((category) => ({ uiKey: createDraftUiKey(), title: category.title, knowledgePoints: category.knowledge_points.map((point) => ({ uiKey: createDraftUiKey(), title: point.title, content: point.content })) })) }
}
export function adaptParsedResult(value: unknown): EditableDraft | null { return value === null ? null : toEditableDraft(parseParsedDraft(value)) }
export function toConfirmRequest(draft: EditableDraft): ConfirmRequest {
  return { categories: draft.categories.map((category, i) => ({ title: string(category.title, `categories[${i}].title`), knowledge_points: category.knowledgePoints.map((point, j) => ({ title: string(point.title, `categories[${i}].knowledge_points[${j}].title`), content: string(point.content, `categories[${i}].knowledge_points[${j}].content`) })) })) }
}
