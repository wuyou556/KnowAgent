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
    .mockResolvedValueOnce(new Response(JSON.stringify({
      session_id: 'session-1', title: null, created_at: '', updated_at: '', has_more: false, next_cursor: null,
      messages: [{ message_id: 'message-1', turn_id: 'turn-1', role: 'user', content: '较早的问题', created_at: '', attachment: null, draft: null }],
    })))
    .mockResolvedValueOnce(new Response('event: agent_completed\ndata: {"final_response":"上下文已压缩。"}\n\n', {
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
  expect(fetch.mock.calls[1]?.[0]).toContain('/agent/chat')
  expect(JSON.parse(fetch.mock.calls[1]?.[1].body)).toMatchObject({ session_id: 'session-1', message: '/compact' })
  expect(root.querySelectorAll('.agent-message')).toHaveLength(1)
  expect(root.querySelector('.agent-message')?.textContent).toContain('较早的问题')
})
