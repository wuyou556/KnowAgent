<template>
  <section class="page-container">
    <header class="page-heading"><div><p class="eyebrow">整理的最后一步</p><h1>确认解析草稿</h1><p class="page-heading__description">检查知识点结构，让每一份知识都经过你的确认。</p></div><RouterLink class="text-button" :to="statusPath">返回状态页<AppIcon name="chevron" :size="14" /></RouterLink></header>
    <section v-if="loading" class="state-panel card"><div class="loading-orb"></div><strong>正在读取解析草稿</strong><span>正在读取 source {{ sourceId }}。</span></section>
    <section v-else-if="loadError" class="state-panel card state-panel--error" role="alert"><SoftIllustration variant="error" /><strong>解析草稿暂时无法读取</strong><span>{{ loadError.message }}</span><div class="state-panel__actions"><button class="button button--secondary" type="button" @click="loadDraft">重新加载</button><RouterLink class="text-button" :to="statusPath">返回状态页</RouterLink></div></section>
    <section v-else-if="!editableDraft" class="state-panel card"><SoftIllustration variant="empty" /><strong>{{ result?.parse_status === 'awaiting_confirm' ? '当前没有可编辑的草稿' : '这份来源当前不在待确认状态' }}</strong><span>{{ result?.parse_status === 'awaiting_confirm' ? '服务端尚未返回有效解析结果，请稍后刷新。' : `当前状态：${result?.parse_status || '未知'}` }}</span><RouterLink class="button button--secondary" :to="statusPath">返回状态页</RouterLink></section>
    <div v-else class="draft-layout">
      <section class="draft-main card">
        <div class="draft-main__intro"><div><span class="card-kicker">文档解析草稿</span><h2>{{ filename || sourceId }}</h2><p>修改只保留在当前页面，确认成功后由服务端重新生成最终知识树。</p></div><StatusPill :label="result?.parse_status === 'awaiting_confirm' ? '等待确认' : '状态已变化'" :tone="result?.parse_status === 'awaiting_confirm' ? 'warning' : 'neutral'" /></div>
        <div v-if="editableDraft.parseMethod === 'full_text_fallback'" class="inline-alert inline-alert--warning" role="alert"><AppIcon name="alert" /><div><strong>已使用全文 LLM 兜底解析</strong><p>正文可能经过改写或遗漏，请对照原文检查。{{ editableDraft.fallbackReason ? `原因：${editableDraft.fallbackReason}` : '' }}</p></div></div>
        <div v-else class="inline-alert" role="status"><div><strong>按标题切分原文</strong><p>正文来自原始 Markdown，分类由模型建议。</p></div></div>
        <div v-if="categoriesError" class="inline-alert inline-alert--danger" role="alert"><div><strong>无法加载已有分类</strong><p>{{ categoriesError }}</p><button class="text-button" type="button" @click="loadCategories">重新加载分类</button></div></div>
        <div v-if="submitError" class="inline-alert inline-alert--danger" role="alert"><AppIcon name="alert" /><div><strong>提交没有完成</strong><p>{{ submitError.message }} 编辑内容已保留，请先查询当前状态后再重试。</p></div></div>
        <div v-if="needsStatusCheck" class="inline-alert inline-alert--warning" role="status"><AppIcon name="clock" /><div><strong>需要确认服务端状态</strong><p>为避免重复提交，请先查询这份 source 的最新状态。</p><button class="text-button" type="button" :disabled="checking" @click="checkCurrentStatus">{{ checking ? '正在查询…' : '查询当前状态' }}</button></div></div>
        <div v-if="statusError" class="inline-alert inline-alert--danger" role="alert"><AppIcon name="alert" /><div><strong>状态查询失败</strong><p>{{ statusError.message }}</p></div></div>
        <p v-if="validationFailed" class="form-alert" role="alert"><AppIcon name="alert" :size="16" />请补全标记的标题或正文后再次确认。</p>
        <div class="draft-category-refresh"><button class="text-button" type="button" :disabled="categoriesLoading || busy" @click="loadCategories">{{ categoriesLoading ? '正在加载分类…' : '刷新已有分类' }}</button></div>
        <fieldset class="draft-fieldset" :disabled="busy || !canWrite"><legend class="sr-only">编辑分类和知识点草稿</legend><DraftEditor ref="editor" :draft="editableDraft" :categories="categories" /></fieldset>
        <div v-if="busy" class="submission-note" role="status"><span class="loading-orb loading-orb--small"></span>正在提交到 KnowAgent…</div>
        <div class="draft-actions"><button class="button button--ghost button--danger-text" type="button" :disabled="!canWrite" @click="openReject">拒绝草稿</button><button class="button button--primary" type="button" :disabled="!canWrite || categoriesLoading || !!categoriesError" @click="openConfirm"><AppIcon name="check" :size="16" />{{ busy ? '正在提交…' : '确认导入知识库' }}</button></div>
      </section>
      <aside class="draft-side"><div class="side-note card"><AppIcon name="spark" :size="23" /><h3>确认前，看一眼这些</h3><ul><li>可以选择已有分类，或修改新分类名称。</li><li>知识点正文支持 Markdown 编辑。</li><li>确认和拒绝会写入服务端。</li></ul></div><div class="side-note side-note--muted card"><span class="card-kicker">编辑提示</span><p>提交失败时当前编辑内容会保留在页面中；先查询状态，确认仍可操作后再重试。</p></div></aside>
    </div>
    <ElDialog v-model="confirmVisible" title="确认导入知识库？" width="420px" align-center class="prototype-modal"><div class="dialog-notice"><span class="dialog-icon"><AppIcon name="check" :size="24" /></span><p>将以当前知识点结构完成确认。<br /><span>服务端会生成完整标题和章节目录。</span></p></div><template #footer><button class="button button--ghost" type="button" @click="confirmVisible = false">继续检查</button><button class="button button--primary" type="button" :disabled="busy" @click="submitAction('confirm')">确认导入</button></template></ElDialog>
    <ElDialog v-model="rejectVisible" title="拒绝当前草稿？" width="420px" align-center class="prototype-modal"><div class="dialog-notice"><span class="dialog-icon dialog-icon--danger"><AppIcon name="alert" :size="24" /></span><p>这份草稿将不会进入知识库。<br /><span>原始 source 会保留，解析草稿将被服务端清除。</span></p></div><template #footer><button class="button button--ghost" type="button" @click="rejectVisible = false">继续检查</button><button class="button button--danger" type="button" :disabled="busy" @click="submitAction('reject')">确认拒绝</button></template></ElDialog>
  </section>
</template>
<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ElDialog } from 'element-plus'
import AppIcon from '../components/common/AppIcon.vue'
import SoftIllustration from '../components/common/SoftIllustration.vue'
import StatusPill from '../components/common/StatusPill.vue'
import DraftEditor from '../features/sources/DraftEditor.vue'
import { createDraftSession } from '../features/sources/draftSession'
import { getRecentSource } from '../utils/sourceSession'
import { getKnowledgeTree } from '../api/knowledge'
import { toApiError } from '../utils/errors'

const route = useRoute()
const router = useRouter()
const sourceId = String(route.params.sourceId)
const statusPath = `/sources/${encodeURIComponent(sourceId)}`
const filename = getRecentSource(sourceId)?.filename || ''
const session = createDraftSession(sourceId)
const { result, draft: editableDraft, loading, busy, checking, loadError, submitError, statusError, needsStatusCheck, canWrite, load, checkStatus, submit } = session
const categories = ref<Array<{ id: string; title: string }>>([])
const categoriesLoading = ref(false)
const categoriesError = ref<string | null>(null)
let categoriesController: AbortController | undefined
async function loadCategories() {
  categoriesController?.abort()
  const controller = new AbortController()
  categoriesController = controller
  categoriesLoading.value = true
  categoriesError.value = null
  try {
    const result = await getKnowledgeTree({ signal: controller.signal })
    if (!controller.signal.aborted) categories.value = result.categories.map(({ id, title }) => ({ id, title }))
  } catch (error) {
    if (!controller.signal.aborted) categoriesError.value = toApiError(error).message
  } finally {
    if (categoriesController === controller) categoriesLoading.value = false
  }
}
const validationFailed = ref(false)
const confirmVisible = ref(false)
const rejectVisible = ref(false)
const editor = ref<InstanceType<typeof DraftEditor> | null>(null)

function loadDraft() {
  validationFailed.value = false
  void load()
}
function checkCurrentStatus() {
  validationFailed.value = false
  void checkStatus()
}
function openConfirm() {
  if (categoriesLoading.value || categoriesError.value) return
  validationFailed.value = !editor.value?.validate()
  if (!validationFailed.value) confirmVisible.value = true
}
function openReject() { rejectVisible.value = true }
async function submitAction(action: 'confirm' | 'reject') {
  confirmVisible.value = false
  rejectVisible.value = false
  if (action === 'confirm' && (categoriesLoading.value || categoriesError.value || !editor.value?.validate())) return
  const succeeded = await submit(action)
  if (!succeeded || !result.value) return
  await router.push(action === 'confirm' ? '/knowledge' : statusPath)
}

onMounted(() => { loadDraft(); void loadCategories() })
onBeforeUnmount(() => { categoriesController?.abort(); session.dispose() })
</script>
