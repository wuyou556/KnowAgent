<template>
  <div class="draft-editor">
    <article v-for="(major, majorIndex) in draft.majorPoints" :key="major.uiKey" class="draft-major">
      <div class="draft-major__header">
        <span class="draft-index">{{ majorIndex + 1 }}</span>
        <div class="draft-title-field">
          <input :id="major.uiKey" v-model="major.title" class="draft-input draft-input--major" :class="{ 'draft-input--error': errors[major.uiKey]?.title }" aria-label="一级知识点标题" :aria-invalid="!!errors[major.uiKey]?.title" :aria-describedby="errors[major.uiKey]?.title ? `${major.uiKey}-error` : undefined" />
          <small v-if="errors[major.uiKey]?.title" :id="`${major.uiKey}-error`" class="field-error">{{ errors[major.uiKey]?.title }}</small>
        </div>
        <button class="text-button" type="button" :aria-expanded="majorOpen[major.uiKey]" @click="majorOpen[major.uiKey] = !majorOpen[major.uiKey]">{{ majorOpen[major.uiKey] ? '收起' : '展开' }}<AppIcon name="chevron" :size="13" :class="{ 'is-expanded': majorOpen[major.uiKey] }" /></button>
      </div>
      <div v-if="majorOpen[major.uiKey]" class="draft-major__body">
        <article v-for="(sub, subIndex) in major.children" :key="sub.uiKey" class="draft-sub">
          <div class="draft-sub__header">
            <button class="draft-sub__toggle" type="button" :aria-label="`${subOpen[sub.uiKey] ? '收起' : '展开'}${sub.title}`" :aria-expanded="subOpen[sub.uiKey]" @click="subOpen[sub.uiKey] = !subOpen[sub.uiKey]"><AppIcon name="chevron" :size="14" :class="{ 'is-expanded': subOpen[sub.uiKey] }" /></button>
            <span class="draft-index draft-index--sub">{{ majorIndex + 1 }}.{{ subIndex + 1 }}</span>
            <div class="draft-title-field">
              <input :id="sub.uiKey" v-model="sub.title" class="draft-input" :class="{ 'draft-input--error': errors[sub.uiKey]?.title }" aria-label="二级知识点标题" :aria-invalid="!!errors[sub.uiKey]?.title" />
              <small v-if="errors[sub.uiKey]?.title" class="field-error">{{ errors[sub.uiKey]?.title }}</small>
            </div>
          </div>
          <div v-if="subOpen[sub.uiKey]" class="draft-sub__body">
            <article v-for="(leaf, leafIndex) in sub.children" :key="leaf.uiKey" class="draft-leaf">
              <div class="draft-leaf__heading"><span class="draft-leaf__badge">{{ majorIndex + 1 }}.{{ subIndex + 1 }}.{{ leafIndex + 1 }}</span><span class="draft-leaf__label">三级知识点</span></div>
              <label class="draft-field"><span>标题</span><input :id="leaf.uiKey" v-model="leaf.title" class="draft-input" aria-label="三级知识点标题" :class="{ 'draft-input--error': errors[leaf.uiKey]?.title }" :aria-invalid="!!errors[leaf.uiKey]?.title" /><small v-if="errors[leaf.uiKey]?.title" class="field-error">{{ errors[leaf.uiKey]?.title }}</small></label>
              <label class="draft-field"><span>内容</span><textarea v-model="leaf.content" class="draft-textarea" aria-label="三级知识点正文" :class="{ 'draft-input--error': errors[leaf.uiKey]?.content }" :aria-invalid="!!errors[leaf.uiKey]?.content" rows="4"></textarea><small v-if="errors[leaf.uiKey]?.content" class="field-error">{{ errors[leaf.uiKey]?.content }}</small></label>
            </article>
          </div>
        </article>
      </div>
    </article>
  </div>
</template>

<script setup lang="ts">
import { nextTick, reactive, ref } from 'vue'
import type { EditableDraft } from '../../types/draft'
import { validateDraftFields, type DraftFieldErrors } from './draftValidation'
import AppIcon from '../../components/common/AppIcon.vue'

const props = defineProps<{ draft: EditableDraft }>()
const errors = ref<DraftFieldErrors>({})
const majorOpen = reactive<Record<string, boolean>>({})
const subOpen = reactive<Record<string, boolean>>({})

for (const major of props.draft.majorPoints) {
  majorOpen[major.uiKey] = true
  for (const sub of major.children) subOpen[sub.uiKey] = true
}

function validate() {
  errors.value = validateDraftFields(props.draft)
  if (!Object.keys(errors.value).length) return true
  for (const major of props.draft.majorPoints) {
    majorOpen[major.uiKey] = true
    for (const sub of major.children) subOpen[sub.uiKey] = true
  }
  void nextTick(() => {
    const firstInvalid = document.querySelector<HTMLElement>('.draft-input--error')
    firstInvalid?.focus()
    firstInvalid?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  })
  return false
}

defineExpose({ validate })
</script>
