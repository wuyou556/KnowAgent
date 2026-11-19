<template>
  <div class="draft-editor">
    <article v-for="(category, index) in draft.categories" :key="category.uiKey" class="draft-major">
      <div class="draft-major__header"><span class="draft-index">{{ index + 1 }}</span><div class="draft-title-field"><input :id="category.uiKey" v-model="category.title" class="draft-input draft-input--major" :class="{ 'draft-input--error': errors[category.uiKey]?.title }" aria-label="分类标题" :aria-invalid="!!errors[category.uiKey]?.title" /><small v-if="errors[category.uiKey]?.title" class="field-error">{{ errors[category.uiKey]?.title }}</small></div></div>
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
import type { EditableDraft } from '../../types/draft'
import { validateDraftFields, type DraftFieldErrors } from './draftValidation'
const props = defineProps<{ draft: EditableDraft }>()
const errors = ref<DraftFieldErrors>({})
function validate() {
  errors.value = validateDraftFields(props.draft)
  if (!Object.keys(errors.value).length) return true
  void nextTick(() => document.querySelector<HTMLElement>('.draft-input--error')?.focus())
  return false
}
defineExpose({ validate })
</script>
