import { afterEach, describe, expect, it, vi } from 'vitest'
import { getAgentHistory, streamAgentChat } from './agent'
import { applyAgentEvent } from '../features/agent/events'
import type { ChatMessage } from '../features/agent/types'

afterEach(() => vi.unstubAllGlobals())
function streamResponse(text: string, step = 1) {
  const bytes = new TextEncoder().encode(text)
  let offset = 0
  return new Response(new ReadableStream({ pull(controller) { if (offset >= bytes.length) return controller.close(); controller.enqueue(bytes.slice(offset, offset + step)); offset += step } }), { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } })
}
describe('agent API', () => {
  it('parses arbitrary byte chunks, multiple frames, CRLF and multibyte text', async () => {
    const frames = 'event: agent_started\r\ndata: {}\r\n\r\nevent: tool_started\r\ndata: {"tool":"检索","call_id":"1"}\r\n\r\nevent: tool_completed\r\ndata: {"tool":"检索","call_id":"1","ok":false}\r\n\r\nevent: message_delta\r\ndata: {"content":"你好"}\r\n\r\nevent: agent_completed\r\ndata: {"final_response":"你好"}\r\n\r\n'
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(streamResponse(frames)))
    const answer: ChatMessage = { role: 'assistant', content: '', status: 'running', tools: [] }
    await streamAgentChat('abc', '问题', (event) => applyAgentEvent(answer, event))
    expect(answer).toMatchObject({ content: '你好', status: 'complete', tools: [{ id: '1', status: 'failed' }] })
    expect(vi.mocked(fetch).mock.calls[0]?.[1]).toMatchObject({ method: 'POST', body: JSON.stringify({ session_id: 'abc', message: '问题' }) })
  })
  it('retains partial text on agent failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(streamResponse('event: message_delta\ndata: {"content":"部分"}\n\nevent: agent_error\ndata: {"code":"AGENT_ERROR","message":"失败"}\n\n', 7)))
    const answer: ChatMessage = { role: 'assistant', content: '', status: 'running' }
    await streamAgentChat('abc', 'q', (event) => applyAgentEvent(answer, event))
    expect(answer).toMatchObject({ content: '部分', status: 'failed', error: '失败' })
  })
  it('rejects EOF without terminal and non-SSE responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(streamResponse('event: agent_started\ndata: {}\n\n')).mockResolvedValueOnce(new Response('{}', { headers: { 'Content-Type': 'application/json' } })))
    await expect(streamAgentChat('abc', 'q', () => {})).rejects.toThrow('未收到完成事件')
    await expect(streamAgentChat('abc', 'q', () => {})).rejects.toThrow('有效的事件流')
  })
  it('handles HTTP validation and service errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response('{}', { status: 422 })).mockResolvedValueOnce(new Response(JSON.stringify({ message: '不可用' }), { status: 503 })))
    await expect(streamAgentChat('abc', 'q', () => {})).rejects.toThrow('输入内容无效')
    await expect(streamAgentChat('abc', 'q', () => {})).rejects.toThrow('不可用')
  })
  it('loads empty history using encoded id and preserves errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({ session_id: 'a/b', messages: [] }))).mockResolvedValueOnce(new Response('{}', { status: 404 })))
    expect(await getAgentHistory('a/b')).toEqual({ session_id: 'a/b', messages: [] })
    expect(vi.mocked(fetch).mock.calls[0]?.[0]).toContain('a%2Fb')
    await expect(getAgentHistory('a/b')).rejects.toThrow('404')
  })
})
