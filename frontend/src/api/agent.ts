import { auth, invalidateAuth } from '../features/auth/session'
import type { AgentEvent, AgentRun, HistoryMessage, AgentSession, AgentSessionListItem, AgentSessionListResponse, HistoryResponse, ImportItemEdit, MessageDraft } from '../features/agent/types'

const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

async function authenticatedFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const generation = auth.generation
  const response = await fetch(input, init)
  if (response.status === 401 && generation === auth.generation) invalidateAuth(true)
  return response
}

export class AgentApiError extends Error {
  constructor(public readonly status: number, message: string, public readonly code?: string) {
    super(message)
    this.name = 'AgentApiError'
  }
}

async function checkResponse(response: Response): Promise<void> {
  if (response.ok) return
  const body: unknown = await response.json().catch(() => null)
  const message = body && typeof body === 'object' && 'message' in body && typeof body.message === 'string' ? body.message : ''
  const code = body && typeof body === 'object' && 'error_code' in body && typeof body.error_code === 'string' ? body.error_code : undefined
  if (response.status === 422) throw new AgentApiError(response.status, '输入内容无效，请检查后重试。')
  throw new AgentApiError(response.status, message || `请求失败（${response.status}），请稍后重试。`, code)
}

function isSession(value: unknown): value is AgentSession {
  if (!value || typeof value !== 'object') return false
  const item = value as Record<string, unknown>
  return typeof item.session_id === 'string' && (item.title === null || typeof item.title === 'string') && typeof item.created_at === 'string' && typeof item.updated_at === 'string'
}

function isSessionListItem(value: unknown): value is AgentSessionListItem {
  if (!isSession(value)) return false
  const item = value as unknown as Record<string, unknown>
  return (item.last_message_preview === null || typeof item.last_message_preview === 'string') && (item.last_message_at === null || typeof item.last_message_at === 'string')
}

function isMessageDraft(value: unknown): value is MessageDraft {
  if (!value || typeof value !== 'object') return false
  const draft = value as Record<string, unknown>
  return typeof draft.task_id === 'string' && typeof draft.markdown === 'string' && Number.isInteger(draft.revision)
    && typeof draft.status === 'string' && ['awaiting_review', 'importing', 'completed', 'failed', 'cancelled'].includes(draft.status)
    && (draft.error === null || typeof draft.error === 'string') && (draft.confirmed_revision === null || Number.isInteger(draft.confirmed_revision))
}

function isHistoryMessage(value: unknown): value is HistoryMessage {
  if (!value || typeof value !== 'object') return false
  const item = value as Record<string, unknown>
  if (typeof item.message_id !== 'string' || typeof item.turn_id !== 'string' || (item.role !== 'user' && item.role !== 'assistant') || typeof item.content !== 'string' || typeof item.created_at !== 'string') return false
  if (!(item.attachment === undefined || item.attachment === null || (typeof item.attachment === 'object' && item.attachment !== null && typeof (item.attachment as Record<string, unknown>).filename === 'string' && typeof (item.attachment as Record<string, unknown>).size === 'number'))) return false
  if (item.content_parts !== undefined && item.content_parts !== null) {
    if (!Array.isArray(item.content_parts) || !item.content_parts.every((part: unknown) => {
      if (!part || typeof part !== 'object' || !('type' in part)) return false
      if (part.type === 'text') return 'text' in part && typeof part.text === 'string'
      return part.type === 'image' && 'attachment_id' in part && typeof part.attachment_id === 'string'
    })) return false
  }
  if (item.draft != null && !isMessageDraft(item.draft)) return false
  const proposal = item.summary_proposal
  if (proposal != null && (typeof proposal !== 'object' || !('proposal_id' in proposal) || typeof proposal.proposal_id !== 'string')) return false
  return true
}

export async function getAgentSessions(page = 1, pageSize = 20, signal?: AbortSignal): Promise<AgentSessionListResponse> {
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions?${query.toString()}`, { headers: { Accept: 'application/json' }, signal })
  await checkResponse(response)
  const data: unknown = await response.json()
  if (!data || typeof data !== 'object') throw new Error('会话列表响应格式无效。')
  const body = data as Record<string, unknown>
  if (!Array.isArray(body.items) || !body.items.every(isSessionListItem) || !Number.isInteger(body.total) || !Number.isInteger(body.page) || !Number.isInteger(body.page_size)) throw new Error('会话列表响应格式无效。')
  return data as AgentSessionListResponse
}

export async function createAgentSession(title?: string, signal?: AbortSignal): Promise<AgentSession> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(title === undefined ? {} : { title }),
    signal,
  })
  await checkResponse(response)
  const data: unknown = await response.json()
  if (!isSession(data)) throw new Error('会话创建响应格式无效。')
  return data
}

export function agentMessageImageUrl(sessionId: string, messageId: string): string {
  return `${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(messageId)}/image`
}

export async function deleteAgentSession(sessionId: string, signal?: AbortSignal): Promise<void> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE', signal })
  await checkResponse(response)
}

export async function generateSummaryDraft(sessionId: string, proposalId: string): Promise<MessageDraft> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/summary-proposals/${encodeURIComponent(proposalId)}/draft`, {
    method: 'POST', headers: { Accept: 'application/json' },
  })
  await checkResponse(response)
  const value: unknown = await response.json()
  if (!value || typeof value !== 'object' || !('draft' in value)) throw new Error('草稿响应格式无效。')
  if (!isMessageDraft(value.draft)) {
    const error = 'error' in value && typeof value.error === 'string' ? value.error : '会话草稿暂时无法生成。'
    throw new Error(error)
  }
  return value.draft
}

export function agentDraftSourceUrl(sessionId: string, taskId: string): string {
  return `${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/import-tasks/${encodeURIComponent(taskId)}/source`
}

export async function getAgentDraft(sessionId: string, taskId: string, signal?: AbortSignal): Promise<MessageDraft> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/import-tasks/${encodeURIComponent(taskId)}`, { signal })
  await checkResponse(response)
  const result = await response.json()
  if (!isMessageDraft(result.draft)) throw new Error('草稿不可用。')
  return result.draft
}

export async function confirmAgentDraft(sessionId: string, messageId: string, revision: number, signal?: AbortSignal): Promise<{ markdown: string; revision: number; status: string; error: string | null; confirmed_revision: number | null }> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/import-tasks/${encodeURIComponent(messageId)}/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ revision }),
    signal,
  })
  await checkResponse(response)
  const value: unknown = await response.json()
  if (!value || typeof value !== 'object' || !('draft' in value) || !value.draft || typeof value.draft !== 'object') throw new Error('草稿响应格式无效。')
  const draft = value.draft as Record<string, unknown>
  if (typeof draft.markdown !== 'string' || !Number.isInteger(draft.revision) || typeof draft.status !== 'string' || !(draft.error === null || typeof draft.error === 'string') || !(draft.confirmed_revision === null || Number.isInteger(draft.confirmed_revision))) throw new Error('草稿响应格式无效。')
  return { markdown: draft.markdown, revision: draft.revision as number, status: draft.status, error: draft.error as string | null, confirmed_revision: draft.confirmed_revision as number | null }
}

export async function updateAgentDraft(sessionId: string, messageId: string, content: string | ImportItemEdit[], revision: number, signal?: AbortSignal): Promise<MessageDraft> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/import-tasks/${encodeURIComponent(messageId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(typeof content === 'string' ? { markdown: content, revision } : { items: content, revision }),
    signal,
  })
  await checkResponse(response)
  const value: unknown = await response.json()
  if (!value || typeof value !== 'object' || !('draft' in value) || !value.draft || typeof value.draft !== 'object') throw new Error('草稿响应格式无效。')
  if (!isMessageDraft(value.draft)) throw new Error('草稿响应格式无效。')
  return value.draft
}

export async function getAgentHistory(sessionId: string, signal?: AbortSignal, beforeId?: string): Promise<HistoryResponse> {
  const query = new URLSearchParams({ limit: '30' })
  if (beforeId) query.set('before_id', beforeId)
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/messages?${query}`, { headers: { Accept: 'application/json' }, signal })
  await checkResponse(response)
  const data: unknown = await response.json()
  if (!data || typeof data !== 'object' || !isSession(data) || data.session_id !== sessionId || !('has_more' in data) || typeof data.has_more !== 'boolean' || !('next_cursor' in data) || (data.has_more ? typeof data.next_cursor !== 'string' || !data.next_cursor : data.next_cursor !== null) || !('messages' in data) || !Array.isArray(data.messages) || !data.messages.every(isHistoryMessage)) throw new Error('会话历史响应格式无效。')
  return data as HistoryResponse
}

function parseFrame(frame: string): { seq: number; event: AgentEvent } | null {
  let seq = 0
  let type = ''
  const lines: string[] = []
  for (const line of frame.split(/\r\n|\r|\n/)) {
    if (!line || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    let value = colon < 0 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'id') seq = Number(value)
    if (field === 'event') type = value
    if (field === 'data') lines.push(value)
  }
  if (!type || !lines.length) return null
  if (!['agent_started', 'message_delta', 'tool_started', 'tool_completed', 'summary_proposal', 'draft_ready', 'agent_completed', 'agent_error'].includes(type)) return null
  const data: unknown = JSON.parse(lines.join('\n'))
  if (!data || typeof data !== 'object') throw new Error('收到无效的聊天事件。')
  const d = data as Record<string, unknown>
  const valid = (type === 'agent_started' && (d.message_id === undefined || typeof d.message_id === 'string')) || (type === 'message_delta' && typeof d.content === 'string') || (type === 'summary_proposal' && typeof d.proposal_id === 'string' && typeof d.message_id === 'string') || (type === 'draft_ready' && (d.task_id === undefined || typeof d.task_id === 'string') && (d.message_id === undefined || typeof d.message_id === 'string') && (d.revision === undefined || Number.isInteger(d.revision)) && (d.status === undefined || typeof d.status === 'string') && (d.draft_markdown === undefined || typeof d.draft_markdown === 'string')) || (type === 'agent_completed' && (typeof d.final_response === 'string' || typeof d.message_id === 'string')) || (type === 'agent_error' && typeof d.code === 'string' && typeof d.message === 'string' && (d.draft_task_id === undefined || typeof d.draft_task_id === 'string')) || (type === 'tool_started' && typeof d.tool === 'string' && typeof d.call_id === 'string') || (type === 'tool_completed' && typeof d.tool === 'string' && typeof d.call_id === 'string' && typeof d.ok === 'boolean')
  if (!valid) throw new Error('收到无效的聊天事件。')
  if (!Number.isSafeInteger(seq) || seq <= 0) throw new Error('聊天事件缺少有效游标。')
  return { seq, event: { type, data } as AgentEvent }
}

export async function submitAgentChat(sessionId: string, turnId: string, message: string, file?: File, signal?: AbortSignal, retryRunId?: string): Promise<AgentRun> {
  const init: RequestInit = { method: 'POST', headers: { Accept: 'application/json' }, signal }
  if (file) {
    const data = new FormData()
    data.set('session_id', sessionId); data.set('turn_id', turnId); data.set('message', message); data.set('file', file)
    if (retryRunId) data.set('retry_run_id', retryRunId)
    init.body = data
  } else {
    init.headers = { 'Content-Type': 'application/json', Accept: 'application/json' }
    init.body = JSON.stringify({ session_id: sessionId, turn_id: turnId, message, retry_run_id: retryRunId })
  }
  const response = await authenticatedFetch(`${baseUrl}/agent/chat`, init)
  await checkResponse(response)
  return await response.json() as AgentRun
}

export async function getLatestAgentRun(sessionId: string, signal?: AbortSignal): Promise<AgentRun | null> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/run`, { signal })
  await checkResponse(response)
  return await response.json() as AgentRun | null
}

export async function getAgentMessage(sessionId: string, messageId: string, signal?: AbortSignal): Promise<HistoryMessage> {
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(messageId)}`, { signal })
  await checkResponse(response)
  const message: unknown = await response.json()
  if (!isHistoryMessage(message)) throw new Error('消息响应格式无效。')
  return message
}

async function readRunEvents(runId: string, cursor: number, apply: (seq: number, event: AgentEvent) => void, signal?: AbortSignal): Promise<boolean> {
  const response = await authenticatedFetch(`${baseUrl}/agent/runs/${encodeURIComponent(runId)}/events?after_seq=${cursor}`, {
    headers: { Accept: 'text/event-stream' }, signal,
  })
  await checkResponse(response)
  if (!response.body || !response.headers.get('content-type')?.toLowerCase().startsWith('text/event-stream')) throw new Error('服务端未返回有效的事件流。')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      signal?.throwIfAborted()
      buffer += decoder.decode(value, { stream: !done })
      let match: RegExpExecArray | null
      while ((match = /\r\n\r\n|\r\r|\n\n/.exec(buffer))) {
        const frame = buffer.slice(0, match.index)
        buffer = buffer.slice(match.index + match[0].length)
        const parsed = parseFrame(frame)
        if (!parsed || parsed.seq <= cursor) continue
        if (parsed.seq !== cursor + 1) return false
        apply(parsed.seq, parsed.event)
        cursor = parsed.seq
        if (parsed.event.type === 'agent_completed' || parsed.event.type === 'agent_error') return true
      }
      if (done) return false
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

async function waitToRetry(ms: number, signal?: AbortSignal): Promise<void> {
  signal?.throwIfAborted()
  await new Promise<void>((resolve, reject) => {
    const id = setTimeout(() => { signal?.removeEventListener('abort', abort); resolve() }, ms)
    function abort() { clearTimeout(id); reject(signal?.reason) }
    signal?.addEventListener('abort', abort, { once: true })
  })
}

export async function subscribeAgentRun(runId: string, onEvent: (event: AgentEvent) => void, signal?: AbortSignal): Promise<void> {
  let cursor = 0
  let failures = 0
  while (true) {
    signal?.throwIfAborted()
    const previous = cursor
    try {
      if (await readRunEvents(runId, cursor, (seq, event) => { onEvent(event); cursor = seq }, signal)) return
    } catch (error) {
      signal?.throwIfAborted()
      if (error instanceof AgentApiError && error.status < 500) throw error
    }
    failures = cursor > previous ? 0 : failures + 1
    if (failures >= 5) throw new Error('暂时无法恢复连接，请重新连接查看结果。')
    await waitToRetry(Math.min(500 * 2 ** failures, 5000), signal)
  }
}
