<template>
  <section class="page-container page-container--narrow">
    <PrototypeToolbar><label>预览状态 <select v-model="previewState"><option value="idle">初始</option><option value="uploading">上传中</option><option value="success">成功</option><option value="error">失败</option></select></label><label>下次上传结果 <select v-model="nextOutcome"><option value="success">成功</option><option value="error">失败</option></select></label></PrototypeToolbar>
    <header class="page-heading"><div><p class="eyebrow">创建新的知识来源</p><h1>上传 Markdown</h1><p class="page-heading__description">上传一份文档，KnowAgent 会帮你整理成可确认的知识点草稿。</p></div><span class="prototype-note">本地演示 · 文件不会发送</span></header>
    <section v-if="previewState === 'idle'" class="upload-card card"><div class="upload-card__intro"><div><span class="card-kicker">STEP 01</span><h2>选择一份 Markdown 文档</h2><p>支持 .md 和 .markdown 格式，单个文件不超过 10 MiB。</p></div><SoftIllustration variant="upload" /></div><UploadDropzone :file="file" @select="selectFile" @remove="removeFile" @submit="startUpload" /><p v-if="validationError" class="form-alert"><AppIcon name="alert" :size="15" />{{ validationError }}</p><div class="upload-card__footer"><span>上传完成后会进入解析状态页。</span><RouterLink to="/knowledge" class="text-button">返回知识库</RouterLink></div></section>
    <section v-else-if="previewState === 'uploading'" class="state-panel card"><div class="progress-card__icon"><AppIcon name="upload" :size="27" /></div><StatusPill label="正在上传" tone="progress" /><h2>正在把文档交给 KnowAgent</h2><p>{{ file?.name || 'lesson-python.md' }}</p><div class="progress-track"><span :style="{ width: `${progress}%` }"></span></div><strong class="progress-value">{{ progress }}%</strong><button class="button button--ghost" type="button" @click="cancelUpload">取消上传</button></section>
    <section v-else-if="previewState === 'success'" class="state-panel card"><SoftIllustration variant="success" /><StatusPill label="上传成功" tone="success" /><h2>已模拟上传，等待解析</h2><p>{{ file?.name || 'lesson-python.md' }}</p><RouterLink class="button button--primary" to="/sources/source-python-001">查看解析状态</RouterLink></section>
    <section v-else class="state-panel card state-panel--error"><SoftIllustration variant="error" /><StatusPill label="上传失败" tone="danger" /><h2>这份文档没有上传成功</h2><p>这是静态原型中的失败状态，你可以返回重新选择。</p><button class="button button--secondary" type="button" @click="resetUpload">重新选择文件</button></section>
  </section>
</template>
<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/common/AppIcon.vue'
import PrototypeToolbar from '../components/common/PrototypeToolbar.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import StatusPill from '../components/common/StatusPill.vue'
import UploadDropzone from '../features/upload/UploadDropzone.vue'
import { simulateProgress } from '../mocks/simulation'
import { prototypeSession, mockSourceId } from '../mocks/session'
const file = ref<File | null>(null)
const validationError = ref('')
const previewState = ref<'idle' | 'uploading' | 'success' | 'error'>('idle')
const progress = ref(0)
const nextOutcome = ref<'success' | 'error'>('success')
let cancelSimulation: (() => void) | undefined
let completeTimer: number | undefined
function selectFile(selected: File) {
  validationError.value = ''
  if (!/\.(md|markdown)$/i.test(selected.name)) { validationError.value = '请选择 .md 或 .markdown 文件。'; return }
  if (selected.size > 10 * 1024 * 1024) { validationError.value = '文件不能超过 10 MiB。'; return }
  file.value = selected
}
function removeFile() { file.value = null; validationError.value = '' }
function stopSimulation() {
  cancelSimulation?.()
  cancelSimulation = undefined
  if (completeTimer !== undefined) window.clearTimeout(completeTimer)
  completeTimer = undefined
}
function startUpload() {
  if (!file.value) { validationError.value = '请先选择文件。'; return }
  stopSimulation()
  previewState.value = 'uploading'
  const outcome = nextOutcome.value
  cancelSimulation = simulateProgress((value) => { progress.value = value }, () => {
    completeTimer = window.setTimeout(() => { previewState.value = outcome }, 300)
  })
}
function cancelUpload() { stopSimulation(); previewState.value = 'idle'; progress.value = 0 }
function resetUpload() { stopSimulation(); previewState.value = 'idle'; progress.value = 0 }
watch(previewState, (state) => {
  if (state !== 'uploading') stopSimulation()
  if (state === 'success') {
    prototypeSession.statusBySource[mockSourceId] = 'pending'
    prototypeSession.filenameBySource[mockSourceId] = file.value?.name || 'lesson-python.md'
  }
})
onBeforeUnmount(stopSimulation)
</script>
