import type { AxiosProgressEvent } from 'axios'

import { writeRequest } from './client'
import { apiPaths } from './paths'
import { assertUploadResponse } from './responseGuards'
import type { UploadResponse } from '../types/source'

export interface UploadProgress {
  loaded: number
  total?: number
  percentage?: number
}

export interface UploadMarkdownOptions {
  signal?: AbortSignal
  onProgress?: (progress: UploadProgress) => void
}

function mapProgress(event: AxiosProgressEvent): UploadProgress {
  const total = typeof event.total === 'number' ? event.total : undefined
  const percentage = typeof event.progress === 'number'
    ? Math.round(event.progress * 100)
    : total && total > 0
      ? Math.round((event.loaded / total) * 100)
      : undefined

  return { loaded: event.loaded, total, percentage }
}

export async function uploadMarkdown(
  file: File,
  options: UploadMarkdownOptions = {},
): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)

  const data = await writeRequest({
    url: apiPaths.uploadMarkdown,
    data: formData,
    signal: options.signal,
    onUploadProgress: options.onProgress
      ? (event) => options.onProgress?.(mapProgress(event))
      : undefined,
  })

  return assertUploadResponse(data)
}
