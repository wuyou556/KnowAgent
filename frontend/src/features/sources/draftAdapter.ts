import type { ConfirmRequest } from '../../types/source'
import type {
  EditableDraft,
  ParsedContentPoint,
  ParsedDraft,
  ParsedMajorPoint,
  ParsedSubPoint,
} from '../../types/draft'

export class DraftValidationError extends Error {
  readonly code = 'INVALID_PARSED_DRAFT'
  readonly path?: string

  constructor(message: string, path?: string) {
    super(path ? `${path}: ${message}` : message)
    this.name = 'DraftValidationError'
    this.path = path
  }
}

function record(value: unknown, path: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new DraftValidationError('必须是对象', path)
  }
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

function derivedFields(data: Record<string, unknown>, level: number, path: string) {
  const fields: { full_title?: string; level?: number } = {}
  if (data.full_title !== undefined) fields.full_title = string(data.full_title, `${path}.full_title`)
  if (data.level !== undefined) {
    if (data.level !== level) throw new DraftValidationError(`层级应为 ${level}`, `${path}.level`)
    fields.level = level
  }
  return fields
}

function contentPoint(value: unknown, path: string): ParsedContentPoint {
  const data = record(value, path)
  if (data.children !== undefined && array(data.children, `${path}.children`).length !== 0) {
    throw new DraftValidationError('第三层不能包含下一层知识点', `${path}.children`)
  }
  return {
    title: string(data.title, `${path}.title`),
    content: string(data.content, `${path}.content`),
    ...derivedFields(data, 3, path),
  }
}

function subPoint(value: unknown, path: string): ParsedSubPoint {
  const data = record(value, path)
  return {
    title: string(data.title, `${path}.title`),
    children: array(data.children === undefined ? [] : data.children, `${path}.children`)
      .map((child, index) => contentPoint(child, `${path}.children[${index}]`)),
    ...derivedFields(data, 2, path),
  }
}

function majorPoint(value: unknown, path: string): ParsedMajorPoint {
  const data = record(value, path)
  return {
    title: string(data.title, `${path}.title`),
    children: array(data.children === undefined ? [] : data.children, `${path}.children`)
      .map((child, index) => subPoint(child, `${path}.children[${index}]`)),
    ...derivedFields(data, 1, path),
  }
}

/** Validate and clone server data, following the Schema's default empty children lists. */
export function parseParsedDraft(value: unknown): ParsedDraft {
  const data = record(value, 'parsed_result')
  return {
    major_points: array(data.major_points, 'major_points')
      .map((point, index) => majorPoint(point, `major_points[${index}]`)),
  }
}

let nextUiId = 0

/** Unique within the app session, independent of array position and across draft loads. */
export function createDraftUiKey(): string {
  nextUiId += 1
  return `draft-node-${nextUiId}`
}

export function toEditableDraft(draft: ParsedDraft): EditableDraft {
  return {
    majorPoints: draft.major_points.map((major) => ({
      uiKey: createDraftUiKey(),
      title: major.title,
      children: major.children.map((sub) => ({
        uiKey: createDraftUiKey(),
        title: sub.title,
        children: sub.children.map((content) => ({
          uiKey: createDraftUiKey(), title: content.title, content: content.content,
        })),
      })),
    })),
  }
}

/** null is an absent draft; malformed data throws, and an empty tree stays empty. */
export function adaptParsedResult(value: unknown): EditableDraft | null {
  return value === null ? null : toEditableDraft(parseParsedDraft(value))
}

/** Whitelist every outgoing field. No UI or server-derived fields are copied. */
export function toConfirmRequest(draft: EditableDraft): ConfirmRequest {
  return {
    major_points: draft.majorPoints.map((major, i) => ({
      title: string(major.title, `major_points[${i}].title`),
      children: major.children.map((sub, j) => ({
        title: string(sub.title, `major_points[${i}].children[${j}].title`),
        children: sub.children.map((content, k) => ({
          title: string(content.title, `major_points[${i}].children[${j}].children[${k}].title`),
          content: string(content.content, `major_points[${i}].children[${j}].children[${k}].content`),
        })),
      })),
    })),
  }
}
