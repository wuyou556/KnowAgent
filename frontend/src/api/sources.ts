import { readRequest, writeRequest } from './client'
import { apiPaths } from './paths'
import { assertSourceDetailResponse, assertSourceListResponse, assertSourceStatusResponse } from './responseGuards'
import type { ConfirmRequest, SourceDetailResponse, SourceListQuery, SourceListResponse, SourceStatusResponse } from '../types/source'

export interface SourceRequestOptions {
  signal?: AbortSignal
}

export async function getSourceStatus(
  sourceId: string,
  options: SourceRequestOptions = {},
): Promise<SourceStatusResponse> {
  const data = await readRequest({
    url: apiPaths.sourceStatus(sourceId),
    signal: options.signal,
  })

  return assertSourceStatusResponse(data)
}

export async function getSourceResult(
  sourceId: string,
  options: SourceRequestOptions = {},
): Promise<SourceDetailResponse> {
  const data = await readRequest({
    url: apiPaths.sourceResult(sourceId),
    signal: options.signal,
  })

  return assertSourceDetailResponse(data)
}

export async function confirmSource(
  sourceId: string,
  payload: ConfirmRequest,
  options: SourceRequestOptions = {},
): Promise<SourceStatusResponse> {
  const data = await writeRequest({
    url: apiPaths.sourceConfirm(sourceId),
    data: payload,
    signal: options.signal,
  })

  return assertSourceStatusResponse(data)
}

export async function rejectSource(
  sourceId: string,
  options: SourceRequestOptions = {},
): Promise<SourceStatusResponse> {
  const data = await writeRequest({
    url: apiPaths.sourceReject(sourceId),
    signal: options.signal,
  })

  return assertSourceStatusResponse(data)
}

export async function getSourceList(
  query: SourceListQuery = {},
  options: SourceRequestOptions = {},
): Promise<SourceListResponse> {
  const data = await readRequest({
    url: apiPaths.sources,
    params: { page: query.page ?? 1, page_size: query.page_size ?? 20 },
    signal: options.signal,
  })
  return assertSourceListResponse(data)
}
