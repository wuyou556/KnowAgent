// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AgentView from './AgentView.vue'

let app: App | undefined

afterEach(() => {
  app?.unmount()
  document.body.replaceChildren()
  vi.unstubAllGlobals()
})

it('输入 /compact 后显示压缩状态，不添加聊天消息', async () => {
  vi.stubGlobal('localStorage', {
    getItem: vi.fn(() => 'session-1'),
    setItem: vi.fn(),
  })
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json(null))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      session_id: 'session-1', title: null, created_at: '', updated_at: '', has_more: false, next_cursor: null,
      messages: [{ message_id: 'message-1', turn_id: 'turn-1', role: 'user', content: '较早的问题', created_at: '', attachment: null, draft: null }],
    })))
    .mockResolvedValueOnce(Response.json({ run_id: 'r1', is_compaction: true }, { status: 202 }))
    .mockResolvedValueOnce(new Response('id: 1\nevent: agent_completed\ndata: {"final_response":"上下文已压缩。"}\n\n', {
      headers: { 'Content-Type': 'text/event-stream' },
    }))
  vi.stubGlobal('fetch', fetch)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/agent', component: AgentView }, { path: '/knowledge', component: { template: '<div></div>' } }],
  })
  await router.push('/agent')
  const root = document.createElement('div')
  document.body.appendChild(root)
  app = createApp(AgentView).use(router)
  app.mount(root)
  await vi.waitFor(() => expect(root.querySelectorAll('.agent-message')).toHaveLength(1))

  const input = root.querySelector('textarea')!
  input.value = ' /compact '
  input.dispatchEvent(new Event('input'))
  await nextTick()
  root.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }))

  await vi.waitFor(() => expect(root.querySelector('.agent-composer [role="status"]')?.textContent).toBe('上下文已压缩。'))
  expect(fetch.mock.calls[2]?.[0]).toContain('/agent/chat')
  expect(JSON.parse(fetch.mock.calls[2]?.[1].body)).toMatchObject({ session_id: 'session-1', message: '/compact' })
  expect(root.querySelectorAll('.agent-message')).toHaveLength(1)
  expect(root.querySelector('.agent-message')?.textContent).toContain('较早的问题')
})

it('页面离开时断开订阅，重新进入后恢复运行并展示已保存的回复', async () => {
  vi.stubGlobal('localStorage', { getItem: vi.fn(() => 'session-1'), setItem: vi.fn() })
  const run = { run_id: 'run-1', message_id: 'user-1', turn_id: 'turn-1', status: 'running', last_seq: 1, is_compaction: false }
  const question = { message_id: 'user-1', turn_id: 'turn-1', role: 'user', content: '整理笔记', created_at: '', attachment: null, draft: null }
  const history = { session_id: 'session-1', title: null, created_at: '', updated_at: '', has_more: false, next_cursor: null, messages: [question] }
  let firstSignal: AbortSignal | undefined
  let subscriptions = 0
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    if (input.endsWith('/session-1/run')) return Response.json(run)
    if (input.includes('/session-1/messages?')) return Response.json(history)
    if (input.endsWith('/session-1/messages/reply-1')) return Response.json({ ...question, message_id: 'reply-1', role: 'assistant', content: '草稿已保存' })
    if (input.includes('/runs/run-1/events?')) {
      if (++subscriptions === 1) {
        firstSignal = init?.signal ?? undefined
        return await new Promise<Response>((_, reject) => firstSignal?.addEventListener('abort', () => reject(firstSignal?.reason), { once: true }))
      }
      return new Response('id: 1\nevent: message_delta\ndata: {"content":"正在整理"}\n\nid: 2\nevent: agent_completed\ndata: {"message_id":"reply-1"}\n\n', {
        headers: { 'Content-Type': 'text/event-stream' },
      })
    }
    throw new Error(`未预期的请求：${input}`)
  })
  vi.stubGlobal('fetch', fetch)
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/agent', component: AgentView }, { path: '/knowledge', component: { template: '<div></div>' } },
  ] })
  await router.push('/agent')
  const root = document.createElement('div')
  document.body.appendChild(root)
  app = createApp({ template: '<router-view />' }).use(router)
  app.mount(root)
  await vi.waitFor(() => expect(firstSignal).toBeDefined())
  await router.push('/knowledge')
  await vi.waitFor(() => expect(firstSignal?.aborted).toBe(true))
  await router.push('/agent')
  await vi.waitFor(() => expect(root.textContent).toContain('草稿已保存'))
  expect(root.querySelectorAll('.agent-message')).toHaveLength(2)
  expect(subscriptions).toBe(2)
  expect(fetch.mock.calls.some(([input]) => input.endsWith('/agent/chat'))).toBe(false)
})

it('较早轮次的回复失败时，仍可从历史编辑已保存的草稿', async () => {
  vi.stubGlobal('localStorage', { getItem: vi.fn(() => 'session-1'), setItem: vi.fn() })
  const draft = { task_id: 'draft-1', revision: 1, status: 'awaiting_review', markdown: '# 分类\n\n## 知识点', error: null, confirmed_revision: null }
  const request = { message_id: 'user-1', turn_id: 'turn-1', role: 'user', content: '整理笔记', created_at: '', attachment: null, draft }
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ run_id: 'run-2', turn_id: 'turn-2', status: 'succeeded' }))
    .mockResolvedValueOnce(Response.json({ session_id: 'session-1', title: null, created_at: '', updated_at: '', has_more: false, next_cursor: null,
      messages: [request, { ...request, role: 'assistant', message_id: 'reply-2', turn_id: 'turn-2', content: '新轮次的回复', draft: null }],
    }))
    .mockResolvedValueOnce(Response.json({ draft: { ...draft, revision: 2, markdown: '# 分类\n\n## 修改后的标题' } }))
  vi.stubGlobal('fetch', fetch)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/agent', component: AgentView }] })
  await router.push('/agent')
  const root = document.createElement('div')
  document.body.appendChild(root)
  app = createApp(AgentView).use(router)
  app.mount(root)
  const editor = () => root.querySelector<HTMLTextAreaElement>('[aria-label="编辑 Markdown 草稿"]')!
  await vi.waitFor(() => expect(editor()?.value).toBe(draft.markdown))
  editor().value = '# 分类\n\n## 修改后的标题'
  editor().dispatchEvent(new Event('input'))
  await nextTick()
  editor().closest('section')!.querySelector('button')!.click()
  await vi.waitFor(() => expect(editor().closest('section')?.textContent).toContain('版本 2'))
  expect(fetch.mock.calls[2]?.[0]).toContain('/import-tasks/draft-1')
  expect(JSON.parse(fetch.mock.calls[2]?.[1].body)).toEqual({ revision: 1, markdown: '# 分类\n\n## 修改后的标题' })
})
