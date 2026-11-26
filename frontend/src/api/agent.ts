import { auth, invalidateAuth } from '../features/auth/session'
import type { AgentEvent, AgentSession, AgentSessionListItem, AgentSessionListResponse, HistoryResponse } from '../features/agent/types'

const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

async function authenticatedFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const generation = auth.generation
  const response = await fetch(input, init)
  if (response.status === 401 && generation === auth.generation) invalidateAuth(true)
  return response
}

export class AgentApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message)
    this.name = 'AgentApiError'
  }
}

async function checkResponse(response: Response): Promise<void> {
  if (response.ok) return
  const body: unknown = await response.json().catch(() => null)
  const message = body && typeof body === 'object' && 'message' in body && typeof body.message === 'string' ? body.message : ''
  if (response.status === 422) throw new AgentApiError(response.status, '输入内容无效，请检查后重试。')
  throw new AgentApiError(response.status, message || `请求失败（${response.status}），请稍后重试。`)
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

export async function getAgentHistory(sessionId: string, signal?: AbortSignal, beforeId?: string): Promise<HistoryResponse> {
  const query = new URLSearchParams({ limit: '30' })
  if (beforeId) query.set('before_id', beforeId)
  const response = await authenticatedFetch(`${baseUrl}/agent/sessions/${encodeURIComponent(sessionId)}/messages?${query}`, { headers: { Accept: 'application/json' }, signal })
  await checkResponse(response)
  const data: unknown = await response.json()
  if (!data || typeof data !== 'object' || !isSession(data) || data.session_id !== sessionId || !('has_more' in data) || typeof data.has_more !== 'boolean' || !('next_cursor' in data) || (data.has_more ? typeof data.next_cursor !== 'string' || !data.next_cursor : data.next_cursor !== null) || !('messages' in data) || !Array.isArray(data.messages) || !data.messages.every((item: unknown) => {
    if (!item || typeof item !== 'object') return false
    const message = item as Record<string, unknown>
    return typeof message.message_id === 'string' && typeof message.turn_id === 'string' && (message.role === 'user' || message.role === 'assistant') && typeof message.content === 'string' && typeof message.created_at === 'string'
  })) throw new Error('会话历史响应格式无效。')
  return data as HistoryResponse
}

function parseFrame(frame: string): AgentEvent | null {
  let type = ''
  const lines: string[] = []
  for (const line of frame.split(/\r\n|\r|\n/)) {
    if (!line || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    let value = colon < 0 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') type = value
    if (field === 'data') lines.push(value)
  }
  if (!type || !lines.length) return null
  if (!['agent_started', 'message_delta', 'tool_started', 'tool_completed', 'agent_completed', 'agent_error'].includes(type)) return null
  const data: unknown = JSON.parse(lines.join('\n'))
  if (!data || typeof data !== 'object') throw new Error('收到无效的聊天事件。')
  const d = data as Record<string, unknown>
  const valid = type === 'agent_started' || (type === 'message_delta' && typeof d.content === 'string') || (type === 'agent_completed' && typeof d.final_response === 'string') || (type === 'agent_error' && typeof d.code === 'string' && typeof d.message === 'string') || (type === 'tool_started' && typeof d.tool === 'string' && typeof d.call_id === 'string') || (type === 'tool_completed' && typeof d.tool === 'string' && typeof d.call_id === 'string' && typeof d.ok === 'boolean')
  if (!valid) throw new Error('收到无效的聊天事件。')
  return { type, data } as AgentEvent
}

export async function streamAgentChat(sessionId: string, turnId: string, message: string, onEvent: (event: AgentEvent) => void, signal?: AbortSignal): Promise<void> {
  const response = await authenticatedFetch(`${baseUrl}/agent/chat`, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify({ session_id: sessionId, turn_id: turnId, message }), signal })
  await checkResponse(response)
  if (!response.body || !response.headers.get('content-type')?.toLowerCase().startsWith('text/event-stream')) throw new Error('服务端未返回有效的事件流。')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let terminal = false
  try {
    while (!terminal) {
      const { done, value } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      let match: RegExpExecArray | null
      while ((match = /\r\n\r\n|\r\r|\n\n/.exec(buffer))) {
        const frame = buffer.slice(0, match.index)
        buffer = buffer.slice(match.index + match[0].length)
        const event = parseFrame(frame)
        if (!event) continue
        onEvent(event)
        if (event.type === 'agent_completed' || event.type === 'agent_error') { terminal = true; break }
      }
      if (done) break
    }
    if (!terminal) throw new Error('连接已中断，未收到完成事件。')
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
