<template>
  <div class="upload-zone" :class="{ 'upload-zone--dragging': dragging, 'upload-zone--filled': file }" @dragenter.prevent="dragging = true" @dragover.prevent="dragging = true" @dragleave.prevent="dragging = false" @drop.prevent="handleDrop">
    <input ref="input" class="upload-zone__input" type="file" accept=".md,.markdown,text/markdown" aria-label="选择 Markdown 文件" @change="handleChange" />
    <template v-if="!file">
      <div class="upload-zone__icon"><AppIcon name="upload" :size="26" /></div>
      <strong>拖拽 Markdown 文件到这里</strong><span>给你的知识，找一个有序的家</span><small>支持 .md / .markdown，最大 10 MiB</small>
      <button class="button button--secondary upload-zone__button" type="button" @click="openPicker">选择文件</button>
    </template>
    <template v-else>
      <div class="upload-file"><span class="upload-file__icon"><AppIcon name="file" /></span><div class="upload-file__meta"><strong>{{ file.name }}</strong><span>{{ formatFileSize(file.size) }}</span></div><button class="icon-button" type="button" aria-label="移除文件" @click="emit('remove')"><AppIcon name="close" :size="17" /></button></div>
      <div class="upload-zone__actions"><button class="button button--ghost" type="button" @click="openPicker">更换文件</button><button class="button button--primary" type="button" @click="emit('submit')">开始模拟上传<AppIcon name="upload" :size="16" /></button></div>
    </template>
  </div>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import AppIcon from '../../components/common/AppIcon.vue'
defineProps<{ file: File | null }>()
const emit = defineEmits<{ select: [file: File]; remove: []; submit: [] }>()
const input = ref<HTMLInputElement | null>(null)
const dragging = ref(false)
function openPicker() { input.value?.click() }
function handleChange(event: Event) {
  const target = event.target as HTMLInputElement
  const selected = target.files?.[0]
  if (selected) emit('select', selected)
  target.value = ''
}
function handleDrop(event: DragEvent) {
  dragging.value = false
  const dropped = event.dataTransfer?.files?.[0]
  if (dropped) emit('select', dropped)
}
function formatFileSize(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${Math.round(size / 1024)} KiB`
  return `${(size / (1024 * 1024)).toFixed(1)} MiB`
}
</script>
