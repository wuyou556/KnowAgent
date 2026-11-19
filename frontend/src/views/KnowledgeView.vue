<template>
  <section class="page-container">
    <header class="page-heading"><div><p class="eyebrow">我的知识空间</p><h1>知识库</h1><p class="page-heading__description">按分类浏览知识点，查看完整 Markdown 内容。</p></div><RouterLink class="button button--primary" to="/upload"><AppIcon name="upload" :size="17" />上传 Markdown</RouterLink></header>
    <section v-if="loading" class="state-panel" aria-live="polite"><div class="loading-orb"></div><strong>正在加载你的知识库</strong></section>
    <section v-else-if="error" class="state-panel state-panel--error" role="alert"><SoftIllustration variant="error" /><strong>知识库暂时无法加载</strong><span>{{ error.message }}</span><button class="button button--secondary" type="button" @click="loadKnowledge">重新加载</button></section>
    <section v-else-if="!categories.length" class="state-panel"><SoftIllustration variant="empty" /><strong>你的知识库还是空的</strong><RouterLink class="button button--primary" to="/upload">上传第一份文档</RouterLink></section>
    <template v-else>
      <section class="overview-strip"><div><span class="overview-strip__label">知识分类</span><strong>{{ categories.length }}</strong></div><div><span class="overview-strip__label">知识点</span><strong>{{ topicCount }}</strong></div></section>
      <section class="content-stack"><div class="section-heading"><div><h2>已确认的知识点</h2><p>按分类浏览知识结构</p></div><span class="section-heading__count">{{ filteredCategories.length }} 个分类</span></div><div class="search-row"><label class="search-box"><AppIcon name="search" :size="18" /><input v-model="filter" type="search" placeholder="筛选分类或知识点标题" aria-label="筛选分类或知识点标题" /></label></div><div v-if="filteredCategories.length" class="source-list"><SourceTreeCard v-for="category in filteredCategories" :key="category.id" :category="category" @select="loadDetail" /></div><div v-else class="filter-empty">没有找到匹配的知识点</div></section>
      <section v-if="detailLoading || detailError || detail" class="content-stack card" aria-live="polite">
        <p v-if="detailLoading">正在读取知识点…</p><p v-else-if="detailError" role="alert">{{ detailError.message }}</p>
        <template v-else-if="detail"><h2>{{ detail.title }}</h2><p>分类：{{ detail.category.title }}<span v-if="detail.source"> · 来源：{{ detail.source.name }}</span></p><p>文件标识：{{ detail.object_key }}</p><div class="knowledge-markdown" @click="copyCode" v-html="renderMarkdown(detail.content)"></div></template>
      </section>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { getKnowledgeTree, getKnowledgePoint } from '../api/knowledge'
import AppIcon from '../components/common/AppIcon.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import SourceTreeCard from '../features/knowledge/SourceTreeCard.vue'
import { filterCategories } from '../features/knowledge/treeFilter'
import { renderMarkdown } from '../features/agent/markdown'
import type { Category, KnowledgePointDetail } from '../types/knowledge'
import { toApiError, type ApiError } from '../utils/errors'
const categories = ref<Category[]>([])
const loading = ref(true)
const error = ref<ApiError | null>(null)
const filter = ref('')
const detail = ref<KnowledgePointDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref<ApiError | null>(null)
let controller: AbortController | undefined
let detailController: AbortController | undefined
const topicCount = computed(() => categories.value.reduce((total, category) => total + category.knowledge_points.length, 0))
const filteredCategories = computed(() => filterCategories(categories.value, filter.value))
async function loadKnowledge() {
  controller?.abort(); const current = new AbortController(); controller = current; loading.value = true; error.value = null
  try { const response = await getKnowledgeTree({ signal: current.signal }); if (!current.signal.aborted) categories.value = response.categories }
  catch (cause) { const e = toApiError(cause); if (!current.signal.aborted && e.kind !== 'cancelled') error.value = e }
  finally { if (!current.signal.aborted) loading.value = false }
}
async function loadDetail(id: string) {
  detailController?.abort(); const current = new AbortController(); detailController = current; detailLoading.value = true; detailError.value = null; detail.value = null
  try { const response = await getKnowledgePoint(id, { signal: current.signal }); if (!current.signal.aborted) detail.value = response }
  catch (cause) { const e = toApiError(cause); if (!current.signal.aborted && e.kind !== 'cancelled') detailError.value = e }
  finally { if (!current.signal.aborted) detailLoading.value = false }
}
async function copyCode(event: MouseEvent) {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('.agent-code-copy')
  const code = button?.parentElement?.nextElementSibling?.querySelector('code')
  if (!button || !code) return
  try { await navigator.clipboard.writeText(code.textContent || ''); button.textContent = '已复制' }
  catch { button.textContent = '复制失败' }
}
onMounted(() => void loadKnowledge())
onBeforeUnmount(() => { controller?.abort(); detailController?.abort() })
</script>

<style scoped>
.knowledge-markdown { line-height: 1.8; overflow-wrap: anywhere; }
.knowledge-markdown :deep(pre) { overflow-x: auto; padding: 16px; background: #f7ebdd; border-radius: 0 0 14px 14px; }
.knowledge-markdown :deep(.agent-code-head) { display: flex; justify-content: space-between; margin-top: 16px; padding: 8px 14px; background: #f2dfc9; border-radius: 14px 14px 0 0; }
.knowledge-markdown :deep(.agent-code-copy) { border: 0; background: transparent; }
</style>
