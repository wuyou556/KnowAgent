<template>
  <section class="source-status-entry" aria-label="查看文档解析状态">
    <div class="source-status-entry__header">
      <div class="source-status-entry__heading">
        <AppIcon name="clock" :size="18" />
        <h2>上传记录</h2>
        <span v-if="result" class="source-status-entry__count">共 {{ result.total }} 份文档</span>
      </div>
      <button class="text-button" type="button" :disabled="loading" @click="load()">{{ loading ? '读取中…' : '刷新记录' }}</button>
    </div>
    <p class="source-status-entry__hint">全部状态的文档按上传时间倒序排列，可随时进入解析状态页继续处理。</p>
    <div v-if="listError" class="source-status-entry__error" role="alert">
      <span>{{ listError.message }}{{ result ? ' 下方保留上次查询结果，状态可能已变化。' : '' }}</span>
      <button class="text-button" type="button" :disabled="loading" @click="load()">重试</button>
    </div>
    <div v-if="loading" class="source-status-entry__message" role="status">正在读取上传记录…</div>
    <template v-else-if="result">
      <div v-if="!result.items.length" class="source-status-entry__message">
        <span>{{ result.total === 0 ? '还没有上传记录，上传文档后可在这里查看。' : '当前页暂无记录，请刷新或返回上一页。' }}</span>
      </div>
      <ul v-else class="source-status-entry__list" aria-label="服务端上传记录">
        <li v-for="item in result.items" :key="item.source_id" class="source-status-entry__record">
          <AppIcon name="file" :size="18" class="source-status-entry__file-icon" />
          <div class="source-status-entry__file">
            <RouterLink class="source-status-entry__filename" :to="{ name: 'source-status', params: { sourceId: item.source_id } }">{{ item.filename }}</RouterLink>
            <small>上传于 <time :datetime="item.created_at">{{ formatCreatedAt(item.created_at) }}</time> · Source ID：{{ item.source_id }}</small>
          </div>
          <StatusPill :label="sourceStatusPresentation(item.status).label" :tone="sourceStatusPresentation(item.status).tone" />
          <div class="source-status-entry__actions">
            <RouterLink class="text-button" :to="{ name: 'source-status', params: { sourceId: item.source_id } }" :aria-label="`查看 ${item.filename} 的解析状态`">查看解析状态</RouterLink>
            <RouterLink v-if="item.status === 'awaiting_confirm'" class="text-button" :to="{ name: 'source-confirm', params: { sourceId: item.source_id } }" :aria-label="`确认 ${item.filename} 的草稿`">确认草稿</RouterLink>
          </div>
        </li>
      </ul>
    </template>
    <nav v-if="result && (result.total > 0 || result.page > 1)" class="source-status-entry__pagination" aria-label="上传记录分页">
      <span>第 {{ page }} / {{ totalPages }} 页 · 每页 {{ result.page_size }} 条</span>
      <div>
        <button class="button button--ghost" type="button" :disabled="loading || page <= 1" @click="load(page - 1)">上一页</button>
        <button class="button button--ghost" type="button" :disabled="loading || page >= totalPages" @click="load(page + 1)">下一页</button>
      </div>
    </nav>
    <details class="source-status-entry__lookup">
      <summary>按 Source ID 查找</summary>
      <form @submit.prevent="openSource">
        <label :for="inputId">Source ID</label>
        <div class="source-status-entry__form-row">
          <input :id="inputId" v-model="sourceId" type="text" placeholder="输入文档的 Source ID（UUID）" autocomplete="off" spellcheck="false" :aria-invalid="Boolean(error)" :aria-describedby="`${inputId}-help${error ? ` ${inputId}-error` : ''}`" @input="error = ''" />
          <button class="button button--secondary" type="submit">查看状态</button>
        </div>
        <p :id="`${inputId}-help`" class="source-status-entry__hint">也可输入已知的文档 ID，直接查询服务端当前状态。</p>
        <p v-if="error" :id="`${inputId}-error`" class="source-status-entry__error" role="alert">{{ error }}</p>
      </form>
    </details>
  </section>
</template>

<script setup lang="ts">
import { ref, useId } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import AppIcon from '../../components/common/AppIcon.vue'
import StatusPill from '../../components/common/StatusPill.vue'
import { useSourceList } from '../../composables/useSourceList'
import { sourceStatusPresentation } from './statusPresentation'
import { parseSourceId } from './sourceId'

const router = useRouter()
const { result, loading, error: listError, page, totalPages, load } = useSourceList()
const dateFormatter = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
const formatCreatedAt = (value: string) => dateFormatter.format(new Date(value))
const inputId = `source-status-${useId()}`
const sourceId = ref('')
const error = ref('')

async function openSource() {
  const parsed = parseSourceId(sourceId.value)
  if (!parsed) {
    error.value = sourceId.value.trim() ? '请输入有效的 Source ID（UUID），请勿输入文件名或页面地址。' : '请输入要查询的 Source ID。'
    return
  }
  error.value = ''
  try {
    await router.push({ name: 'source-status', params: { sourceId: parsed } })
  } catch {
    error.value = '暂时无法打开状态页，请重试。'
  }
}
</script>

<style scoped>
.source-status-entry { margin-bottom: 24px; padding: 16px 20px; border: 1px solid var(--color-border); border-radius: var(--radius-card); background: var(--color-surface); }
.source-status-entry__header, .source-status-entry__heading { display: flex; align-items: center; gap: 8px; }
.source-status-entry__header { justify-content: space-between; gap: 12px; }
.source-status-entry__heading { flex-wrap: wrap; color: var(--color-brand); }
.source-status-entry__heading h2 { margin: 0; color: var(--color-ink); font-size: 16px; }
.source-status-entry__count { color: var(--color-muted); font-size: 12px; }
.source-status-entry__list { max-height: 360px; overflow-y: auto; margin: 12px 0 0; padding: 0 4px 0 0; list-style: none; }
.source-status-entry__record { display: grid; grid-template-columns: 18px minmax(0, 1fr) auto auto; align-items: center; gap: 12px; padding: 12px 0; border-top: 1px solid var(--color-border); }
.source-status-entry__file-icon { color: var(--color-muted); }
.source-status-entry__file { display: grid; min-width: 0; gap: 4px; overflow-wrap: anywhere; }
.source-status-entry__file small { color: var(--color-muted); font-size: 11px; }
.source-status-entry__filename { width: fit-content; color: var(--color-ink); font-size: 14px; font-weight: 600; text-decoration: none; }
.source-status-entry__filename:hover { color: var(--color-brand); text-decoration: underline; }
.source-status-entry__actions { display: flex; align-items: flex-end; flex-direction: column; gap: 6px; }
.source-status-entry__pagination { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 12px; color: var(--color-muted); font-size: 12px; }
.source-status-entry__pagination > div { display: flex; gap: 8px; }
.source-status-entry__pagination .button { min-height: 32px; padding: 5px 10px; font-size: 12px; }
.source-status-entry__message { padding: 24px 0 12px; color: var(--color-muted); font-size: 13px; }
.source-status-entry .button { flex-shrink: 0; }
.source-status-entry button:disabled { cursor: not-allowed; opacity: .5; }
.source-status-entry__lookup { margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--color-border); }
.source-status-entry__lookup summary { width: fit-content; color: var(--color-brand-dark); font-size: 13px; cursor: pointer; }
.source-status-entry__lookup form { margin-top: 12px; }
.source-status-entry__lookup label { display: block; margin-bottom: 6px; color: var(--color-muted); font-size: 12px; }
.source-status-entry__form-row { display: flex; gap: 8px; }
.source-status-entry__form-row input { width: 100%; min-width: 0; min-height: 40px; padding: 8px 12px; border: 1px solid var(--color-border); border-radius: var(--radius-button); color: var(--color-ink); background: var(--color-surface); font: inherit; font-size: 13px; }
.source-status-entry__form-row input:focus-visible { outline: 2px solid var(--color-brand); outline-offset: 2px; }
.source-status-entry__form-row input[aria-invalid="true"] { border-color: var(--color-danger); }
.source-status-entry__hint { margin: 10px 0 0; color: var(--color-muted); font-size: 12px; line-height: 1.6; }
.source-status-entry__error { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-top: 8px; color: var(--color-danger); font-size: 13px; }
@media (max-width: 680px) {
  .source-status-entry { padding: 16px; }
  .source-status-entry__record { grid-template-columns: 18px minmax(0, 1fr); gap: 8px; }
  .source-status-entry__record .status-pill { grid-column: 2; justify-self: start; }
  .source-status-entry__actions { grid-column: 2; flex-direction: row; flex-wrap: wrap; gap: 12px; }
  .source-status-entry__form-row { flex-direction: column; }
  .source-status-entry__form-row .button { align-self: flex-start; }
}
</style>
