import { afterEach, describe, expect, it, vi } from 'vitest'
import { createAgentSession, generateSummaryDraft, getAgentHistory, submitAgentChat, subscribeAgentRun } from './agent'
import { applyAgentEvent } from '../features/agent/events'
import type { AgentEvent, ChatMessage } from '../features/agent/types'

afterEach(() => vi.unstubAllGlobals())
function streamResponse(text: string, step = 1) {
  let seq = 0
  const bytes = new TextEncoder().encode(text.replace(/(^|\n)(event:)/g, (_, prefix, field) => `${prefix}id: ${++seq}\n${field}`))
  let offset = 0
  return new Response(new ReadableStream({ pull(controller) { if (offset >= bytes.length) return controller.close(); controller.enqueue(bytes.slice(offset, offset + step)); offset += step } }), { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } })
}
describe('agent API', () => {
  it('sends an attachment without adding a message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ run_id: 'r1' }, { status: 202 })))
    const file = new File(['内容'], '笔记.md', { type: 'text/markdown' })
    await submitAgentChat('abc', 'turn-1', '', file)
    const body = vi.mocked(fetch).mock.calls[0]?.[1]?.body as FormData
    expect(body.get('message')).toBe('')
    expect(body.get('file')).toBe(file)
  })
  it('parses arbitrary byte chunks, multiple frames, CRLF and multibyte text', async () => {
    const frames = 'event: agent_started\r\ndata: {}\r\n\r\nevent: tool_started\r\ndata: {"tool":"检索","call_id":"1"}\r\n\r\nevent: tool_completed\r\ndata: {"tool":"检索","call_id":"1","ok":false}\r\n\r\nevent: message_delta\r\ndata: {"content":"你好"}\r\n\r\nevent: agent_completed\r\ndata: {"final_response":"你好"}\r\n\r\n'
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(streamResponse(frames)))
    const answer: ChatMessage = { role: 'assistant', content: '', status: 'running', tools: [] }
    await subscribeAgentRun('r1', (event: AgentEvent) => applyAgentEvent(answer, event))
    expect(answer).toMatchObject({ content: '你好', status: 'complete', tools: [{ id: '1', status: 'failed' }] })
    expect(vi.mocked(fetch).mock.calls[0]?.[0]).toContain('/runs/r1/events?after_seq=0')
  })
  it('shows a summary proposal without generating a draft until explicitly requested', async () => {
    const frames = 'event: summary_proposal\ndata: {"proposal_id":"p/1","message_id":"m1"}\n\nevent: agent_completed\ndata: {"final_response":"会话总结"}\n\n'
    const draft = { task_id: 't1', markdown: '# 分类\n\n## 知识点', revision: 1, status: 'awaiting_review', error: null, confirmed_revision: null }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(streamResponse(frames)).mockResolvedValueOnce(new Response(JSON.stringify({ draft }))))
    const answer: ChatMessage = { role: 'assistant', content: '', status: 'running' }
    await subscribeAgentRun('r1', (event) => applyAgentEvent(answer, event))
    expect(answer).toMatchObject({ message_id: 'm1', summary_proposal: { proposal_id: 'p/1' }, status: 'complete' })
    expect(answer.draft).toBeUndefined()
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(await generateSummaryDraft('s1', 'p/1')).toEqual(draft)
    expect(vi.mocked(fetch).mock.calls[1]?.[0]).toContain('/summary-proposals/p%2F1/draft')
    expect(vi.mocked(fetch).mock.calls[1]?.[1]?.method).toBe('POST')
  })
  it('shows a draft-generation failure without treating it as a saved draft', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ draft: null, status: 'failed', error: '请从原总结重试' }))))
    await expect(generateSummaryDraft('s1', 'p1')).rejects.toThrow('请从原总结重试')
  })
  it('retains partial text on agent failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(streamResponse('event: message_delta\ndata: {"content":"部分"}\n\nevent: agent_error\ndata: {"code":"AGENT_ERROR","message":"失败"}\n\n', 7)))
    const answer: ChatMessage = { role: 'assistant', content: '', status: 'running' }
    await subscribeAgentRun('r1', (event: AgentEvent) => applyAgentEvent(answer, event))
    expect(answer).toMatchObject({ content: '部分', status: 'failed', error: '失败' })
  })
  it('reconnects after the last applied event and skips duplicate replay', async () => {
    const response = (content: string) => new Response(content, { headers: { 'Content-Type': 'text/event-stream' } })
    const first = 'id: 1\nevent: message_delta\ndata: {"content":"前半"}\n\n'
    const fetch = vi.fn().mockResolvedValueOnce(response(first)).mockResolvedValueOnce(response(first +
      'id: 2\nevent: message_delta\ndata: {"content":"后半"}\n\nid: 3\nevent: agent_completed\ndata: {"message_id":"m1"}\n\n'))
    vi.stubGlobal('fetch', fetch)
    const answer: ChatMessage = { role: 'assistant', content: '' }
    await subscribeAgentRun('r1', event => applyAgentEvent(answer, event))
    expect(fetch.mock.calls[1]?.[0]).toContain('after_seq=1')
    expect(answer).toMatchObject({ content: '前半后半', message_id: 'm1', status: 'complete' })
  })
  it('handles HTTP validation and service errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response('{}', { status: 422 })).mockResolvedValueOnce(new Response(JSON.stringify({ message: '不可用' }), { status: 503 })))
    await expect(submitAgentChat('abc', 'turn-1', 'q')).rejects.toThrow('输入内容无效')
    await expect(submitAgentChat('abc', 'turn-1', 'q')).rejects.toThrow('不可用')
  })
  it('loads empty history using encoded id and preserves errors', async () => {
    const session = { session_id: 'a/b', title: null, created_at: '2026-11-15T00:00:00Z', updated_at: '2026-11-15T00:00:00Z' }
    const history = { ...session, has_more: false, next_cursor: null, messages: [{ message_id: 'm1', turn_id: 't1', role: 'user', content: '问题', created_at: '2026-11-15T00:00:00Z' }] }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(history))).mockResolvedValueOnce(new Response('{}', { status: 404 })))
    expect(await getAgentHistory('a/b')).toEqual(history)
    expect(vi.mocked(fetch).mock.calls[0]?.[0]).toContain('a%2Fb')
    await expect(getAgentHistory('a/b')).rejects.toThrow('404')
  })
  it('requests older history with the supplied cursor and validates pagination', async () => {
    const session = { session_id: 's1', title: null, created_at: '2026-11-15T00:00:00Z', updated_at: '2026-11-15T00:00:00Z' }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({ ...session, messages: [], has_more: true, next_cursor: 'older' }))).mockResolvedValueOnce(new Response(JSON.stringify({ ...session, messages: [], has_more: true, next_cursor: null }))))
    expect((await getAgentHistory('s1', undefined, 'before/id')).next_cursor).toBe('older')
    expect(vi.mocked(fetch).mock.calls[0]?.[0]).toContain('limit=30&before_id=before%2Fid')
    await expect(getAgentHistory('s1')).rejects.toThrow('格式无效')
  })
  it('creates a session through the backend', async () => {
    const session = { session_id: 's1', title: null, created_at: '2026-11-15T00:00:00Z', updated_at: '2026-11-15T00:00:00Z' }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(session), { status: 201 })))
    expect(await createAgentSession()).toEqual(session)
    expect(vi.mocked(fetch).mock.calls[0]?.[1]).toMatchObject({ method: 'POST', body: '{}' })
  })
})
