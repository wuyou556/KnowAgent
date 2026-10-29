import { readRequest } from './client'
import { apiPaths } from './paths'
import { assertSourceTreeResponse } from './responseGuards'
import type { SourceTreeResponse } from '../types/knowledge'

export interface KnowledgeRequestOptions {
  signal?: AbortSignal
}

export async function getKnowledgeTree(
  options: KnowledgeRequestOptions = {},
): Promise<SourceTreeResponse> {
  const data = await readRequest({
    url: apiPaths.knowledgePoints,
    signal: options.signal,
  })

  return assertSourceTreeResponse(data)
}
