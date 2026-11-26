import { reactive } from 'vue'

export interface AuthUser { id: string; username: string }
export const auth = reactive<{ user: AuthUser | null; checked: boolean; generation: number }>({ user: null, checked: false, generation: 0 })
const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')
const broadcastKey = 'knowagent.auth.changed'

function notifyTabs() {
  try { localStorage.setItem(broadcastKey, `${Date.now()}-${Math.random()}`) } catch { /* 浏览器存储不可用时仍可在当前标签页退出。 */ }
}

export function invalidateAuth(broadcast = false) {
  auth.user = null
  auth.checked = true
  auth.generation++
  if (broadcast) notifyTabs()
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('knowagent-auth-invalid'))
}

export async function refreshAuth(): Promise<void> {
  const generation = auth.generation
  try {
    const response = await fetch(`${baseUrl}/auth/me`, { credentials: 'same-origin', cache: 'no-store' })
    if (generation !== auth.generation) return
    if (!response.ok) { invalidateAuth(); return }
    const user: AuthUser = await response.json()
    if (generation !== auth.generation) return
    if (auth.user && auth.user.id !== user.id) auth.generation++
    auth.user = user
    auth.checked = true
  } catch {
    if (generation === auth.generation) invalidateAuth()
  }
}

export async function submitAuth(mode: 'login' | 'register', username: string, password: string): Promise<void> {
  const response = await fetch(`${baseUrl}/auth/${mode}`, {
    method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : '认证服务暂不可用，请稍后重试')
  }
  const user: AuthUser = await response.json()
  auth.generation++
  auth.user = user
  auth.checked = true
  notifyTabs()
}

export async function logout(): Promise<void> {
  const response = await fetch(`${baseUrl}/auth/logout`, { method: 'POST', credentials: 'same-origin' })
  if (!response.ok) throw new Error('退出失败，请检查网络后重试')
  invalidateAuth(true)
}

async function revalidateExternalChange() {
  auth.user = null
  auth.checked = false
  auth.generation++
  await refreshAuth()
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('knowagent-auth-refreshed'))
}

if (typeof window !== 'undefined') {
  window.addEventListener('storage', event => {
    if (event.key === broadcastKey) void revalidateExternalChange()
  })
  window.addEventListener('pageshow', event => { if (event.persisted) void revalidateExternalChange() })
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && auth.checked) void revalidateExternalChange()
  })
}
