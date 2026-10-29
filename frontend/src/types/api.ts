export type KnownParseStatus =
  | 'pending'
  | 'parsing'
  | 'awaiting_confirm'
  | 'confirmed'
  | 'rejected'
  | 'failed'

export type ParseStatus = KnownParseStatus | (string & {})

export interface ApiErrorPayload {
  success?: false
  error_code?: string
  message?: string
  detail?: string | ValidationErrorItem[]
  existing_filename?: string
}

export interface ValidationErrorItem {
  loc?: Array<string | number>
  msg?: string
  type?: string
  [key: string]: unknown
}
