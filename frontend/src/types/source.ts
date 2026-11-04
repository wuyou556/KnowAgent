import type { ParseStatus } from './api'

export interface UploadResponse {
  success: boolean
  message: string
  source_id: string
  filename: string
  size: number
  content_hash: string
  parse_status: ParseStatus
  created_at: string
}

export interface SourceStatusResponse {
  source_id: string
  parse_status: ParseStatus
  retry_count: number
  parse_error: string | null
}

export interface SourceDetailResponse extends SourceStatusResponse {
  parsed_result: Record<string, unknown> | null
}

/** The only fields accepted by the backend confirm endpoint. */
export interface ConfirmRequest {
  major_points: Array<{
    title: string
    children: Array<{
      title: string
      children: Array<{
        title: string
        content: string
      }>
    }>
  }>
}

/** The list endpoint uses `status`, while single-source endpoints use `parse_status`. */
export interface SourceListItem {
  source_id: string
  filename: string
  status: ParseStatus
  created_at: string
}

export interface SourceListResponse {
  items: SourceListItem[]
  total: number
  page: number
  page_size: number
}

export interface SourceListQuery {
  page?: number
  page_size?: number
}
