import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  { path: '/', name: 'home', component: () => import('../views/HomeView.vue'), meta: { title: '首页' } },
  { path: '/agent', name: 'agent', component: () => import('../views/AgentView.vue'), meta: { title: 'AI 助手' } },
  { path: '/knowledge', name: 'knowledge', component: () => import('../views/KnowledgeView.vue'), meta: { title: '知识库' } },
  { path: '/upload', name: 'upload', component: () => import('../views/UploadView.vue'), meta: { title: '上传 Markdown' } },
  { path: '/sources/:sourceId', name: 'source-status', component: () => import('../views/SourceStatusView.vue'), meta: { title: '解析状态' } },
  { path: '/sources/:sourceId/confirm', name: 'source-confirm', component: () => import('../views/SourceConfirmView.vue'), meta: { title: '确认解析草稿' } },
  { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('../views/NotFoundView.vue'), meta: { title: '页面不存在' } },
]

const router = createRouter({ history: createWebHistory(), routes, scrollBehavior: () => ({ top: 0 }) })
router.afterEach((to) => { document.title = `${String(to.meta.title || 'KnowAgent')} · KnowAgent` })
export default router
