<template>
  <section class="message-draft-card" :aria-label="summary ? '会话知识草稿' : '文档解析草稿'">
    <header><strong>{{ summary ? '会话知识草稿' : '文档结构草稿' }}</strong><span>版本 {{ draft.revision }} · {{ draft.status === 'awaiting_review' ? '待检查' : draft.status }}</span></header>
    <textarea v-model="markdown" aria-label="编辑 Markdown 草稿" :disabled="disabled"></textarea>
    <p v-if="draft.error" role="alert">{{ draft.error }}</p>
    <div class="message-draft-card__actions"><button type="button" :disabled="disabled" @click="emit('save')">{{ saving ? '正在保存…' : '保存草稿' }}</button><button type="button" :disabled="disabled" @click="emit('confirm')">确认入库</button></div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { MessageDraft } from '../../features/agent/types'

const props = defineProps<{ draft: MessageDraft; summary?: boolean; saving: boolean }>()
const markdown = defineModel<string>('markdown', { required: true })
const emit = defineEmits<{ save: []; confirm: [] }>()
const disabled = computed(() => props.saving || !['awaiting_review', 'failed'].includes(props.draft.status))
</script>

<style scoped>
.message-draft-card { white-space:normal; display:grid; gap:10px; margin-top:16px; padding:14px; border:1px solid var(--ka-border); border-radius:14px; background:var(--ka-surface); }
.message-draft-card header { display:flex; justify-content:space-between; gap:12px; align-items:center; }
.message-draft-card header span { color:var(--ka-text-muted); font-size:12px; }
.message-draft-card textarea { min-height:220px; width:100%; resize:vertical; padding:12px; border:1px solid var(--ka-border); border-radius:10px; background:#fffdf9; font:13px/1.7 Consolas,monospace; }
.message-draft-card__actions { display:flex; justify-content:flex-end; gap:8px; }
.message-draft-card button { justify-self:end; padding:8px 14px; border:0; border-radius:10px; color:white; background:var(--ka-primary); }
.message-draft-card button:disabled { opacity:.5; cursor:not-allowed; }
</style>
