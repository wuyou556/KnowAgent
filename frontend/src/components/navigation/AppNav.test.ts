// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AppNav from './AppNav.vue'
import { auth, logout } from '../../features/auth/session'

vi.mock('../../features/auth/session', () => ({ auth: { user: { id: '1', username: '用户' } }, logout: vi.fn() }))
let app: App | undefined
async function mount() {
  const root = document.createElement('div'); document.body.appendChild(root)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/agent', name: 'agent', component: AppNav }, { path: '/knowledge', name: 'knowledge', component: AppNav }] })
  await router.push('/agent'); await router.isReady()
  app = createApp(AppNav); app.use(router); app.mount(root)
  return root
}
afterEach(() => { app?.unmount(); document.body.innerHTML = ''; vi.resetAllMocks() })
describe('共享导航栏', () => {
  it('展示导航并调用退出登录', async () => {
    vi.mocked(logout).mockResolvedValue()
    const root = await mount()
    expect(root.querySelector('.is-active')?.textContent).toContain('对话')
    expect(root.querySelector('a[href="/knowledge"]')).not.toBeNull()
    expect(root.querySelector('button')?.getAttribute('aria-label')).toContain(auth.user?.username)
    root.querySelector<HTMLButtonElement>('.app-nav__logout')!.click(); await nextTick()
    expect(logout).toHaveBeenCalledOnce()
  })
  it('退出失败时显示错误', async () => {
    vi.mocked(logout).mockRejectedValue(new Error('退出失败'))
    const root = await mount()
    root.querySelector<HTMLButtonElement>('.app-nav__logout')!.click()
    await new Promise(resolve => setTimeout(resolve, 0)); await nextTick()
    expect(root.querySelector('[role="alert"]')?.textContent).toBe('退出失败，请检查网络后重试')
  })
})
