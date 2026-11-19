import { readRequest } from './client'
import { apiPaths } from './paths'
import { assertKnowledgeTreeResponse, assertKnowledgePointDetail } from './responseGuards'
import type { KnowledgeTreeResponse, KnowledgePointDetail } from '../types/knowledge'
export interface KnowledgeRequestOptions { signal?: AbortSignal }
export async function getKnowledgeTree(options: KnowledgeRequestOptions = {}): Promise<KnowledgeTreeResponse> {
  return assertKnowledgeTreeResponse(await readRequest({ url: apiPaths.knowledgePoints, signal: options.signal }))
}
export async function getKnowledgePoint(id: string, options: KnowledgeRequestOptions = {}): Promise<KnowledgePointDetail> {
  return assertKnowledgePointDetail(await readRequest({ url: apiPaths.knowledgePoint(id), signal: options.signal }))
}
