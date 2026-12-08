<template>
  <div class="knowledge-page">
    <AppNav />
    <main class="knowledge-workspace">
      <aside class="knowledge-directory" aria-label="知识库目录">
        <div class="directory-top">
          <h1><AppIcon name="library" :size="23" />知识库目录</h1>
          <button class="directory-toggle" type="button" :aria-expanded="directoryOpen" aria-controls="knowledge-directory-content" @click="directoryOpen = !directoryOpen">{{ directoryOpen ? '收起目录' : '展开目录' }}</button>
        </div>
        <div id="knowledge-directory-content" class="directory-content" :class="{ 'is-open': directoryOpen }">
          <label class="directory-search"><AppIcon name="search" :size="18" /><input v-model="filter" type="search" placeholder="搜索分类或知识点" aria-label="搜索分类或知识点标题" /></label>
          <div class="directory-scroll">
            <p v-if="loading" class="directory-message" role="status">正在加载知识目录…</p>
            <div v-else-if="error" class="directory-message" role="alert"><p>知识库暂时无法加载：{{ error.message }}</p><button type="button" @click="loadKnowledge">重新加载</button></div>
            <p v-else-if="!categories.length" class="directory-message">还没有知识分类</p>
            <template v-else-if="filteredCategories.length"><SourceTreeCard v-for="category in filteredCategories" :key="category.id" :category="category" :selected-id="selectedId" :selected-category-id="selectedCategoryId" @select-category="selectCategory" @select="selectPoint(category.id, $event)" /></template>
            <p v-else class="directory-message">没有找到匹配的知识点</p>
          </div>
          <img class="directory-books" :src="books" alt="" aria-hidden="true" />
        </div>
      </aside>
      <section class="knowledge-reader" aria-label="知识阅读区" aria-live="polite">
        <div v-if="loading" class="reader-state" role="status">正在加载你的知识库…</div>
        <div v-else-if="error" class="reader-state"><strong>知识库暂时无法加载</strong><span>{{ error.message }}</span><button type="button" @click="loadKnowledge">重新加载</button></div>
        <div v-else-if="!categories.length" class="reader-state"><img :src="empty" alt="" /><h2>你的知识库还是空的</h2><p>从一份 Markdown 文档开始，整理你的知识。</p></div>
        <template v-else-if="selectedCategory">
          <div class="reader-toolbar"><nav class="reader-breadcrumb" aria-label="当前位置"><span>知识库</span><AppIcon name="chevron" :size="14" /><span>{{ selectedCategory.title }}</span></nav><button class="reader-edit" type="button" disabled title="知识点编辑功能暂未开放">编辑（暂未开放）</button></div>
          <h2 class="reader-category-title">{{ selectedCategory.title }}</h2>
          <p v-if="!selectedCategory.knowledge_points.length" class="reader-empty">该分类暂无知识点</p>
          <article v-for="point in selectedCategory.knowledge_points" :key="point.id" :ref="element => setPointElement(point.id, element)" class="reader-point" :data-point-id="point.id">
            <div class="reader-heading"><div><h2>{{ point.title }}</h2><span class="reader-category">{{ selectedCategory.title }}</span></div></div>
            <p v-if="!details[point.id] || details[point.id].loading" class="point-status" role="status">正在读取知识点…</p>
            <div v-else-if="details[point.id].error" class="point-status" role="alert"><p>知识点暂时无法加载：{{ details[point.id].error?.message }}</p><button type="button" @click="retryDetail(point.id)">重新加载</button></div>
            <div v-else-if="details[point.id].data" class="knowledge-markdown" @click="copyCode" v-html="renderMarkdown(details[point.id].data!.content)"></div>
          </article>
        </template>
        <div v-else class="reader-state">请选择分类开始阅读</div>
      </section>
    </main>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, type ComponentPublicInstance } from 'vue'
import { getKnowledgeTree, getKnowledgePoint } from '../api/knowledge'
import AppIcon from '../components/common/AppIcon.vue'
import AppNav from '../components/navigation/AppNav.vue'
import SourceTreeCard from '../features/knowledge/SourceTreeCard.vue'
import { filterCategories } from '../features/knowledge/treeFilter'
import { renderMarkdown } from '../features/agent/markdown'
import type { Category, KnowledgePointDetail } from '../types/knowledge'
import { toApiError, type ApiError } from '../utils/errors'
import books from '../assets/knowledge/knowledge-books.png'
import empty from '../assets/knowledge/knowledge-empty.png'

const categories = ref<Category[]>([])
const loading = ref(true)
const error = ref<ApiError | null>(null)
const filter = ref('')
type DetailState = { loading: boolean; data?: KnowledgePointDetail; error?: ApiError }
const selectedCategoryId = ref<string | null>(null)
const selectedId = ref<string | null>(null)
const details = ref<Record<string, DetailState>>({})
const directoryOpen = ref(false)
const pointElements = new Map<string, HTMLElement>()
let controller: AbortController | undefined
let detailController: AbortController | undefined
const selectedCategory = computed(() => categories.value.find(category => category.id === selectedCategoryId.value))
const filteredCategories = computed(() => filterCategories(categories.value, filter.value))
async function loadKnowledge() {
  controller?.abort(); const current = new AbortController(); controller = current; loading.value = true; error.value = null
  try {
    const response = await getKnowledgeTree({ signal: current.signal })
    if (!current.signal.aborted) {
      categories.value = response.categories
      const first = response.categories.find(category => category.knowledge_points.length) ?? response.categories[0]
      if (first) selectCategory(first.id)
      else { detailController?.abort(); selectedCategoryId.value = null; selectedId.value = null; details.value = {} }
    }
  } catch (cause) { const e = toApiError(cause); if (!current.signal.aborted && e.kind !== 'cancelled') error.value = e }
  finally { if (!current.signal.aborted) loading.value = false }
}
async function fetchDetail(id: string, signal: AbortSignal) {
  details.value[id] = { loading: true }
  try {
    const data = await getKnowledgePoint(id, { signal })
    if (!signal.aborted) details.value[id] = { loading: false, data }
  } catch (cause) {
    const e = toApiError(cause)
    if (!signal.aborted && e.kind !== 'cancelled') details.value[id] = { loading: false, error: e }
  }
}
function selectCategory(id: string) {
  if (selectedCategoryId.value === id && detailController && !detailController.signal.aborted) return
  const category = categories.value.find(item => item.id === id)
  if (!category) return
  detailController?.abort(); const current = new AbortController(); detailController = current
  selectedCategoryId.value = id; selectedId.value = null; details.value = {}; pointElements.clear()
  let index = 0
  async function worker() {
    while (!current.signal.aborted && index < category!.knowledge_points.length) {
      const point = category!.knowledge_points[index++]
      await fetchDetail(point.id, current.signal)
    }
  }
  for (let i = 0; i < Math.min(4, category.knowledge_points.length); i++) void worker()
}
function setPointElement(id: string, element: Element | ComponentPublicInstance | null) {
  if (element instanceof HTMLElement) pointElements.set(id, element)
  else pointElements.delete(id)
}
async function selectPoint(categoryId: string, id: string) {
  if (selectedCategoryId.value !== categoryId) selectCategory(categoryId)
  selectedId.value = id; directoryOpen.value = false
  await nextTick()
  if (selectedCategoryId.value === categoryId && selectedId.value === id) pointElements.get(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
function retryDetail(id: string) { if (detailController && !detailController.signal.aborted) void fetchDetail(id, detailController.signal) }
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
.knowledge-page { min-height:100dvh; color:var(--ka-text); background:radial-gradient(circle at 0 100%,var(--ka-primary-soft),transparent 32%),var(--ka-page); }
.knowledge-workspace { display:grid; grid-template-columns:minmax(280px,320px) minmax(0,1fr); gap:16px; max-width:1600px; min-height:calc(100dvh - 72px); margin:auto; padding:16px; }
.knowledge-directory,.knowledge-reader { min-width:0; border:1px solid var(--ka-border); border-radius:20px; background:var(--ka-surface); }.knowledge-directory { position:sticky; top:16px; height:calc(100dvh - 104px); align-self:start; display:flex; min-height:400px; flex-direction:column; overflow:hidden; }.directory-top { display:flex; align-items:center; justify-content:space-between; padding:24px 22px 14px; }.directory-top h1 { display:flex; align-items:center; gap:9px; margin:0; font-size:19px; }.directory-top h1 svg { color:var(--ka-primary); }.directory-toggle { display:none; }.directory-content { position:relative; display:flex; min-height:0; flex:1; flex-direction:column; padding:0 15px; }.directory-search { display:flex; align-items:center; gap:8px; padding:10px 12px; border:1px solid var(--ka-border); border-radius:12px; background:var(--ka-surface-solid); color:var(--ka-text-secondary); }.directory-search input { min-width:0; width:100%; border:0; outline:0; color:var(--ka-text); background:transparent; font-size:13px; }.directory-scroll { position:relative; z-index:1; flex:1; overflow-y:auto; padding:15px 0 115px; }.directory-message { color:var(--ka-text-secondary); font-size:14px; line-height:1.6; }.directory-message button,.reader-state button { border:0; color:var(--ka-primary-hover); background:transparent; text-decoration:underline; }.directory-books { position:absolute; right:10px; bottom:8px; width:145px; opacity:.26; pointer-events:none; }
.knowledge-reader { padding:28px clamp(24px,4vw,48px) 48px; }.reader-toolbar { display:flex; align-items:center; justify-content:space-between; gap:20px; }.reader-breadcrumb { display:flex; min-width:0; flex-wrap:wrap; align-items:center; gap:8px; color:var(--ka-text-secondary); font-size:14px; overflow-wrap:anywhere; }.reader-breadcrumb svg { flex:none; }.reader-edit { flex:none; padding:9px 13px; border:1px solid var(--ka-border); border-radius:12px; color:var(--ka-text-secondary); background:var(--ka-surface-muted); cursor:not-allowed; }.reader-heading { display:flex; align-items:center; gap:20px; padding:36px 0 26px; border-bottom:1px solid var(--ka-border); }.reader-heading h2 { margin:0 0 12px; font-size:clamp(25px,3vw,32px); overflow-wrap:anywhere; }.reader-category { display:inline-block; padding:5px 12px; border-radius:999px; color:var(--ka-primary-hover); background:var(--ka-primary-soft); font-size:13px; }
.reader-category-title { margin:30px 0 8px; font-size:26px; }.reader-point { scroll-margin-top:20px; }.reader-point + .reader-point { margin-top:35px; border-top:1px solid var(--ka-border); }.point-status,.reader-empty { color:var(--ka-text-secondary); line-height:1.7; }.point-status button { border:0; color:var(--ka-primary-hover); background:transparent; text-decoration:underline; }
.reader-state { display:flex; min-height:400px; flex-direction:column; align-items:center; justify-content:center; gap:12px; text-align:center; color:var(--ka-text-secondary); }.reader-state img { width:min(220px,65%); }.reader-state h2,.reader-state p { margin:0; }.reader-state h2,.reader-state strong { color:var(--ka-text); }
.knowledge-markdown { max-width:900px; padding-top:18px; font-size:16px; line-height:1.8; overflow-wrap:anywhere; }.knowledge-markdown :deep(h1),.knowledge-markdown :deep(h2),.knowledge-markdown :deep(h3) { margin:28px 0 12px; color:var(--ka-text); line-height:1.4; }.knowledge-markdown :deep(h1) { font-size:23px; }.knowledge-markdown :deep(h2) { font-size:20px; }.knowledge-markdown :deep(h3) { font-size:18px; }.knowledge-markdown :deep(a) { color:var(--ka-primary-hover); text-decoration:underline; }.knowledge-markdown :deep(blockquote) { margin:20px 0; padding:4px 18px; border-left:4px solid var(--ka-primary); background:var(--ka-primary-soft); }.knowledge-markdown :deep(pre) { overflow-x:auto; padding:16px; background:#f7ebdd; border-radius:0 0 14px 14px; }.knowledge-markdown :deep(table) { display:block; max-width:100%; overflow-x:auto; border-collapse:collapse; }.knowledge-markdown :deep(th),.knowledge-markdown :deep(td) { padding:8px 12px; border:1px solid var(--ka-border); }.knowledge-markdown :deep(.agent-code-head) { display:flex; justify-content:space-between; margin-top:16px; padding:8px 14px; background:#f2dfc9; border-radius:14px 14px 0 0; }.knowledge-markdown :deep(.agent-code-copy) { border:0; background:transparent; }
@media (max-width:767px) { .knowledge-workspace { display:flex; min-height:0; flex-direction:column; padding:10px; gap:10px; }.knowledge-directory { position:static; height:auto; min-height:0; }.directory-top { padding:15px; }.directory-toggle { display:block; border:0; color:var(--ka-primary-hover); background:transparent; font-size:13px; }.directory-content { display:none; }.directory-content.is-open { display:flex; max-height:45dvh; }.directory-scroll { min-height:100px; padding-bottom:20px; }.directory-books { display:none; }.knowledge-reader { min-height:60dvh; padding:20px; }.reader-toolbar { align-items:flex-start; }.reader-edit { font-size:12px; }.reader-heading { padding:25px 0 20px; }.reader-state { min-height:300px; } }
</style>
