import { readRequest, writeRequest } from './client'
import { apiPaths } from './paths'
import { assertSourceDetailResponse, assertSourceStatusResponse } from './responseGuards'
import type { ConfirmRequest, SourceDetailResponse, SourceStatusResponse } from '../types/source'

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
