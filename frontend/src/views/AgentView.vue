<template>
  <div class="agent-page">
    <div class="agent-grain" :style="{ backgroundImage: `url(${grain})` }" aria-hidden="true"></div>
    <img class="agent-corners" :src="corners" alt="" aria-hidden="true" />

    <AppNav>
      <div ref="sessionControls" class="agent-header__actions">
        <button class="agent-session-trigger" type="button" aria-haspopup="dialog" :aria-expanded="sessionPanelOpen" @click.stop="toggleSessionPanel">
          <AppIcon name="clock" :size="18" /><span>{{ currentSession?.title || '选择会话' }}</span><AppIcon class="agent-chevron" name="chevron" :size="13" />
        </button>
        <button class="agent-icon-button" type="button" aria-label="更多操作" :aria-expanded="moreOpen" @click.stop="moreOpen = !moreOpen; sessionPanelOpen = false"><AppIcon name="more" :size="20" /></button>
        <div v-if="moreOpen" class="agent-more-menu" role="menu" @click.stop>
          <button type="button" role="menuitem" :disabled="sending || loadingHistory" @click="newSession"><AppIcon name="plus" :size="17" />新建会话</button>
          <button type="button" role="menuitem" :disabled="!sessionId || sending || loadingHistory || !!savingDraftId" @click="removeSession">删除当前会话</button>
        </div>

        <section v-if="sessionPanelOpen" class="agent-session-panel" role="dialog" aria-label="选择会话" @click.stop>
          <div class="agent-session-panel__header"><div><strong>选择会话</strong><span>{{ sessionTotal }} 个会话</span></div><button class="agent-icon-button" type="button" aria-label="刷新会话列表" :disabled="sessionsLoading" @click="loadSessions"><AppIcon name="refresh" :size="18" :class="{ 'is-spinning': sessionsLoading }" /></button></div>
          <label class="agent-session-search"><AppIcon name="search" :size="17" /><input type="search" disabled placeholder="会话搜索暂未开放" aria-label="会话搜索暂未开放" /><span>暂未支持</span></label>
          <p v-if="sessionsError" class="agent-session-panel__error" role="alert">{{ sessionsError }} <button type="button" @click="loadSessions">重试</button></p>
          <div v-if="sessionsLoading" class="agent-session-panel__state" role="status">正在加载会话列表…</div>
          <div v-else-if="!sessions.length && !sessionsError" class="agent-session-panel__state">还没有已保存的会话。</div>
          <div v-else class="agent-session-list">
            <button v-for="session in sessions" :key="session.session_id" :class="['agent-session-item', { 'is-current': session.session_id === sessionId }]" type="button" @click="selectSession(session)">
              <span class="agent-session-item__icon"><AppIcon name="clock" :size="17" /></span>
              <span class="agent-session-item__body"><strong>{{ session.title || '新会话' }}</strong><span>{{ session.last_message_preview || '还没有消息，开始一次新的学习对话' }}</span></span>
              <span class="agent-session-item__meta"><time :datetime="session.updated_at">{{ formatSessionTime(session.updated_at) }}</time><AppIcon v-if="session.session_id === sessionId" name="check" :size="17" /></span>
            </button>
          </div>
          <button class="agent-session-panel__new" type="button" :disabled="sending || loadingHistory" @click="newSession"><AppIcon name="plus" :size="18" />新建会话</button>
        </section>
      </div>
    </AppNav>

    <main ref="scrollArea" class="agent-scroll" aria-label="对话内容" @scroll="updateScrollPosition">
      <div class="agent-content">
        <p v-if="deleteError" class="agent-notice agent-notice--error" role="alert">{{ deleteError }}</p>
        <div v-if="loadingOlder" class="agent-notice" role="status">正在加载更早的消息…</div>
        <div v-else-if="olderError" class="agent-notice agent-notice--error" role="alert">{{ olderError }} <button type="button" @click="loadOlder">重试</button></div>
        <div v-else-if="hasMore" class="agent-notice"><button type="button" @click="loadOlder">加载更早的消息</button></div>
        <div v-if="loadingHistory" class="agent-notice" role="status">正在加载会话历史…</div>
        <div v-else-if="historyError" class="agent-notice agent-notice--error" role="alert">
          <strong>会话历史暂时无法加载</strong><p>{{ historyError }}</p>
          <button type="button" @click="loadHistory">重试</button><button type="button" @click="newSession">新建会话</button>
        </div>
        <div v-if="!messages.length && !historyError && !loadingHistory" class="agent-welcome">
          <img :src="mascot" alt="" /><div><p class="agent-eyebrow">你好，我是你的学习助手</p><h1>今天想了解什么？</h1><p>从一个问题开始，一起整理思路、探索知识。</p></div>
        </div>
        <div v-for="(message, index) in messages" :key="message.message_id || `${message.turn_id || 'local'}-${message.role}-${index}`" :class="['agent-message', `agent-message--${message.role}`]">
          <template v-if="message.role === 'user'">
            <div class="agent-user-text">
              {{ message.content }}
              <img v-if="message.message_id && (message.uploadedImage || message.content_parts?.some((part) => part.type === 'image'))"
                class="agent-message-image" :src="agentMessageImageUrl(sessionId, message.message_id)"
                :alt="message.attachment?.filename || '消息图片'" loading="lazy" />
              <span v-else-if="message.attachment" class="agent-message-attachment">📎 {{ message.attachment.filename }}</span>
              <AgentDraftCard v-if="message.draft" :source-url="agentDraftSourceUrl(sessionId, message.draft.task_id)" v-model:markdown="message.draft.markdown" :draft="message.draft"
                :summary="!!message.summary_proposal" :saving="savingDraftId === message.draft.task_id"
                @save="saveMessageDraft(message, $event)" @confirm="confirmMessageDraft(message)" />
            </div>
            <span class="agent-user-avatar" aria-hidden="true">我</span>
          </template>
          <template v-else>
            <img class="agent-avatar" :src="mascot" alt="" />
            <div class="agent-answer">
              <div class="agent-answer__label">KnowAgent <span>学习助手</span></div>
              <div v-if="message.tools?.length" class="agent-tools" aria-label="工具执行状态">
                <div v-for="tool in message.tools" :key="tool.id" class="agent-tool"><span class="agent-tool__icon"><AppIcon name="spark" :size="18" /></span><span>{{ tool.name }}</span><span :class="['agent-tool__state', `agent-tool__state--${tool.status}`]">{{ tool.status === 'running' ? '进行中' : tool.status === 'success' ? '已完成' : '执行失败' }}</span></div>
              </div>
              <div v-if="message.content" class="agent-markdown" @click="copyCode" v-html="renderMarkdown(message.content)"></div>
              <section v-if="message.summary_proposal && !message.draft" class="message-draft-card" aria-label="生成会话知识草稿">
                <button type="button" :disabled="!!savingDraftId || message.status !== 'complete'" @click="generateMessageDraft(message)">{{ savingDraftId === message.message_id ? '正在生成…' : message.summaryError ? '重试生成知识草稿' : '生成知识草稿' }}</button>
                <p v-if="message.summaryError" role="alert">{{ message.summaryError }}</p>
              </section>
              <AgentDraftCard v-if="message.draft" :source-url="agentDraftSourceUrl(sessionId, message.draft.task_id)" v-model:markdown="message.draft.markdown" :draft="message.draft"
                :summary="!!message.summary_proposal" :saving="savingDraftId === message.draft.task_id"
                @save="saveMessageDraft(message, $event)" @confirm="confirmMessageDraft(message)" />
              <p v-if="message.status === 'running' && !message.content" class="agent-thinking" role="status">正在思考…</p>
              <div v-if="message.status === 'failed'" class="agent-answer__error" role="alert">
                {{ message.error || '回答未完成，请稍后重试。' }}
                <span>{{ message.resumeRun ? '可重新连接并查看本轮执行结果。' : canRetryTurn(message) ? '可以使用原轮次重试。' : '重新填写并发送会作为新一轮处理。' }}</span>
                <button v-if="canRetryTurn(message)" type="button" :disabled="sending" @click="retryTurn(index)">{{ message.resumeRun ? '重新连接' : '重试本轮' }}</button>
                <button type="button" :disabled="sending" @click="restoreDraft(index)">重新填写</button>
              </div>
            </div>
          </template>
        </div>
      </div>
    </main>

    <div class="agent-composer-wrap">
      <form class="agent-composer" @submit.prevent="send">
        <textarea v-model="draft" aria-label="输入消息" placeholder="向你的学习助手提问..." rows="2" maxlength="8000" :disabled="loadingHistory || !!historyError" @keydown="onKeydown"></textarea>
        <div v-if="selectedFile">附件：{{ selectedFile.name }} <button type="button" @click="selectedFile = null">移除</button></div>
        <p v-if="attachmentError" role="alert">{{ attachmentError }}</p>
        <p v-if="compactionError" role="alert">{{ compactionError }}</p>
        <p v-else-if="compactionStatus" role="status">{{ compactionStatus }}</p>
        <p v-if="selectedFile && /\.(pdf|png|jpe?g)$/i.test(selectedFile.name)">解析时可能将此文件发送给第三方服务，请勿上传敏感文档。</p>
        <div class="agent-composer__footer"><label class="agent-attachment-picker" :class="{ 'is-disabled': sending || loadingHistory }" title="选择 Markdown、PDF 或图片"><AppIcon name="paperclip" :size="21" /><input type="file" accept=".md,.markdown,.pdf,.png,.jpg,.jpeg" aria-label="选择 Markdown、PDF 或图片" :disabled="sending || loadingHistory" @change="selectAttachment" /></label><span>{{ draft.length }}/8000</span><button type="submit" :disabled="(!draft.trim() && !selectedFile) || sending || loadingHistory || !!historyError" aria-label="发送消息">↑</button></div>
      </form>
      <p>AI 生成的内容可能存在错误，请核实重要信息。</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { auth } from '../features/auth/session'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import AgentDraftCard from '../components/agent/AgentDraftCard.vue'
import AppIcon from '../components/common/AppIcon.vue'
import AppNav from '../components/navigation/AppNav.vue'
import { AgentApiError, agentDraftSourceUrl, agentMessageImageUrl, createAgentSession, deleteAgentSession, getAgentHistory, getAgentSessions, getAgentMessage, getAgentDraft, getLatestAgentRun, submitAgentChat, subscribeAgentRun, updateAgentDraft, confirmAgentDraft, generateSummaryDraft } from '../api/agent'
import { applyAgentEvent } from '../features/agent/events'
import { renderMarkdown } from '../features/agent/markdown'
import type { ImportItemEdit, AgentRun, AgentSessionListItem, ChatMessage } from '../features/agent/types'
import mascot from '../assets/agent/assistant-mascot.png'
import grain from '../assets/agent/paper-grain.svg'
import corners from '../assets/agent/chat-paper-corners.svg'

const storageKey = `knowagent.agent.current-session.${auth.user?.id ?? 'anonymous'}`
const sessionId = ref('')
const sessions = ref<AgentSessionListItem[]>([])
const sessionsTotal = ref(0)
const messages = ref<ChatMessage[]>([])
const draft = ref('')
const selectedFile = ref<File | null>(null)
const attachmentError = ref('')
const compactionStatus = ref('')
const compactionError = ref('')
function selectAttachment(event: Event) {
  const input = event.target as HTMLInputElement; const file = input.files?.[0]; input.value = ''
  attachmentError.value = ''
  if (!file) return
  if (!/\.(md|markdown|pdf|png|jpe?g)$/i.test(file.name) || !file.size) { attachmentError.value = '请选择非空的 Markdown、PDF、PNG 或 JPEG 附件。'; return }
  selectedFile.value = file
}
const sending = ref(false)
const savingDraftId = ref<string | null>(null)
const loadingHistory = ref(false)
const historyError = ref('')
const deleteError = ref('')
const olderError = ref('')
const loadingOlder = ref(false)
const hasMore = ref(false)
const nextCursor = ref<string | null>(null)
const sessionsLoading = ref(false)
const sessionsError = ref('')
const sessionPanelOpen = ref(false)
const moreOpen = ref(false)
const scrollArea = ref<HTMLElement | null>(null)
const sessionControls = ref<HTMLElement | null>(null)
const sessionTotal = computed(() => sessionsTotal.value || sessions.value.length)
const currentSession = computed(() => sessions.value.find((session) => session.session_id === sessionId.value))
let historyController: AbortController | undefined
let olderController: AbortController | undefined
let sessionsController: AbortController | undefined
let chatController: AbortController | undefined
let followBottom = true
let disposed = false

function saveSession(id: string) { try { localStorage.setItem(storageKey, id) } catch { /* The active session remains usable in this tab. */ } }
function formatSessionTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const now = new Date()
  if (date.toDateString() === now.toDateString()) return new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit' }).format(date)
  return new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit' }).format(date).replace('/', '-')
}
async function loadSessions() {
  sessionsController?.abort()
  const current = new AbortController(); sessionsController = current
  sessionsLoading.value = true; sessionsError.value = ''
  try {
    const result = await getAgentSessions(1, 20, current.signal)
    if (disposed || current.signal.aborted) return
    sessions.value = result.items; sessionsTotal.value = result.total
  } catch (error) {
    if (!disposed && !current.signal.aborted) sessionsError.value = error instanceof Error ? error.message : '会话列表暂时无法加载。'
  } finally { if (sessionsController === current) { sessionsController = undefined; sessionsLoading.value = false } }
}
async function toggleSessionPanel() {
  moreOpen.value = false
  sessionPanelOpen.value = !sessionPanelOpen.value
  if (sessionPanelOpen.value) await loadSessions()
}
async function newSession() {
  if (sending.value || loadingHistory.value) return
  moreOpen.value = false; sessionPanelOpen.value = false
  historyController?.abort(); olderController?.abort()
  const current = new AbortController(); historyController = current
  loadingHistory.value = true; historyError.value = ''
  try {
    const session = await createAgentSession(undefined, current.signal)
    if (disposed || current.signal.aborted) return
    compactionStatus.value = ''; compactionError.value = ''
    sessionId.value = session.session_id; selectedFile.value = null; saveSession(sessionId.value); messages.value = []; draft.value = ''; followBottom = true; hasMore.value = false; nextCursor.value = null; olderError.value = ''
    sessions.value = [{ ...session, last_message_preview: null, last_message_at: null }, ...sessions.value.filter((item) => item.session_id !== session.session_id)]
    sessionsTotal.value = Math.max(sessionsTotal.value, sessions.value.length)
    void loadSessions()
  } catch (error) {
    if (!disposed && !current.signal.aborted) historyError.value = error instanceof Error ? error.message : '新建会话失败，请稍后重试。'
  } finally { if (historyController === current) { historyController = undefined; loadingHistory.value = false } }
}
async function removeSession() {
  if (!sessionId.value || sending.value || loadingHistory.value || savingDraftId.value) return
  if (!window.confirm('删除此会话及其所有聊天附件？已入库的知识会保留。')) return
  const id = sessionId.value
  const current = new AbortController()
  moreOpen.value = false
  historyController?.abort()
  olderController?.abort()
  historyController = current
  loadingHistory.value = true
  deleteError.value = ''
  try {
    await deleteAgentSession(id, current.signal)
    if (disposed || current.signal.aborted) return
    sessions.value = sessions.value.filter((session) => session.session_id !== id)
    sessionsTotal.value = Math.max(0, sessionsTotal.value - 1)
    sessionId.value = ''
    saveSession('')
    messages.value = []
    loadingHistory.value = false
    await newSession()
  } catch (error) {
    if (!disposed && !current.signal.aborted) deleteError.value = error instanceof Error ? error.message : '删除会话失败，请稍后重试。'
  } finally {
    if (historyController === current) {
      historyController = undefined
      loadingHistory.value = false
    }
  }
}
async function selectSession(session: AgentSessionListItem) {
  if (loadingHistory.value || session.session_id === sessionId.value) { sessionPanelOpen.value = false; return }
  chatController?.abort(); chatController = undefined; sending.value = false
  sessionPanelOpen.value = false; moreOpen.value = false; sessionId.value = session.session_id; saveSession(session.session_id); messages.value = []; await loadHistory()
}
async function loadHistory() {
  historyController?.abort(); olderController?.abort()
  compactionStatus.value = ''; compactionError.value = ''
  hasMore.value = false; nextCursor.value = null; olderError.value = ''; loadingOlder.value = false
  const current = new AbortController(); historyController = current
  selectedFile.value = null
  loadingHistory.value = true; historyError.value = ''
  try {
    const id = sessionId.value
    const run = await getLatestAgentRun(id, current.signal)
    const result = await getAgentHistory(id, current.signal)
    if (disposed || current.signal.aborted) return
    messages.value = result.messages.map((message) => ({ ...message, status: message.role === 'assistant' ? 'complete' : undefined }))
    hasMore.value = result.has_more; nextCursor.value = result.next_cursor
    if (run && !messages.value.some((message) => message.role === 'assistant' && message.turn_id === run.turn_id)) {
      if (run.is_compaction) void watchCompaction(run)
      else {
        const userIndex = messages.value.findIndex((message) => message.message_id === run.message_id)
        if (userIndex >= 0) {
          const answer: ChatMessage = { role: 'assistant', content: '', turn_id: run.turn_id, status: 'running', tools: [], canRetryPdf: /\.pdf$/i.test(messages.value[userIndex]?.attachment?.filename ?? '') }
          messages.value.splice(userIndex + 1, 0, answer)
          void watchTurn(messages.value[userIndex + 1]!, run)
        }
      }
    }
    followBottom = true; await nextTick(); scrollToBottom()
  } catch (error) {
    if (!disposed && !current.signal.aborted) historyError.value = error instanceof Error ? error.message : '请稍后重试。'
  } finally { if (historyController === current) { historyController = undefined; loadingHistory.value = false } }
}
async function loadOlder() {
  if (loadingOlder.value || loadingHistory.value || !hasMore.value || !nextCursor.value) return
  const activeSession = sessionId.value
  const cursor = nextCursor.value
  const current = new AbortController(); olderController = current
  loadingOlder.value = true; olderError.value = ''
  try {
    const result = await getAgentHistory(activeSession, current.signal, cursor)
    if (disposed || current.signal.aborted || activeSession !== sessionId.value) return
    const el = scrollArea.value
    const oldHeight = el?.scrollHeight ?? 0
    const oldTop = el?.scrollTop ?? 0
    const existing = new Set(messages.value.map((message) => message.message_id).filter(Boolean))
    const older = result.messages.filter((message) => !existing.has(message.message_id)).map((message) => ({ ...message, status: message.role === 'assistant' ? 'complete' as const : undefined }))
    messages.value = [...older, ...messages.value]
    hasMore.value = result.has_more; nextCursor.value = result.next_cursor
    loadingOlder.value = false
    await nextTick()
    if (el && !current.signal.aborted && activeSession === sessionId.value) el.scrollTop = oldTop + el.scrollHeight - oldHeight
  } catch (error) {
    if (!disposed && !current.signal.aborted) olderError.value = error instanceof Error ? error.message : '历史消息加载失败，请重试。'
  } finally { if (olderController === current) { olderController = undefined; loadingOlder.value = false } }
}
function updateScrollPosition() {
  const el = scrollArea.value
  if (!el) return
  followBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 100
  if (el.scrollTop < 200 && !olderError.value && !followBottom) void loadOlder()
}
function scrollToBottom() { if (followBottom) void nextTick(() => { const el = scrollArea.value; if (el && followBottom) el.scrollTop = el.scrollHeight }) }
function onKeydown(event: KeyboardEvent) { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); void send() } }
async function send() {
  const text = draft.value
  const file = selectedFile.value ?? undefined
  if ((!text.trim() && !file) || text.length > 8000 || sending.value || loadingHistory.value || historyError.value) return
  const prompt = text.trim()
  attachmentError.value = ''
  selectedFile.value = null
  const turnId = crypto.randomUUID(); draft.value = ''; followBottom = true
  compactionStatus.value = ''; compactionError.value = ''
  if (prompt === '/compact' && !file) {
    await runCompaction(turnId)
    return
  }
  messages.value.push({ role: 'user', content: prompt, turn_id: turnId, attachment: file ? { filename: file.name, size: file.size } : null }); messages.value.push({ role: 'assistant', content: '', turn_id: turnId, status: 'running', tools: [] })
  const answer = messages.value[messages.value.length - 1]!
  if (file && /\.pdf$/i.test(file.name)) { answer.retryPdf = file; answer.canRetryPdf = true }
  await runTurn(answer, prompt, turnId, file)
}
async function watchCompaction(run: AgentRun) {
  const current = new AbortController()
  chatController = current
  sending.value = true
  compactionStatus.value = '正在压缩上下文…'
  try {
    await subscribeAgentRun(run.run_id, (event) => {
      if (event.type === 'agent_completed') compactionStatus.value = event.data.final_response ?? '上下文已压缩。'
      if (event.type === 'agent_error') { compactionStatus.value = ''; compactionError.value = event.data.message }
    }, current.signal)
  } catch (error) {
    if (!disposed && !current.signal.aborted) {
      compactionStatus.value = ''
      compactionError.value = error instanceof Error ? error.message : '上下文压缩失败，请稍后重试。'
    }
  } finally { if (chatController === current) { chatController = undefined; sending.value = false } }
}
async function runCompaction(turnId: string) {
  const current = new AbortController()
  chatController = current
  sending.value = true
  try {
    const run = await submitAgentChat(sessionId.value, turnId, '/compact', undefined, current.signal)
    if (!disposed && !current.signal.aborted) await watchCompaction(run)
  } catch (error) {
    if (!disposed && !current.signal.aborted) compactionError.value = error instanceof Error ? error.message : '上下文压缩失败，请稍后重试。'
  } finally { if (chatController === current) { chatController = undefined; sending.value = false } }
}
async function watchTurn(answer: ChatMessage, run: AgentRun, current = new AbortController()) {
  const id = sessionId.value
  chatController = current
  sending.value = true
  answer.runId = run.run_id; answer.resumeRun = run
  answer.content = ''; answer.status = 'running'; answer.error = undefined; answer.tools = []
  let completedId: string | undefined
  let recoveredDraftId: string | undefined
  try {
    await subscribeAgentRun(run.run_id, (event) => {
      if (disposed || current.signal.aborted) return
      if (event.type === 'agent_completed') completedId = event.data.message_id
      else {
        applyAgentEvent(answer, event)
        if (event.type === 'agent_error') recoveredDraftId = event.data.draft_task_id
      }
      scrollToBottom()
    }, current.signal)
    if (completedId) {
      const saved = await getAgentMessage(id, completedId, current.signal)
      if (!disposed && !current.signal.aborted) {
        const user = messages.value.find((message) => message.message_id === run.message_id)
        if (user?.draft && user.draft.task_id === saved.draft?.task_id) user.draft = null
        Object.assign(answer, saved, { status: 'complete', retryPdf: undefined })
      }
    }
    if (recoveredDraftId) {
      const user = messages.value.find((message) => message.message_id === run.message_id)
      if (user && user.draft?.task_id !== recoveredDraftId) {
        const draft = await getAgentDraft(id, recoveredDraftId, current.signal)
        if (!disposed && !current.signal.aborted) user.draft = draft
      }
    }
    if (!disposed && !current.signal.aborted) answer.resumeRun = undefined
  } catch (error) {
    if (!disposed && !current.signal.aborted) {
      answer.status = 'failed'
      answer.error = error instanceof Error ? error.message : '连接已断开，请重新连接。'
    }
  } finally { if (chatController === current) { chatController = undefined; sending.value = false }; scrollToBottom() }
}
async function runTurn(answer: ChatMessage, text: string, turnId: string, file?: File) {
  if (sending.value) return
  answer.status = 'running'; answer.error = undefined; answer.errorCode = undefined; sending.value = true
  const current = new AbortController(); chatController = current
  scrollToBottom()
  try {
    const run = await submitAgentChat(sessionId.value, turnId, text, file, current.signal, answer.canRetryPdf ? answer.runId : undefined)
    if (disposed || current.signal.aborted) return
    const user = messages.value.find((message) => message.role === 'user' && message.turn_id === turnId)
    if (user && run.message_id) {
      user.message_id = run.message_id
      if (file && /\.(png|jpe?g)$/i.test(file.name)) user.uploadedImage = true
    }
    await watchTurn(answer, run, current)
  } catch (error) {
    if (!disposed && !current.signal.aborted) {
      if (error instanceof AgentApiError && (error.status === 400 || error.status === 409) && !answer.runId) {
        messages.value = messages.value.filter((message) => message.turn_id !== turnId)
        draft.value = text
        selectedFile.value = file ?? null
        attachmentError.value = error.message
        return
      }
      answer.status = 'failed'
      answer.error = error instanceof Error ? error.message : '请求失败，请稍后重试。'
      answer.errorCode = error instanceof AgentApiError ? error.code : undefined
    }
  } finally { if (chatController === current) { chatController = undefined; sending.value = false }; scrollToBottom() }
}
function canRetryTurn(answer: ChatMessage) {
  if (answer.resumeRun) return true
  return answer.errorCode !== 'AGENT_TURN_CONFLICT' && (answer.canRetryPdf || !!answer.retryPdf)
}
async function retryTurn(index: number) {
  const answer = messages.value[index]
  const user = messages.value[index - 1]
  if (!answer || answer.role !== 'assistant' || !answer.turn_id || !user || user.role !== 'user') return
  if (answer.resumeRun) await watchTurn(answer, answer.resumeRun)
  else await runTurn(answer, user.content, answer.turn_id, answer.retryPdf)
}
async function generateMessageDraft(message: ChatMessage) {
  if (!message.message_id || !message.summary_proposal || savingDraftId.value || message.draft) return
  const activeSession = sessionId.value
  savingDraftId.value = message.message_id
  message.summaryError = undefined
  try {
    const result = await generateSummaryDraft(activeSession, message.summary_proposal.proposal_id)
    if (!disposed && activeSession === sessionId.value) message.draft = result
  } catch (error) {
    if (!disposed && activeSession === sessionId.value) message.summaryError = error instanceof Error ? error.message : '会话草稿生成失败，请重试。'
  } finally { savingDraftId.value = null }
}
async function confirmMessageDraft(message: ChatMessage) {
  if (!message.draft || savingDraftId.value) return
  savingDraftId.value = message.draft.task_id
  try {
    const saved = await confirmAgentDraft(sessionId.value, message.draft.task_id, message.draft.revision)
    message.draft.markdown = saved.markdown
    message.draft.revision = saved.revision
    message.draft.status = saved.status as NonNullable<ChatMessage['draft']>['status']
    message.draft.confirmed_revision = saved.confirmed_revision
    message.draft.error = saved.error
  } catch (error) {
    message.draft.error = error instanceof Error ? error.message : '草稿入库失败，请稍后重试。'
  } finally { savingDraftId.value = null }
}

async function saveMessageDraft(message: ChatMessage, items?: ImportItemEdit[]) {
  if (!message.draft || savingDraftId.value) return
  savingDraftId.value = message.draft.task_id
  try {
    const saved = await updateAgentDraft(sessionId.value, message.draft.task_id, items ?? message.draft.markdown, message.draft.revision)
    message.draft = saved
  } catch (error) {
    message.draft.error = error instanceof Error ? error.message : '草稿保存失败，请稍后重试。'
  } finally { savingDraftId.value = null }
}
function restoreDraft(index: number) { const previous = messages.value[index - 1]; if (previous?.role === 'user') draft.value = previous.content }
async function copyCode(event: MouseEvent) { const button = (event.target as HTMLElement).closest<HTMLButtonElement>('.agent-code-copy'); const code = button?.parentElement?.nextElementSibling?.querySelector('code'); if (!button || !code) return; try { await navigator.clipboard.writeText(code.textContent || ''); button.textContent = '已复制'; window.setTimeout(() => { button.textContent = '复制' }, 2000) } catch { button.textContent = '复制失败' } }
function handleDocumentClick(event: MouseEvent) { if (sessionControls.value && !sessionControls.value.contains(event.target as Node)) { sessionPanelOpen.value = false; moreOpen.value = false } }
function handleDocumentKeydown(event: KeyboardEvent) { if (event.key === 'Escape') { sessionPanelOpen.value = false; moreOpen.value = false } }
onMounted(() => {
  document.addEventListener('click', handleDocumentClick); document.addEventListener('keydown', handleDocumentKeydown)
  let existing: string | null = null
  try { existing = localStorage.getItem(storageKey) } catch { /* Storage may be unavailable. */ }
  if (existing && existing.trim()) { sessionId.value = existing; void loadHistory() } else void newSession()
})
onBeforeUnmount(() => { disposed = true; historyController?.abort(); olderController?.abort(); sessionsController?.abort(); chatController?.abort(); document.removeEventListener('click', handleDocumentClick); document.removeEventListener('keydown', handleDocumentKeydown) })
</script>

<style scoped>
.agent-page { position:relative; height:100dvh; min-height:400px; display:flex; flex-direction:column; overflow:hidden; isolation:isolate; color:var(--ka-text); background:radial-gradient(circle at 95% 0%,#fff1da,transparent 35%),var(--ka-page); }
.agent-grain { position:absolute; inset:0; z-index:-1; opacity:.04; pointer-events:none; }.agent-corners { position:absolute; z-index:-1; right:0; bottom:0; width:min(600px,60vw); opacity:.6; pointer-events:none; }
.agent-header { position:relative; z-index:5; flex:none; height:72px; display:flex; align-items:center; gap:24px; padding:0 clamp(20px,4vw,48px); border-bottom:1px solid var(--ka-border); background:rgba(255,252,246,.76); }.agent-brand { display:flex; align-items:center; gap:9px; font-size:22px; letter-spacing:-.03em; }.agent-brand svg { color:var(--ka-primary); }.agent-divider { height:26px; width:1px; background:var(--ka-border); }.agent-header__title { font-weight:700; font-size:17px; }.agent-header__actions { position:relative; display:flex; align-items:center; gap:8px; margin-left:auto; }.agent-session-trigger,.agent-icon-button { display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--ka-border); color:var(--ka-text); background:var(--ka-surface); }.agent-session-trigger { max-width:220px; gap:8px; padding:9px 12px; border-radius:999px; font-size:13px; }.agent-session-trigger span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }.agent-session-trigger svg:first-child { color:var(--ka-primary); }.agent-chevron { transform:rotate(90deg); color:var(--ka-text-muted); }.agent-icon-button { width:40px; height:40px; border-radius:50%; }.agent-icon-button:hover,.agent-session-trigger:hover { border-color:rgba(243,154,40,.42); background:var(--ka-primary-soft); }.agent-more-menu { position:absolute; z-index:8; top:48px; right:0; width:170px; padding:7px; border:1px solid rgba(190,145,93,.18); border-radius:14px; background:var(--ka-surface-solid); box-shadow:0 12px 36px rgba(115,75,35,.1); }.agent-more-menu button { display:flex; width:100%; align-items:center; gap:8px; padding:10px; border:0; border-radius:9px; color:var(--ka-text); background:transparent; text-align:left; }.agent-more-menu button:hover { background:var(--ka-primary-soft); }.agent-more-menu button:disabled { opacity:.55; cursor:not-allowed; }
.agent-session-panel { position:absolute; z-index:7; top:52px; right:48px; display:flex; width:min(456px,calc(100vw - 32px)); max-height:590px; flex-direction:column; gap:12px; padding:15px; overflow:hidden; border:1px solid rgba(190,145,93,.18); border-radius:20px; background:var(--ka-surface-solid); box-shadow:0 12px 36px rgba(115,75,35,.1); }.agent-session-panel__header { display:flex; align-items:center; justify-content:space-between; }.agent-session-panel__header strong,.agent-session-panel__header span { display:block; }.agent-session-panel__header strong { font-size:17px; }.agent-session-panel__header span { margin-top:3px; color:var(--ka-text-muted); font-size:12px; }.agent-session-search { display:flex; height:44px; align-items:center; gap:9px; padding:0 12px; border:1px solid var(--ka-border); border-radius:12px; color:var(--ka-text-muted); background:var(--ka-surface-muted); }.agent-session-search input { width:100%; min-width:0; border:0; outline:0; background:transparent; color:var(--ka-text-muted); }.agent-session-search span { flex:none; color:var(--ka-text-muted); font-size:11px; white-space:nowrap; }.agent-session-panel__error { margin:0; color:#a34f40; font-size:12px; }.agent-session-panel__error button { padding:0; border:0; color:var(--ka-primary-hover); background:transparent; text-decoration:underline; }.agent-session-panel__state { padding:24px 12px; color:var(--ka-text-secondary); font-size:13px; text-align:center; }.agent-session-list { display:grid; gap:6px; overflow:auto; }.agent-session-item { display:flex; min-height:74px; align-items:center; gap:10px; padding:10px; border:1px solid transparent; border-radius:13px; color:var(--ka-text); background:transparent; text-align:left; }.agent-session-item:hover { background:var(--ka-page-highlight); }.agent-session-item.is-current { border-color:rgba(243,154,40,.22); background:var(--ka-primary-soft); }.agent-session-item__icon { display:grid; width:34px; height:34px; flex:none; place-items:center; border-radius:10px; color:var(--ka-primary); background:rgba(255,255,255,.58); }.agent-session-item__body { min-width:0; flex:1; }.agent-session-item__body strong,.agent-session-item__body span { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }.agent-session-item__body strong { font-size:14px; }.agent-session-item__body span { margin-top:5px; color:var(--ka-text-secondary); font-size:12px; }.agent-session-item__meta { display:flex; flex:none; align-items:center; gap:6px; color:var(--ka-text-muted); font-size:11px; }.agent-session-item__meta svg { color:var(--ka-primary-hover); }.agent-session-panel__new { display:flex; height:42px; align-items:center; justify-content:center; gap:7px; border:1px dashed rgba(243,154,40,.42); border-radius:12px; color:var(--ka-primary-hover); background:transparent; font-weight:700; }.agent-session-panel__new:hover { background:var(--ka-primary-soft); }
.agent-scroll { overflow-anchor:none; min-height:0; flex:1; overflow-y:auto; overscroll-behavior:contain; }.agent-content { width:min(100% - 48px,1120px); margin:auto; padding:42px 0 28px; }.agent-welcome { display:flex; align-items:center; justify-content:center; gap:24px; min-height:42vh; }.agent-welcome img { width:140px; }.agent-welcome h1 { margin:0 0 12px; font-size:32px; }.agent-welcome p { color:var(--ka-text-secondary); }.agent-eyebrow { color:var(--ka-primary-hover)!important; font-weight:700; }.agent-message { margin-bottom:36px; }.agent-message--user { display:flex; justify-content:flex-end; align-items:flex-start; gap:12px; }.agent-user-text { max-width:70%; padding:14px 22px; border-radius:24px; background:#fce4c4; line-height:1.6; white-space:pre-wrap; overflow-wrap:anywhere; }.agent-user-avatar { display:grid; width:38px; height:38px; flex:none; place-items:center; border-radius:50%; color:#a46d37; background:#f5dfc3; font-size:13px; font-weight:700; }.agent-message--assistant { display:flex; gap:24px; align-items:flex-start; }.agent-avatar { width:76px; height:76px; flex:none; object-fit:contain; border-radius: 100%;}.agent-answer { min-width:0; flex:1; max-width:960px; padding-top:10px; }.agent-answer__label { font-weight:700; margin-bottom:16px; }.agent-answer__label span { margin-left:6px; color:var(--ka-text-muted); font-size:12px; font-weight:400; }.agent-thinking { color:var(--ka-text-secondary); }.agent-tools { margin-bottom:18px; padding:4px 18px; border:1px solid var(--ka-border); border-left:3px solid var(--ka-primary); border-radius:16px; background:rgba(255,252,246,.72); }.agent-tool { display:flex; align-items:center; gap:12px; padding:12px 0; }.agent-tool + .agent-tool { border-top:1px solid var(--ka-border); }.agent-tool__icon { color:var(--ka-primary); }.agent-tool__state { margin-left:auto; font-size:12px; color:#a56a2c; }.agent-tool__state--success { color:#548460; }.agent-tool__state--failed { color:#b35245; }.agent-notice { padding:18px; border-radius:16px; background:var(--ka-surface); color:var(--ka-text-secondary); }.agent-notice--error { color:#a34f40; }.agent-notice p { margin:8px 0; }.agent-notice button,.agent-answer__error button { margin-right:14px; padding:0; border:0; color:var(--ka-primary-hover); background:none; text-decoration:underline; }.agent-answer__error { margin-top:15px; color:#a34f40; font-size:13px; }.agent-answer__error span { display:block; margin:6px 0; color:var(--ka-text-secondary); }.agent-composer-wrap { flex:none; width:min(100% - 48px,1120px); margin:0 auto; padding:12px 0 14px; }.agent-composer { padding:15px 18px 10px; border:1px solid var(--ka-border); border-radius:24px; background:rgba(255,252,246,.96); box-shadow:0 10px 35px var(--ka-shadow); }.agent-composer:focus-within { border-color:var(--ka-primary); }.agent-composer textarea { display:block; width:100%; max-height:160px; min-height:46px; resize:vertical; border:0; outline:0; color:var(--ka-text); background:transparent; line-height:1.6; }.agent-composer textarea::placeholder { color:var(--ka-text-muted); }.agent-composer__footer { display:flex; justify-content:space-between; align-items:center; color:var(--ka-text-muted); font-size:12px; }.agent-composer__footer button { width:40px; height:40px; border:0; border-radius:50%; color:white; background:var(--ka-primary); font-size:25px; }.agent-composer__footer button:disabled { opacity:.45; cursor:not-allowed; }.agent-composer-wrap > p { margin:8px 0 0; text-align:center; color:var(--ka-text-muted); font-size:11px; }.agent-markdown { color:var(--ka-text); line-height:1.8; overflow-wrap:anywhere; }.agent-markdown :deep(h1),.agent-markdown :deep(h2),.agent-markdown :deep(h3) { line-height:1.4; margin:22px 0 12px; }.agent-markdown :deep(h1) { font-size:24px; }.agent-markdown :deep(h2) { font-size:20px; }.agent-markdown :deep(h3) { font-size:18px; }.agent-markdown :deep(a) { color:var(--ka-primary-hover); text-decoration:underline; }.agent-markdown :deep(pre) { margin:0; padding:16px; overflow-x:auto; background:#f7ebdd; border-radius:0 0 14px 14px; line-height:1.7; }.agent-markdown :deep(code) { font-family:Consolas,monospace; }.agent-markdown :deep(.agent-code-head) { display:flex; justify-content:space-between; align-items:center; margin-top:16px; padding:8px 14px; border-radius:14px 14px 0 0; background:#f2dfc9; color:var(--ka-text-secondary); font-size:12px; }.agent-markdown :deep(.agent-code-copy) { border:0; color:var(--ka-primary-hover); background:transparent; }.agent-markdown :deep(.hljs-keyword),.agent-markdown :deep(.hljs-selector-tag) { color:#a45836; }.agent-markdown :deep(.hljs-string) { color:#64805a; }.agent-markdown :deep(.hljs-number),.agent-markdown :deep(.hljs-literal) { color:#ad7838; }.agent-markdown :deep(.hljs-comment) { color:#9a8b78; }
@media (max-width:767px) { .agent-header { height:64px; gap:12px; padding:0 16px; }.agent-brand { font-size:18px; }.agent-header__title { font-size:14px; }.agent-header__actions { min-width:0; }.agent-session-trigger { min-width:0; max-width:150px; padding:7px 9px; font-size:12px; }.agent-session-trigger svg:first-child { display:none; }.agent-icon-button { width:36px; height:36px; }.agent-content { width:calc(100% - 32px); padding-top:24px; }.agent-message--assistant { gap:12px; }.agent-avatar { width:48px; height:48px; }.agent-user-text { max-width:85%; }.agent-welcome { flex-direction:column; text-align:center; gap:4px; }.agent-welcome img { width:110px; }.agent-welcome h1 { font-size:26px; }.agent-composer-wrap { width:calc(100% - 24px); padding-bottom:8px; }.agent-composer { border-radius:20px; }.agent-tool { font-size:14px; }.agent-session-panel { position:fixed; top:68px; right:12px; left:12px; width:auto; max-height:min(590px,calc(100dvh - 86px)); }.agent-session-panel__new { margin-top:auto; } }
@media (max-width:390px) { .agent-divider,.agent-header__title { display:none; } }
.agent-message-image { display:block; max-width:min(100%, 420px); max-height:360px; margin:6px 0; border-radius:10px; object-fit:contain; }
.agent-message-attachment { display:block; margin-bottom:8px; padding:7px 10px; border-radius:9px; background:rgba(255,255,255,.6); font-size:12px; }
.message-draft-card { display:grid; gap:10px; margin-top:16px; padding:14px; border:1px solid var(--ka-border); border-radius:14px; background:var(--ka-surface); }
.message-draft-card button { justify-self:end; padding:8px 14px; border:0; border-radius:10px; color:white; background:var(--ka-primary); }
.message-draft-card button:disabled { opacity:.5; cursor:not-allowed; }
.agent-attachment-picker { position:relative; display:inline-flex; width:40px; height:40px; align-items:center; justify-content:center; border-radius:50%; color:var(--ka-text-secondary); cursor:pointer; }.agent-attachment-picker:hover,.agent-attachment-picker:focus-within { color:var(--ka-primary-hover); background:var(--ka-primary-soft); }.agent-attachment-picker:focus-within { outline:2px solid var(--ka-primary); outline-offset:2px; }.agent-attachment-picker.is-disabled { opacity:.5; cursor:not-allowed; }.agent-attachment-picker input { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
</style>
