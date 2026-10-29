<template>
  <section class="page-container">
    <PrototypeToolbar>
      <label>画面 <select v-model="previewState"><option value="editing">编辑中</option><option value="submitting">提交中</option><option value="success">确认成功</option><option value="failure">提交失败</option><option value="rejected">拒绝成功</option></select></label>
      <label>下次操作结果 <select v-model="nextOutcome" :disabled="busy"><option value="success">成功</option><option value="failure">失败</option></select></label>
    </PrototypeToolbar>
    <header class="page-heading"><div><p class="eyebrow">整理的最后一步</p><h1>确认解析草稿</h1><p class="page-heading__description">检查知识点结构，让每一份知识都经过你的确认。</p></div><RouterLink class="text-button" :to="statusPath">返回状态页<AppIcon name="chevron" :size="14" /></RouterLink></header>
    <div class="draft-layout">
      <section class="draft-main card">
        <div class="draft-main__intro"><div><span class="card-kicker">文档解析草稿</span><h2>{{ filename }}</h2><p>示例草稿 · 修改只保留在当前页面，离开后会重置。</p></div><StatusPill :label="completed ? (previewState === 'rejected' ? '模拟已拒绝' : '模拟已确认') : '等待确认'" :tone="completed ? 'success' : 'warning'" /></div>
        <div v-if="previewState === 'failure'" class="inline-alert inline-alert--danger" role="alert"><AppIcon name="alert" /><div><strong>{{ operation === 'reject' ? '模拟拒绝失败' : '模拟提交失败' }}</strong><p>本地编辑内容已保留。可重新操作，无需重新填写。</p></div></div>
        <p v-if="validationFailed" class="form-alert" role="alert"><AppIcon name="alert" :size="16" />请补全标记的标题或正文后再次确认。</p>
        <template v-if="!completed">
          <fieldset class="draft-fieldset" :disabled="busy"><legend class="sr-only">编辑三层知识点草稿</legend><DraftEditor ref="editor" :draft="draft" /></fieldset>
          <div v-if="busy" class="submission-note" role="status"><span class="loading-orb loading-orb--small"></span>正在模拟{{ operation === 'reject' ? '拒绝' : '确认' }}，不会发送请求…</div>
          <div class="draft-actions"><button class="button button--ghost button--danger-text" type="button" :disabled="busy" @click="openReject">拒绝草稿</button><button class="button button--primary" type="button" :disabled="busy" @click="openConfirm"><AppIcon name="check" :size="16" />{{ busy ? '正在模拟提交…' : '确认导入知识库' }}</button></div>
        </template>
        <div v-else class="success-inline" role="status"><SoftIllustration :variant="previewState === 'rejected' ? 'empty' : 'success'" /><h2>{{ previewState === 'rejected' ? '已模拟拒绝这份草稿' : '已模拟确认知识点' }}</h2><p>演示流程已完成，后端和知识库数据均未发生变化。</p><RouterLink class="button button--primary" :to="statusPath">查看模拟状态</RouterLink><RouterLink class="text-button" to="/knowledge">返回示例知识库</RouterLink></div>
      </section>
      <aside class="draft-side"><div class="side-note card"><AppIcon name="spark" :size="23" /><h3>确认前，看一眼这些</h3><ul><li>三层标题都可以直接修改。</li><li>三级知识点正文支持纯文本编辑。</li><li>检查结构和内容，再确认导入。</li></ul></div><div class="side-note side-note--muted card"><span class="card-kicker">原型边界</span><p>本页仅模拟编辑、确认和拒绝反馈。刷新页面会恢复示例草稿，不会保存数据。</p></div></aside>
    </div>
    <ElDialog v-model="confirmVisible" title="确认导入知识库？" width="420px" align-center class="prototype-modal">
      <div class="dialog-notice"><span class="dialog-icon"><AppIcon name="check" :size="24" /></span><p>将以当前知识点结构完成确认。<br /><span>本次为静态演示，不会实际写入知识库。</span></p></div>
      <template #footer><button class="button button--ghost" type="button" @click="confirmVisible = false">继续检查</button><button class="button button--primary" type="button" @click="simulateSubmit('confirm')">确认导入</button></template>
    </ElDialog>
    <ElDialog v-model="rejectVisible" title="拒绝当前草稿？" width="420px" align-center class="prototype-modal">
      <div class="dialog-notice"><span class="dialog-icon dialog-icon--danger"><AppIcon name="alert" :size="24" /></span><p>这份草稿将不会进入知识库。<br /><span>本次仅演示拒绝反馈，不会删除任何数据。</span></p></div>
      <template #footer><button class="button button--ghost" type="button" @click="rejectVisible = false">继续检查</button><button class="button button--danger" type="button" @click="simulateSubmit('reject')">确认拒绝</button></template>
    </ElDialog>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ElDialog } from 'element-plus'
import DraftEditor from '../features/sources/DraftEditor.vue'
import AppIcon from '../components/common/AppIcon.vue'
import PrototypeToolbar from '../components/common/PrototypeToolbar.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import StatusPill from '../components/common/StatusPill.vue'
import { clonePrototypeDraft } from '../mocks/prototype'
import { prototypeSession, mockFilename } from '../mocks/session'

const route = useRoute()
const sourceId = String(route.params.sourceId)
const statusPath = `/sources/${encodeURIComponent(sourceId)}`
const filename = prototypeSession.filenameBySource[sourceId] || mockFilename
const draft = ref(clonePrototypeDraft())
const editor = ref<InstanceType<typeof DraftEditor> | null>(null)
const previewState = ref<'editing' | 'submitting' | 'success' | 'failure' | 'rejected'>('editing')
const nextOutcome = ref<'success' | 'failure'>('success')
const confirmVisible = ref(false)
const rejectVisible = ref(false)
const validationFailed = ref(false)
const operation = ref<'confirm' | 'reject'>('confirm')
const busy = computed(() => previewState.value === 'submitting')
const completed = computed(() => previewState.value === 'success' || previewState.value === 'rejected')
let timer: ReturnType<typeof setTimeout> | undefined

watch(previewState, (state) => {
  if (state !== 'submitting') clearTimeout(timer)
  if (state === 'success' || state === 'rejected') prototypeSession.statusBySource[sourceId] = state === 'success' ? 'confirmed' : 'rejected'
})
function openConfirm() {
  validationFailed.value = !editor.value?.validate()
  if (!validationFailed.value) confirmVisible.value = true
}
function openReject() { rejectVisible.value = true }
function simulateSubmit(action: 'confirm' | 'reject') {
  if (busy.value) return
  confirmVisible.value = false
  rejectVisible.value = false
  operation.value = action
  previewState.value = 'submitting'
  const outcome = nextOutcome.value
  clearTimeout(timer)
  timer = setTimeout(() => {
    previewState.value = outcome === 'failure' ? 'failure' : action === 'reject' ? 'rejected' : 'success'
  }, 1100)
}
onBeforeUnmount(() => clearTimeout(timer))
</script>
