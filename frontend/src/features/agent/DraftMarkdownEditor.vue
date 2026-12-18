<template>
  <section class="draft-editor" aria-label="Markdown 草稿">
    <div class="draft-editor__toolbar" role="group" aria-label="草稿展示模式">
      <button type="button" :aria-pressed="mode === 'source'" :class="{ 'is-active': mode === 'source' }" @click="mode = 'source'">源码</button>
      <button type="button" :aria-pressed="mode === 'preview'" :class="{ 'is-active': mode === 'preview' }" @click="mode = 'preview'">预览</button>
    </div>
    <div v-if="mode === 'source'" class="draft-editor__source">
      <pre ref="highlightLayer" class="draft-editor__highlight" aria-hidden="true"><code v-html="highlightedMarkdown"></code></pre>
      <textarea :value="modelValue" aria-label="编辑 Markdown 草稿" :disabled="disabled" spellcheck="false" @input="onInput" @scroll="syncScroll"></textarea>
    </div>
    <div v-else class="draft-editor__preview" aria-label="Markdown 预览" @click="copyCode" v-html="renderMarkdown(modelValue)"></div>
    <div class="draft-editor__footer"><span>{{ modelValue.length }} 字符</span><button type="button" @click="copyMarkdown">{{ copyLabel }}</button></div>
    <p v-if="copyError" class="draft-editor__error" role="alert">复制失败，请检查剪贴板权限。</p>
  </section>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import hljs from 'highlight.js/lib/core'
import markdownLanguage from 'highlight.js/lib/languages/markdown'
import { renderMarkdown } from './markdown'

hljs.registerLanguage('markdown', markdownLanguage)
const props = defineProps<{ modelValue: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const mode = ref<'source' | 'preview'>('source')
const highlightLayer = ref<HTMLPreElement | null>(null)
const copyLabel = ref('复制 Markdown')
const copyError = ref(false)
const highlightedMarkdown = computed(() => hljs.highlight(props.modelValue, { language: 'markdown' }).value + '\n')
function onInput(event: Event) { copyLabel.value = '复制 Markdown'; emit('update:modelValue', (event.target as HTMLTextAreaElement).value) }
function syncScroll(event: Event) {
  const textarea = event.target as HTMLTextAreaElement
  if (highlightLayer.value) { highlightLayer.value.scrollTop = textarea.scrollTop; highlightLayer.value.scrollLeft = textarea.scrollLeft }
}
async function copyMarkdown() {
  try { await navigator.clipboard.writeText(props.modelValue); copyLabel.value = '已复制'; copyError.value = false }
  catch { copyLabel.value = '复制 Markdown'; copyError.value = true }
}
async function copyCode(event: MouseEvent) {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('.agent-code-copy')
  const code = button?.parentElement?.nextElementSibling?.querySelector('code')
  if (!button || !code) return
  try { await navigator.clipboard.writeText(code.textContent || ''); button.textContent = '已复制' }
  catch { button.textContent = '复制失败' }
}
</script>
<style scoped>
.draft-editor { overflow:hidden; border:1px solid var(--ka-border); border-radius:14px; color:var(--ka-text); background:#fffdf8; }
.draft-editor__toolbar { display:flex; gap:4px; padding:8px 10px; border-bottom:1px solid var(--ka-border); }
.draft-editor__toolbar button,.draft-editor__footer button { padding:6px 11px; border:0; border-radius:8px; color:var(--ka-text-secondary); background:transparent; font-size:13px; }
.draft-editor__toolbar button.is-active { color:var(--ka-primary-hover); background:var(--ka-primary-soft); font-weight:700; }
.draft-editor__source { position:relative; height:260px; }
.draft-editor__source textarea,.draft-editor__highlight { position:absolute; inset:0; width:100%; height:100%; margin:0; padding:14px; overflow:auto; border:0; font:14px/1.7 Consolas,"Courier New",monospace; letter-spacing:normal; tab-size:4; white-space:pre-wrap; overflow-wrap:anywhere; }
.draft-editor__source textarea { resize:none; outline:0; color:transparent; caret-color:var(--ka-text); background:transparent; -webkit-text-fill-color:transparent; }
.draft-editor__source textarea::selection { background:rgba(233,154,61,.25); }.draft-editor__source:focus-within { outline:2px solid var(--ka-primary); outline-offset:-2px; }
.draft-editor__highlight { pointer-events:none; color:var(--ka-text); }.draft-editor__highlight code { font:inherit; }
.draft-editor__highlight :deep(.hljs-section),.draft-editor__highlight :deep(.hljs-strong),.draft-editor__highlight :deep(.hljs-bullet) { color:#b36527; }
.draft-editor__highlight :deep(.hljs-link),.draft-editor__highlight :deep(.hljs-string),.draft-editor__highlight :deep(.hljs-code) { color:#63805a; }.draft-editor__highlight :deep(.hljs-emphasis),.draft-editor__highlight :deep(.hljs-quote) { color:#a46c43; }
.draft-editor__preview { min-height:260px; max-height:440px; overflow:auto; padding:14px 18px; line-height:1.8; overflow-wrap:anywhere; }
.draft-editor__preview :deep(h1),.draft-editor__preview :deep(h2),.draft-editor__preview :deep(h3) { margin:18px 0 10px; line-height:1.4; }.draft-editor__preview :deep(pre) { overflow:auto; padding:14px; border-radius:0 0 10px 10px; background:#f7ebdd; }.draft-editor__preview :deep(blockquote) { margin:12px 0; padding:1px 14px; border-left:3px solid var(--ka-primary); color:var(--ka-text-secondary); }.draft-editor__preview :deep(table) { display:block; max-width:100%; overflow:auto; border-collapse:collapse; }.draft-editor__preview :deep(td),.draft-editor__preview :deep(th) { padding:6px 10px; border:1px solid var(--ka-border); }.draft-editor__preview :deep(a) { color:var(--ka-primary-hover); text-decoration:underline; }.draft-editor__preview :deep(.agent-code-head) { display:flex; justify-content:space-between; margin-top:14px; padding:7px 12px; border-radius:10px 10px 0 0; background:#f2dfc9; }.draft-editor__preview :deep(.agent-code-head + pre) { margin-top:0; }.draft-editor__preview :deep(.agent-code-copy) { border:0; color:var(--ka-text); background:transparent; }
.draft-editor__footer { display:flex; align-items:center; justify-content:space-between; padding:5px 10px; border-top:1px solid var(--ka-border); color:var(--ka-text-muted); font-size:12px; }.draft-editor__footer button:hover { color:var(--ka-primary-hover); }.draft-editor__error { margin:0; padding:0 14px 10px; color:var(--color-danger); font-size:12px; }
</style>
