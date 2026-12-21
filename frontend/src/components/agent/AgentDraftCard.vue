<template>
  <section class="message-draft-card" :aria-label="summary ? '会话知识草稿' : '文档解析草稿'">
    <header><strong>{{ summary ? '会话知识草稿' : '文档导入草稿' }}</strong><span>版本 {{ draft.revision }} · {{ statusLabels[draft.status] }}</span></header>
    <template v-if="draft.review_items">
      <p class="review-counts" aria-label="处理项统计">{{ groups.map(group => `${group.label} ${group.items.length} 项`).join(' · ') }}</p>
      <section v-for="group in groups.filter(item => item.items.length)" :key="group.action" class="review-group">
        <h3>{{ group.label }}</h3>
        <details v-for="item in group.items" :key="item.id" :open="group.action !== 'skip'">
          <summary>{{ item.category }} / {{ item.title }}</summary>
          <div class="review-item">
            <p v-if="item.reason">{{ item.reason }}</p>
            <p v-if="item.action === 'skip' && item.target_id">重复于「{{ item.candidates.find(candidate => candidate.id === item.target_id)?.title }}」</p>
            <label>处理方式
              <select :value="item.action" :disabled="disabled" @change="changeAction(item, $event)">
                <option value="add">独立新增</option>
                <option value="merge" :disabled="!item.candidates.some(candidate => candidate.version)">合并到已有知识点</option>
                <option value="skip">跳过</option>
                <option value="review">待确认</option>
              </select>
            </label>
            <template v-if="item.action === 'add'">
              <label>分类 <input v-model="item.category" maxlength="200" :disabled="disabled" /></label>
              <label>知识点标题 <input v-model="item.title" maxlength="200" :disabled="disabled" /></label>
              <label>知识点正文 <textarea v-model="item.content" :disabled="disabled"></textarea></label>
            </template>
            <template v-else-if="item.action === 'merge'">
              <label>合并目标
                <select v-model="item.target_id" :disabled="disabled">
                  <option :value="null" disabled>请选择已有知识点</option>
                  <option v-for="candidate in item.candidates.filter(candidate => candidate.version)" :key="candidate.id" :value="candidate.id">{{ candidate.title }}</option>
                </select>
              </label>
              <label>追加到旧正文末尾 <textarea v-model="item.content" :disabled="disabled"></textarea></label>
              <details v-if="item.target_id">
                <summary>预览合并后的完整正文</summary>
                <pre>{{ mergePreview(item) }}</pre>
              </details>
            </template>
            <div v-if="item.candidates.length" class="review-comparison">
              <details v-for="candidate in item.candidates" :key="candidate.id">
                <summary>已有知识点 · {{ candidate.title }}{{ candidate.version ? '' : '（正文节选）' }}</summary>
                <pre>{{ candidate.content }}</pre>
              </details>
            </div>
            <details>
              <summary>查看本条来源内容</summary>
              <pre>{{ item.source_title }}{{ '\n\n' }}{{ item.source_content }}</pre>
            </details>
          </div>
        </details>
      </section>
      <details class="review-group">
        <summary>查看整理后的完整笔记</summary>
        <pre>{{ draft.markdown }}</pre>
      </details>
    </template>
    <template v-else>
      <h3 v-if="!summary">新增</h3>
      <textarea v-model="markdown" aria-label="编辑 Markdown 草稿" :disabled="disabled"></textarea>
    </template>
    <a v-if="!summary && sourceUrl" class="review-source" :href="sourceUrl" target="_blank" rel="noopener">查看上传原件</a>
    <p v-if="draft.error" role="alert">{{ draft.error }}</p>
    <p v-else-if="!disabled && confirmHint" class="review-hint">{{ confirmHint }}</p>
    <div class="message-draft-card__actions">
      <button type="button" :disabled="disabled || (!!draft.review_items && (!dirty || invalid))" @click="save">{{ saving ? '正在保存…' : '保存草稿' }}</button>
      <button type="button" :disabled="disabled || !!confirmHint" @click="emit('confirm')">确认入库</button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ImportItemEdit, ImportReviewAction, ImportReviewItem, MessageDraft } from '../../features/agent/types'

const props = defineProps<{ draft: MessageDraft; summary?: boolean; saving: boolean; sourceUrl?: string }>()
const markdown = defineModel<string>('markdown', { required: true })
const emit = defineEmits<{ save: [items?: ImportItemEdit[]]; confirm: [] }>()
const disabled = computed(() => props.saving || !['awaiting_review', 'failed'].includes(props.draft.status))
const statusLabels: Record<MessageDraft['status'], string> = { awaiting_review: '待检查', importing: '入库中', completed: '已入库', failed: '待处理', cancelled: '已取消' }
const sections: { action: ImportReviewAction; label: string }[] = [
  { action: 'add', label: '新增' }, { action: 'merge', label: '合并' },
  { action: 'skip', label: '重复或跳过' }, { action: 'review', label: '待确认' },
]
const items = ref<ImportReviewItem[]>([])
watch(() => props.draft.review_items, value => { items.value = (value ?? []).map(item => ({ ...item })) }, { immediate: true })
const groups = computed(() => sections.map(section => ({ ...section, items: items.value.filter(item => item.action === section.action) })))

function fields({ id, action, target_id, category, title, content }: ImportReviewItem): ImportItemEdit {
  return { id, action, target_id, category, title, content }
}
const dirty = computed(() => JSON.stringify(items.value.map(fields)) !== JSON.stringify((props.draft.review_items ?? []).map(fields)))
const invalid = computed(() => items.value.some(item => !item.category.trim() || !item.title.trim()
  || (['add', 'merge'].includes(item.action) && !item.content.trim()) || (item.action === 'merge' && !item.target_id)))
const savedMarkdown = ref(props.draft.markdown)
watch(() => [props.draft.task_id, props.draft.revision], () => { savedMarkdown.value = props.draft.markdown })
const confirmHint = computed(() => {
  if (!props.draft.review_items && markdown.value !== savedMarkdown.value) return '请先保存对草稿的修改。'
  if (invalid.value) return '请填写标题和正文，并为合并项选择目标。'
  if (dirty.value) return '请先保存对草稿的修改。'
  if (items.value.some(item => item.action === 'review')) return '请先处理全部待确认项。'
  return ''
})
function changeAction(item: ImportReviewItem, event: Event) {
  const action = (event.target as HTMLSelectElement).value as ImportReviewAction
  const target = item.candidates.find(candidate => candidate.version)
  item.action = action
  item.target_id = action === 'merge' ? target?.id ?? null : null
  item.reason = null
  if (action !== 'add') {
    item.category = item.source_category
    item.title = item.source_title
  }
  item.content = item.source_content
}
function mergePreview(item: ImportReviewItem) {
  const target = item.candidates.find(candidate => candidate.id === item.target_id)
  if (!target) return ''
  const additions = items.value.filter(other => other.action === 'merge' && other.target_id === target.id).map(other => other.content)
  return [target.content, ...new Set(additions.filter(content => content !== target.content))].join('\n\n')
}
function save() {
  emit('save', props.draft.review_items ? items.value.map(fields) : undefined)
}
</script>

<style scoped>
.message-draft-card { white-space:normal; display:grid; gap:10px; margin-top:16px; padding:14px; border:1px solid var(--ka-border); border-radius:14px; background:var(--ka-surface); min-width:0; }
.message-draft-card header { display:flex; justify-content:space-between; gap:12px; align-items:center; }
.message-draft-card header span, .review-counts, .review-hint { color:var(--ka-text-muted); font-size:12px; }
.message-draft-card textarea, .review-item input, .review-item select { width:100%; padding:8px; border:1px solid var(--ka-border); border-radius:8px; background:#fffdf9; color:inherit; }
.message-draft-card textarea { min-height:150px; resize:vertical; font:13px/1.7 Consolas,monospace; }
.message-draft-card h3, .message-draft-card p { margin:0; }
.message-draft-card h3 { font-size:14px; }
.review-source { justify-self:start; font-size:13px; color:var(--ka-primary); }
.review-group { display:grid; gap:8px; border-top:1px solid var(--ka-border); padding-top:8px; }
.review-group summary { cursor:pointer; overflow-wrap:anywhere; }
.review-item { display:grid; gap:8px; margin:8px 0 4px; padding:10px; border:1px solid var(--ka-border); border-radius:8px; }
.review-item label { display:grid; gap:4px; font-size:13px; }
.review-comparison { display:grid; grid-template-columns:repeat(auto-fit, minmax(min(100%, 200px), 1fr)); gap:8px; }
.review-group pre { max-height:260px; overflow:auto; white-space:pre-wrap; overflow-wrap:anywhere; font:13px/1.6 Consolas,monospace; }
.message-draft-card__actions { display:flex; justify-content:flex-end; gap:8px; }
.message-draft-card button { padding:8px 14px; border:0; border-radius:10px; color:white; background:var(--ka-primary); }
.message-draft-card button:disabled { opacity:.5; cursor:not-allowed; }
</style>
