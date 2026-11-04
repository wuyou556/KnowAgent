<template>
  <section class="page-container page-container--narrow">
    <header class="page-heading"><div><p class="eyebrow">每一步，都清晰可见</p><h1>解析状态</h1><p class="page-heading__description">文档上传完成后，先生成草稿，再由你确认。</p></div><RouterLink class="text-button" to="/knowledge">返回知识库</RouterLink></header>
    <section v-if="loading" class="state-panel card" aria-live="polite"><div class="loading-orb"></div><strong>正在查询解析状态</strong><span>正在读取 source {{ sourceId }}。</span></section>
    <section v-else-if="error" class="state-panel card state-panel--error" role="alert"><SoftIllustration variant="error" /><StatusPill label="读取失败" tone="danger" /><h2>{{ error.status === 404 ? '找不到这份来源' : '暂时无法读取解析状态' }}</h2><p>{{ error.message }}</p><button class="button button--secondary" type="button" @click="retry">重新加载</button></section>
    <section v-else-if="pollingState === 'paused' && !status" class="state-panel card" role="status"><SoftIllustration variant="empty" /><StatusPill label="等待网络" tone="neutral" /><h2>当前无法连接服务</h2><p>网络恢复后会自动重新查询 source {{ sourceId }}。</p><button class="button button--secondary" type="button" @click="retry">重新加载</button></section>
    <template v-else-if="status">
      <section class="status-hero card" :class="`status-hero--${current.tone}`"><div class="status-hero__top"><div class="status-hero__icon"><AppIcon :name="icon" :size="27" /></div><StatusPill :label="current.label" :tone="current.tone" /></div><h2>{{ current.title }}</h2><p>{{ current.description }}</p><dl class="status-details"><div><dt>文档</dt><dd>{{ filename || '未记录文件名' }}</dd></div><div><dt>Source ID</dt><dd class="mono">{{ sourceId }}</dd></div><div v-if="status.retry_count > 0"><dt>解析重试次数</dt><dd>{{ status.retry_count }}</dd></div></dl><div v-if="status.parse_error" class="inline-alert inline-alert--danger" role="alert"><AppIcon name="alert" /><div><strong>服务端解析信息</strong><p>{{ status.parse_error }}</p></div></div><div class="status-hero__action"><RouterLink v-if="status.parse_status === 'awaiting_confirm'" class="button button--primary" :to="confirmPath">查看解析草稿<AppIcon name="chevron" :size="14" /></RouterLink><RouterLink v-else-if="status.parse_status === 'confirmed'" class="button button--primary" to="/knowledge">查看知识库</RouterLink><RouterLink v-else-if="status.parse_status === 'rejected' || status.parse_status === 'failed'" class="button button--secondary" to="/upload">上传新文档</RouterLink><span v-else-if="pollingState === 'polling' || pollingState === 'loading'" class="status-hint"><span class="status-hint__pulse"></span>状态会自动更新，请稍候。</span><button v-else class="button button--ghost" type="button" @click="retry">刷新状态</button></div></section>
      <section class="process-card card"><div class="section-heading"><div><h2>从文档到知识，四个步骤</h2><p>知识整理，也保留你的判断。</p></div><AppIcon name="spark" :size="19" /></div><ol class="process-steps"><li v-for="(step, index) in processSteps" :key="step.status" class="process-step" :class="{ 'process-step--active': step.active, 'process-step--done': step.done }"><span class="process-step__mark"><AppIcon v-if="step.done" name="check" :size="12" /><template v-else>{{ index + 1 }}</template></span><span>{{ step.label }}</span></li></ol><p v-if="pollingState === 'paused'" class="process-footnote">页面隐藏或网络离线，自动查询已暂停；恢复后会继续。</p><p v-else-if="pollingState === 'error'" class="process-footnote">自动查询遇到问题，请使用“刷新状态”再次查询。</p><p v-else-if="status.parse_status === 'failed' || status.parse_status === 'rejected'" class="process-footnote">{{ status.parse_status === 'failed' ? '本次流程停在解析阶段，尚未生成可确认的结果。' : '本次流程已在草稿确认阶段结束，未加入知识库。' }}</p></section>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import AppIcon from '../components/common/AppIcon.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import StatusPill from '../components/common/StatusPill.vue'
import { useSourcePolling } from '../composables/useSourcePolling'
import { sourceStatusPresentation } from '../features/sources/statusPresentation'
import { getRecentSource } from '../utils/sourceSession'

const route = useRoute()
const sourceId = String(route.params.sourceId)
const confirmPath = `/sources/${encodeURIComponent(sourceId)}/confirm`
const { status, state: pollingState, error, retry } = useSourcePolling(sourceId)
const recent = getRecentSource(sourceId)
const filename = recent?.filename
const loading = computed(() => !status.value && !error.value && pollingState.value !== 'paused')
const current = computed(() => sourceStatusPresentation(status.value?.parse_status || 'unknown'))
const icon = computed(() => {
  if (status.value?.parse_status === 'confirmed') return 'check'
  if (status.value?.parse_status === 'failed') return 'alert'
  if (status.value?.parse_status === 'rejected') return 'minus'
  if (status.value?.parse_status === 'awaiting_confirm') return 'spark'
  return 'clock'
})
const processSteps = computed(() => {
  const value = status.value?.parse_status
  const stage = value === 'pending' ? 0 : value === 'parsing' || value === 'failed' ? 1 : value === 'awaiting_confirm' || value === 'rejected' ? 2 : value === 'confirmed' ? 4 : -1
  return ['上传文档', '解析内容', '确认草稿', '加入知识库'].map((label, index) => ({ status: label, label, done: stage >= 0 && index < stage, active: index === stage && stage >= 0 && !['failed', 'rejected'].includes(value || '') }))
})
</script>
