import { ApiError } from '../utils/errors'
import type { KnowledgePointNode, KnowledgeTreeResponse, KnowledgePointDetail } from '../types/knowledge'

function invalidResponse(field: string): ApiError {
  return new ApiError({
    message: `服务端响应格式无效：${field}`,
    kind: 'invalid_response',
    code: 'INVALID_RESPONSE',
  })
}

function record(value: unknown, field: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) throw invalidResponse(field)
  return value as Record<string, unknown>
}

function string(value: unknown, field: string): string {
  if (typeof value !== 'string') throw invalidResponse(field)
  return value
}

function integer(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isInteger(value)) throw invalidResponse(field)
  return value
}

function array(value: unknown, field: string): unknown[] {
  if (!Array.isArray(value)) throw invalidResponse(field)
  return value
}

function knowledgeNode(value: unknown): KnowledgePointNode {
  const data = record(value, 'knowledge point')
  return {
    id: string(data.id, 'id'),
    title: string(data.title, 'title'),
    full_title: string(data.full_title, 'full_title'),
    object_key: string(data.object_key, 'object_key'),
  }
}

export function assertKnowledgeTreeResponse(value: unknown): KnowledgeTreeResponse {
  const data = record(value, 'knowledge tree')
  return { categories: array(data.categories, 'categories').map((value) => {
    const category = record(value, 'category')
    return { id: string(category.id, 'id'), title: string(category.title, 'title'), knowledge_points: array(category.knowledge_points, 'knowledge_points').map(knowledgeNode) }
  }) }
}

export function assertKnowledgePointDetail(value: unknown): KnowledgePointDetail {
  const data = record(value, 'knowledge detail')
  const category = record(data.category, 'category')
  return { ...knowledgeNode(data), category: { id: string(category.id, 'category.id'), title: string(category.title, 'category.title') }, content: string(data.content, 'content'), content_titles: array(data.content_titles, 'content_titles').map((value) => { const chapter = record(value, 'chapter'); return { chapter_key: string(chapter.chapter_key, 'chapter_key'), title: string(chapter.title, 'title'), level: integer(chapter.level, 'level'), path: array(chapter.path, 'path').map((item) => string(item, 'path')), order: integer(chapter.order, 'order') } }), created_at: string(data.created_at, 'created_at'), updated_at: string(data.updated_at, 'updated_at') }
}
