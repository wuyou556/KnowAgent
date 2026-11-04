<template>
  <section class="page-container">
    <header class="page-heading"><div><p class="eyebrow">我的知识空间</p><h1>知识库</h1><p class="page-heading__description">把散落在文档里的内容，整理成清晰可浏览的知识结构。</p></div><RouterLink class="button button--primary" to="/upload"><AppIcon name="upload" :size="17" />上传 Markdown</RouterLink></header>
    <section v-if="loading" class="state-panel" aria-live="polite"><div class="loading-orb"></div><strong>正在加载你的知识库</strong><span>正在读取已确认的知识点。</span></section>
    <section v-else-if="error" class="state-panel state-panel--error" role="alert"><SoftIllustration variant="error" /><strong>知识库暂时无法加载</strong><span>{{ error.message }}</span><button class="button button--secondary" type="button" @click="loadKnowledge">重新加载</button></section>
    <section v-else-if="!sources.length" class="state-panel"><SoftIllustration variant="empty" /><strong>你的知识库还是空的</strong><span>上传一份 Markdown 文档，并在解析完成后确认草稿。</span><RouterLink class="button button--primary" to="/upload">上传第一份文档</RouterLink></section>
    <template v-else>
      <section class="overview-strip"><div><span class="overview-strip__label">已整理来源</span><strong>{{ sources.length }}</strong></div><div><span class="overview-strip__label">知识主题</span><strong>{{ topicCount }}</strong></div><div class="overview-strip__hint"><AppIcon name="spark" :size="19" /><span>所有内容都来自你确认过的文档</span></div></section>
      <section class="content-stack"><div class="section-heading"><div><h2>已确认的知识点</h2><p>按文档来源浏览你的知识结构</p></div><span class="section-heading__count">{{ filteredSources.length }} 个来源</span></div><div class="search-row"><label class="search-box"><AppIcon name="search" :size="18" /><input v-model="filter" type="search" placeholder="筛选知识点标题" aria-label="筛选知识点标题" /><button v-if="filter" type="button" aria-label="清空筛选" @click="filter = ''"><AppIcon name="close" :size="15" /></button></label><button v-if="filter" class="text-button" type="button" @click="filter = ''">清空筛选</button></div><div v-if="filteredSources.length" class="source-list"><SourceTreeCard v-for="source in filteredSources" :key="source.source_id" :source="source" /></div><div v-else class="filter-empty"><AppIcon name="search" :size="25" /><strong>没有找到匹配的知识点</strong><span>换一个标题关键词试试。</span><button class="text-button" type="button" @click="filter = ''">清空筛选</button></div></section>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { getKnowledgeTree } from '../api/knowledge'
import AppIcon from '../components/common/AppIcon.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import SourceTreeCard from '../features/knowledge/SourceTreeCard.vue'
import { filterSources } from '../features/knowledge/treeFilter'
import type { SourceTree } from '../types/knowledge'
import { toApiError, type ApiError } from '../utils/errors'

const sources = ref<SourceTree[]>([])
const loading = ref(true)
const error = ref<ApiError | null>(null)
const filter = ref('')
let controller: AbortController | undefined

function countNodes(nodes: SourceTree['points']): number {
  return nodes.reduce((total, node) => total + 1 + countNodes(node.children), 0)
}
const topicCount = computed(() => sources.value.reduce((total, source) => total + countNodes(source.points), 0))
const filteredSources = computed(() => filterSources(sources.value, filter.value))

async function loadKnowledge() {
  controller?.abort()
  const current = new AbortController()
  controller = current
  loading.value = true
  error.value = null
  try {
    const response = await getKnowledgeTree({ signal: current.signal })
    if (!current.signal.aborted) sources.value = response.sources
  } catch (cause) {
    const apiError = toApiError(cause)
    if (!current.signal.aborted && apiError.kind !== 'cancelled') error.value = apiError
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}
onMounted(() => void loadKnowledge())
onBeforeUnmount(() => controller?.abort())
</script>
