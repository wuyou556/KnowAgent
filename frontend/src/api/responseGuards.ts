import { ApiError } from '../utils/errors'
import type { KnowledgePointNode, SourceTreeResponse } from '../types/knowledge'
import type { SourceDetailResponse, SourceStatusResponse, UploadResponse } from '../types/source'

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

export function assertUploadResponse(value: unknown): UploadResponse {
  const data = record(value, 'upload')
  if (data.success !== true) throw invalidResponse('success')
  return {
    success: data.success,
    message: string(data.message, 'message'),
    source_id: string(data.source_id, 'source_id'),
    filename: string(data.filename, 'filename'),
    size: integer(data.size, 'size'),
    content_hash: string(data.content_hash, 'content_hash'),
    parse_status: string(data.parse_status, 'parse_status'),
    created_at: string(data.created_at, 'created_at'),
  }
}

export function assertSourceStatusResponse(value: unknown): SourceStatusResponse {
  const data = record(value, 'source')
  return {
    source_id: string(data.source_id, 'source_id'),
    parse_status: string(data.parse_status, 'parse_status'),
    retry_count: integer(data.retry_count, 'retry_count'),
    parse_error: data.parse_error === null ? null : string(data.parse_error, 'parse_error'),
  }
}

export function assertSourceDetailResponse(value: unknown): SourceDetailResponse {
  const data = record(value, 'source result')
  return {
    ...assertSourceStatusResponse(data),
    parsed_result: data.parsed_result === null ? null : record(data.parsed_result, 'parsed_result'),
  }
}

function knowledgeNode(value: unknown): KnowledgePointNode {
  const data = record(value, 'knowledge node')
  return {
    id: string(data.id, 'id'),
    title: string(data.title, 'title'),
    full_title: string(data.full_title, 'full_title'),
    level: integer(data.level, 'level'),
    children: array(data.children, 'children').map(knowledgeNode),
  }
}

export function assertSourceTreeResponse(value: unknown): SourceTreeResponse {
  const data = record(value, 'knowledge tree')
  return {
    sources: array(data.sources, 'sources').map((value) => {
      const source = record(value, 'source tree')
      return {
        source_id: string(source.source_id, 'source_id'),
        source_name: string(source.source_name, 'source_name'),
        points: array(source.points, 'points').map(knowledgeNode),
      }
    }),
  }
}
