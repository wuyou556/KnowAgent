<template>
  <section class="page-container page-container--narrow">
    <PrototypeToolbar><label>解析状态 <select v-model="status"><option v-for="item in prototypeStatuses" :key="item.status" :value="item.status">{{ item.label }}</option></select></label></PrototypeToolbar>
    <header class="page-heading"><div><p class="eyebrow">每一步，都清晰可见</p><h1>解析状态</h1><p class="page-heading__description">文档上传完成后，先生成草稿，再由你确认。</p></div><RouterLink class="text-button" to="/knowledge">返回知识库</RouterLink></header>
    <section class="status-hero card" :class="`status-hero--${current.tone}`">
      <div class="status-hero__top"><div class="status-hero__icon"><AppIcon :name="icon" :size="27" /></div><StatusPill :label="current.label" :tone="current.tone" /></div>
      <h2>{{ current.title }}</h2><p>{{ current.description }}</p>
      <dl class="status-details"><div><dt>示例文档</dt><dd>{{ filename }}</dd></div><div><dt>Source ID</dt><dd class="mono">{{ sourceId }}</dd></div></dl>
      <div v-if="status === 'failed'" class="inline-alert inline-alert--danger" role="alert"><AppIcon name="alert" /><div><strong>示例失败原因</strong><p>文档结构未能生成有效知识点，请检查内容后重新上传。模拟重试次数：2。</p></div></div>
      <div class="status-hero__action"><RouterLink v-if="status === 'awaiting_confirm'" class="button button--primary" :to="`/sources/${encodeURIComponent(sourceId)}/confirm`">查看解析草稿<AppIcon name="chevron" :size="14" /></RouterLink><RouterLink v-else-if="status === 'confirmed'" class="button button--primary" to="/knowledge">查看示例知识库</RouterLink><RouterLink v-else-if="status === 'rejected' || status === 'failed'" class="button button--secondary" to="/upload">上传新文档</RouterLink><span v-else class="status-hint"><span class="status-hint__pulse"></span>{{ status === 'parsing' ? '正在演示解析状态，无真实任务或轮询。' : '正在演示等待状态，可展开原型面板切换。' }}</span></div>
    </section>
    <section class="process-card card"><div class="section-heading"><div><h2>从文档到知识，四个步骤</h2><p>知识整理，也保留你的判断。</p></div><AppIcon name="spark" :size="19" /></div><ol class="process-steps"><li v-for="(step, index) in processSteps" :key="step.status" class="process-step" :class="{ 'process-step--active': step.active, 'process-step--done': step.done }"><span class="process-step__mark"><AppIcon v-if="step.done" name="check" :size="12" /><template v-else>{{ index + 1 }}</template></span><span>{{ step.label }}</span></li></ol><p v-if="status === 'failed' || status === 'rejected'" class="process-footnote">{{ status === 'failed' ? '本次流程停在解析阶段，尚未生成可确认的结果。' : '本次流程已在草稿确认阶段结束，未加入知识库。' }}</p></section>
    <p class="page-footnote">本页展示模拟状态。确认或拒绝操作只影响当前浏览器内的演示流程。</p>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import PrototypeToolbar from '../components/common/PrototypeToolbar.vue'
import StatusPill from '../components/common/StatusPill.vue'
import AppIcon from '../components/common/AppIcon.vue'
import { prototypeStatuses, type PrototypeSourceStatus } from '../mocks/prototype'
import { prototypeSession, mockFilename } from '../mocks/session'
const route = useRoute()
const sourceId = String(route.params.sourceId)
const status = ref<PrototypeSourceStatus>(prototypeSession.statusBySource[sourceId] || 'awaiting_confirm')
const filename = computed(() => prototypeSession.filenameBySource[sourceId] || mockFilename)
const current = computed(() => prototypeStatuses.find((item) => item.status === status.value)!)
watch(status, (value) => { prototypeSession.statusBySource[sourceId] = value })
const icon = computed(() => {
  if (status.value === 'confirmed') return 'check'
  if (status.value === 'failed') return 'alert'
  if (status.value === 'rejected') return 'minus'
  if (status.value === 'awaiting_confirm') return 'spark'
  return 'clock'
})
const processSteps = computed(() => {
  const stage = status.value === 'pending' ? 0 : status.value === 'parsing' || status.value === 'failed' ? 1 : status.value === 'confirmed' ? 4 : 2
  return [
    { status: 'pending', label: '上传文档' },
    { status: 'parsing', label: '解析内容' },
    { status: 'awaiting_confirm', label: '确认草稿' },
    { status: 'confirmed', label: '加入知识库' },
  ].map((step, index) => ({ ...step, done: index < stage, active: index === stage && !['failed', 'rejected'].includes(status.value) }))
})
</script>
