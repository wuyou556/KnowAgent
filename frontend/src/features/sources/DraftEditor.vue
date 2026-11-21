<template>
  <div class="draft-editor">
    <article v-for="(category, index) in draft.categories" :key="category.uiKey" class="draft-major">
      <div class="draft-major__header"><span class="draft-index">{{ index + 1 }}</span><div class="draft-title-field">
        <label class="draft-field"><span>目标分类</span><select class="draft-input" aria-label="目标分类" :value="category.categoryId ?? ''" @change="selectCategory(category, ($event.target as HTMLSelectElement).value)">
          <option value="">新建分类</option>
          <option v-if="category.categoryId && !categories.some(item => item.id === category.categoryId)" :value="category.categoryId">当前分类已失效：{{ category.title }}</option>
          <option v-for="item in categories" :key="item.id" :value="item.id">{{ item.title }}</option>
        </select></label>
        <label class="draft-field"><span>{{ category.categoryId ? '已有分类名称' : '新分类名称' }}</span><input :id="category.uiKey" v-model="category.title" class="draft-input" :readonly="category.categoryId !== null" :class="{ 'draft-input--error': errors[category.uiKey]?.title }" aria-label="分类标题" :aria-invalid="!!errors[category.uiKey]?.title" /><small v-if="errors[category.uiKey]?.title" class="field-error">{{ errors[category.uiKey]?.title }}</small></label>
      </div></div>
      <div class="draft-major__body">
        <article v-for="(point, pointIndex) in category.knowledgePoints" :key="point.uiKey" class="draft-leaf">
          <div class="draft-leaf__heading"><span class="draft-leaf__badge">{{ index + 1 }}.{{ pointIndex + 1 }}</span><span class="draft-leaf__label">知识点</span></div>
          <label class="draft-field"><span>标题</span><input :id="point.uiKey" v-model="point.title" class="draft-input" aria-label="知识点标题" :class="{ 'draft-input--error': errors[point.uiKey]?.title }" :aria-invalid="!!errors[point.uiKey]?.title" /><small v-if="errors[point.uiKey]?.title" class="field-error">{{ errors[point.uiKey]?.title }}</small></label>
          <label class="draft-field"><span>Markdown 内容</span><textarea v-model="point.content" class="draft-textarea" aria-label="知识点正文" :class="{ 'draft-input--error': errors[point.uiKey]?.content }" :aria-invalid="!!errors[point.uiKey]?.content" rows="6"></textarea><small v-if="errors[point.uiKey]?.content" class="field-error">{{ errors[point.uiKey]?.content }}</small></label>
        </article>
      </div>
    </article>
  </div>
</template>
<script setup lang="ts">
import { nextTick, ref } from 'vue'
import type { EditableCategory, EditableDraft } from '../../types/draft'
import { validateDraftFields, type DraftFieldErrors } from './draftValidation'
const props = defineProps<{ draft: EditableDraft; categories: Array<{ id: string; title: string }> }>()
function selectCategory(category: EditableCategory, id: string) {
  const selected = props.categories.find(item => item.id === id)
  category.categoryId = selected?.id ?? null
  if (selected) category.title = selected.title
}
const errors = ref<DraftFieldErrors>({})
function validate() {
  errors.value = validateDraftFields(props.draft)
  for (const category of props.draft.categories) {
    if (category.categoryId && !props.categories.some(item => item.id === category.categoryId)) {
      errors.value[category.uiKey] = { title: '目标分类已失效，请重新选择或新建' }
    }
  }
  if (!Object.keys(errors.value).length) return true
  void nextTick(() => document.querySelector<HTMLElement>('.draft-input--error')?.focus())
  return false
}
defineExpose({ validate })
</script>
