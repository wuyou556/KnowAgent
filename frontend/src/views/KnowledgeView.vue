<template>
  <section class="page-container">
    <PrototypeToolbar>
      <label>展示状态 <select v-model="previewState"><option value="ready">正常</option><option value="loading">加载中</option><option value="empty">空数据</option><option value="error">错误</option></select></label>
    </PrototypeToolbar>

    <header class="page-heading">
      <div><p class="eyebrow">我的知识空间</p><h1>知识库</h1><p class="page-heading__description">把散落在文档里的内容，整理成清晰可浏览的知识结构。</p></div>
      <RouterLink class="button button--primary" to="/upload"><AppIcon name="upload" :size="17" />上传 Markdown</RouterLink>
    </header>

    <div v-if="previewState === 'loading'" class="state-panel"><div class="loading-orb"></div><strong>正在加载你的知识库</strong><span>很快就会准备好。</span></div>
    <div v-else-if="previewState === 'error'" class="state-panel state-panel--error"><SoftIllustration variant="error" /><strong>知识库暂时无法加载</strong><span>这是原型中的错误状态，实际页面会提供重试入口。</span><button class="button button--secondary" type="button" @click="previewState = 'ready'">重新加载</button></div>
    <div v-else-if="previewState === 'empty'" class="state-panel"><SoftIllustration variant="empty" /><strong>你的知识库还是空的</strong><span>上传一份 Markdown 文档，让 KnowAgent 帮你开始整理。</span><RouterLink class="button button--primary" to="/upload">上传第一份文档</RouterLink></div>
    <template v-else>
      <section class="overview-strip"><div><span class="overview-strip__label">已整理来源</span><strong>{{ prototypeSources.length }}</strong></div><div><span class="overview-strip__label">知识主题</span><strong>{{ topicCount }}</strong></div><div class="overview-strip__hint"><AppIcon name="spark" :size="19" /><span>所有内容都来自你确认过的文档</span></div></section>
      <section class="content-stack">
        <div class="section-heading"><div><h2>已确认的知识点</h2><p>按文档来源浏览你的知识结构</p></div><span class="section-heading__count">{{ filteredSources.length }} 个来源</span></div>
        <div class="search-row"><label class="search-box"><AppIcon name="search" :size="18" /><input v-model="filter" type="search" placeholder="筛选知识点标题" aria-label="筛选知识点标题" /><button v-if="filter" type="button" aria-label="清空筛选" @click="filter = ''"><AppIcon name="close" :size="15" /></button></label><button v-if="filter" class="text-button" type="button" @click="filter = ''">清空筛选</button></div>
        <div v-if="filteredSources.length" class="source-list"><SourceTreeCard v-for="source in filteredSources" :key="source.source_id" :source="source" /></div>
        <div v-else class="filter-empty"><AppIcon name="search" :size="25" /><strong>没有找到匹配的知识点</strong><span>换一个标题关键词试试。</span><button class="text-button" type="button" @click="filter = ''">清空筛选</button></div>
      </section>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/common/AppIcon.vue'
import PrototypeToolbar from '../components/common/PrototypeToolbar.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import SourceTreeCard from '../features/knowledge/SourceTreeCard.vue'
import { filterSources } from '../features/knowledge/treeFilter'
import { prototypeSources } from '../mocks/prototype'
const topicCount = prototypeSources.reduce((total, source) => total + source.points.length, 0)
const filter = ref('')
const previewState = ref<'ready' | 'loading' | 'empty' | 'error'>('ready')
const filteredSources = computed(() => filterSources(prototypeSources, filter.value))
</script>
