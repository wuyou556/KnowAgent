import axios from 'axios'

export type ApiErrorKind =
  | 'business'
  | 'validation'
  | 'http'
  | 'network'
  | 'timeout'
  | 'cancelled'
  | 'invalid_response'
  | 'unknown'

export interface ValidationIssue {
  location: Array<string | number>
  message: string
  type?: string
}

interface ApiErrorOptions {
  message: string
  kind: ApiErrorKind
  status?: number
  code?: string
  details?: string
  existingFilename?: string
  validationIssues?: ValidationIssue[]
}

/** Only safe presentation metadata crosses the request boundary; no raw response/config. */
export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly status?: number
  readonly code?: string
  readonly details?: string
  readonly existingFilename?: string
  readonly validationIssues: ValidationIssue[]

  constructor(options: ApiErrorOptions) {
    super(options.message)
    this.name = 'ApiError'
    this.kind = options.kind
    this.status = options.status
    this.code = options.code
    this.details = options.details
    this.existingFilename = options.existingFilename
    this.validationIssues = options.validationIssues ?? []
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Ignore debug pages and tracebacks even when accidentally placed in a JSON field. */
export function safeText(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined
  const text = value.trim()
  if (!text || /<\/?[a-z][^>]*>|traceback\b|\bFile ".+", line \d+/i.test(text)) return undefined
  return text.length > 1_000 ? `${text.slice(0, 1_000)}…` : text
}

function validationIssues(detail: unknown): ValidationIssue[] {
  if (!Array.isArray(detail)) return []
  return detail.flatMap((item: unknown): ValidationIssue[] => {
    if (!isRecord(item)) return []
    const message = safeText(item.msg)
    if (!message) return []
    const location = Array.isArray(item.loc)
      ? item.loc.filter((part: unknown): part is string | number =>
        (typeof part === 'string' && safeText(part) !== undefined)
        || (typeof part === 'number' && Number.isFinite(part)),
      )
      : []
    return [{ location, message, type: safeText(item.type) }]
  })
}

function fallbackMessage(status: number): string {
  switch (status) {
    case 404: return '请求的资源不存在'
    case 409: return '请求与现有数据冲突'
    case 413: return '上传内容超过服务端允许的大小'
    case 422: return '请求参数无效'
    default: return status >= 500 ? '服务端发生错误，请稍后重试' : `请求失败（HTTP ${status}）`
  }
}

export function isBusinessFailure(data: unknown): boolean {
  return isRecord(data) && data.success === false
}

export function responseToApiError(data: unknown, status: number): ApiError {
  const payload = isRecord(data) ? data : undefined
  const issues = status === 422 ? validationIssues(payload?.detail) : []
  const details = safeText(payload?.detail) || (issues.length
    ? issues.map((issue) => `${issue.location.length ? `${issue.location.join('.')}: ` : ''}${issue.message}`).join('；')
    : undefined)
  const isBusiness = isBusinessFailure(data)
  return new ApiError({
    kind: isBusiness ? 'business' : status === 422 ? 'validation' : 'http',
    status,
    code: safeText(payload?.error_code),
    message: safeText(payload?.message) || (status === 422 && details ? `请求参数无效：${details}` : details) || (isBusiness ? '业务请求失败' : fallbackMessage(status)),
    details,
    existingFilename: safeText(payload?.existing_filename),
    validationIssues: issues,
  })
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  if (axios.isCancel(error) || (axios.isAxiosError(error) && error.code === 'ERR_CANCELED')) {
    return new ApiError({ message: '请求已取消', kind: 'cancelled' })
  }
  if (!axios.isAxiosError<unknown>(error)) {
    return new ApiError({ message: '发生未知请求错误', kind: 'unknown' })
  }
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return new ApiError({ message: '请求超时，请先查询状态再决定是否继续', kind: 'timeout' })
  }
  if (!error.response) {
    return new ApiError({ message: '无法连接到服务，请检查网络或后端服务状态', kind: 'network' })
  }
  return responseToApiError(error.response.data, error.response.status)
}
