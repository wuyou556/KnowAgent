import { auth, refreshAuth } from '../features/auth/session'
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('../views/AuthView.vue'), meta: { title: '登录', public: true } },
  { path: '/register', name: 'register', component: () => import('../views/AuthView.vue'), meta: { title: '注册', public: true } },
  { path: '/', name: 'home', component: () => import('../views/HomeView.vue'), meta: { title: '首页' } },
  { path: '/agent', name: 'agent', component: () => import('../views/AgentView.vue'), meta: { title: 'AI 助手' } },
  { path: '/knowledge', name: 'knowledge', component: () => import('../views/KnowledgeView.vue'), meta: { title: '知识库' } },
  { path: '/upload', redirect: '/agent' },
  { path: '/sources/:sourceId', name: 'source-status', component: () => import('../views/SourceStatusView.vue'), meta: { title: '解析状态' } },
  { path: '/sources/:sourceId/confirm', name: 'source-confirm', component: () => import('../views/SourceConfirmView.vue'), meta: { title: '确认解析草稿' } },
  { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('../views/NotFoundView.vue'), meta: { title: '页面不存在' } },
]

const router = createRouter({ history: createWebHistory(), routes, scrollBehavior: () => ({ top: 0 }) })
router.beforeEach(async (to) => {
  if (!auth.checked) await refreshAuth()
  if (!to.meta.public && !auth.user) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.meta.public && auth.user) return { name: 'home' }
})
window.addEventListener('knowagent-auth-invalid', () => {
  if (router.currentRoute.value.meta.public) return
  void router.replace({ name: 'login' })
})
window.addEventListener('knowagent-auth-refreshed', () => {
  if (!auth.user && !router.currentRoute.value.meta.public) void router.replace({ name: 'login' })
  else if (auth.user && router.currentRoute.value.meta.public) void router.replace({ name: 'home' })
})
router.afterEach((to) => { document.title = `${String(to.meta.title || 'KnowAgent')} · KnowAgent` })
export default router
