<template>
  <section class="page-container page-container--narrow">
    <header class="page-heading"><div><p class="eyebrow">创建新的知识来源</p><h1>上传 Markdown</h1><p class="page-heading__description">上传一份文档，KnowAgent 会帮你整理成可确认的知识点草稿。</p></div><span class="upload-service-note">文件将发送到当前配置的 KnowAgent 服务</span></header>
    <SourceStatusEntry v-if="uploadState !== 'uploading' && uploadState !== 'success'" />
    <section v-if="uploadState === 'idle' || uploadState === 'error'" class="upload-card card"><div class="upload-card__intro"><div><span class="card-kicker">STEP 01</span><h2>选择一份 Markdown 文档</h2><p>支持 .md 和 .markdown 格式，单个文件不超过 10 MiB。</p></div><SoftIllustration variant="upload" /></div><UploadDropzone :file="file" @select="selectFile" @remove="removeFile" @submit="startUpload" /><p v-if="validationError || errorMessage" class="form-alert" role="alert"><AppIcon name="alert" :size="15" />{{ validationError || errorMessage }}</p><div class="upload-card__footer"><span>上传完成后会进入解析状态页。</span><RouterLink to="/knowledge" class="text-button">返回知识库</RouterLink></div></section>
    <section v-else-if="uploadState === 'cancelled'" class="state-panel card"><SoftIllustration variant="empty" /><StatusPill label="已取消等待" tone="neutral" /><h2>已停止等待上传结果</h2><p>如果服务端已经接收文件，文件仍可能继续处理。请确认后再决定是否重新上传。</p><button class="button button--secondary" type="button" @click="resumeUpload">返回上传</button></section>
    <section v-else-if="uploadState === 'uploading'" class="state-panel card"><div class="progress-card__icon"><AppIcon name="upload" :size="27" /></div><StatusPill label="正在上传" tone="progress" /><h2>正在把文档交给 KnowAgent</h2><p>{{ file?.name }}</p><div class="progress-track"><span :style="{ width: `${progress ?? 0}%` }"></span></div><strong v-if="progress !== undefined" class="progress-value">{{ progress }}%</strong><span v-if="progress === 100">文件已传输，正在等待服务端确认；这不代表解析完成。</span><span v-if="progress === undefined">正在传输，服务端未提供可计算的总大小。</span><button class="button button--ghost" type="button" @click="cancelUpload">取消上传</button></section>
    <section v-else class="state-panel card"><SoftIllustration variant="success" /><StatusPill label="上传成功" tone="success" /><h2>文档已上传，等待解析</h2><p>{{ file?.name }}</p><RouterLink class="button button--primary" :to="sourcePath">查看解析状态</RouterLink></section>
  </section>
</template>
<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { onBeforeRouteLeave, RouterLink, useRouter } from 'vue-router'
import { uploadMarkdown } from '../api/upload'
import AppIcon from '../components/common/AppIcon.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import StatusPill from '../components/common/StatusPill.vue'
import UploadDropzone from '../features/upload/UploadDropzone.vue'
import SourceStatusEntry from '../features/sources/SourceStatusEntry.vue'
import { saveRecentSource } from '../utils/sourceSession'
import type { UploadState } from '../types/request'
import { toApiError, type ApiError } from '../utils/errors'

const router = useRouter()
const file = ref<File | null>(null)
const uploadState = ref<UploadState>('idle')
const progress = ref<number | undefined>(0)
const validationError = ref('')
const errorMessage = ref('')
const sourcePath = ref('/knowledge')
let controller: AbortController | undefined
let disposed = false

function selectFile(selected: File) {
  if (uploadState.value === 'uploading') return
  file.value = null
  uploadState.value = 'idle'
  validationError.value = ''
  errorMessage.value = ''
  if (!/\.(md|markdown)$/i.test(selected.name)) { validationError.value = '请选择 .md 或 .markdown 文件。'; return }
  if (selected.size > 10 * 1024 * 1024) { validationError.value = '文件不能超过 10 MiB。'; return }
  if (selected.size === 0) { validationError.value = '文件不能为空。'; return }
  file.value = selected
}
function removeFile() { file.value = null; validationError.value = ''; errorMessage.value = '' }
function describeError(error: ApiError): string {
  if (error.status === 409 && error.existingFilename) return `内容与已有文件重复：${error.existingFilename}`
  if (error.status === 409) return error.message
  if (error.kind === 'timeout' || error.kind === 'network' || error.kind === 'invalid_response' || (error.status ?? 0) >= 500) {
    return `${error.message} 上传结果暂时无法确认，服务端可能已接收文件；当前没有按内容查询 source 的接口，再次上传可能提示重复。`
  }
  return error.message
}
async function startUpload() {
  if (uploadState.value === 'uploading') return
  if (!file.value) { validationError.value = '请先选择文件。'; return }
  controller?.abort()
  const current = new AbortController()
  controller = current
  uploadState.value = 'uploading'
  progress.value = 0
  validationError.value = ''
  errorMessage.value = ''
  try {
    const result = await uploadMarkdown(file.value, { signal: current.signal, onProgress: (value) => { if (!disposed && !current.signal.aborted) progress.value = value.percentage === undefined ? undefined : Math.max(0, Math.min(100, value.percentage)) } })
    if (disposed || current.signal.aborted) return
    progress.value = 100
    saveRecentSource({ sourceId: result.source_id, filename: result.filename, createdAt: result.created_at })
    sourcePath.value = `/sources/${encodeURIComponent(result.source_id)}`
    uploadState.value = 'success'
    void router.push(sourcePath.value).catch(() => { /* The success link remains available. */ })
  } catch (cause) {
    if (disposed) return
    const error = toApiError(cause)
    if (error.kind === 'cancelled') { uploadState.value = 'cancelled'; progress.value = 0; return }
    errorMessage.value = describeError(error)
    uploadState.value = 'error'
  } finally {
    if (controller === current) controller = undefined
  }
}
function cancelUpload() { controller?.abort() }
function resumeUpload() { uploadState.value = 'idle'; errorMessage.value = ''; progress.value = 0 }
onBeforeRouteLeave(() => uploadState.value !== 'uploading' || window.confirm('离开将停止当前上传请求，但不会撤回服务端已接收的文件。是否离开？'))
onBeforeUnmount(() => { disposed = true; controller?.abort() })
</script>
