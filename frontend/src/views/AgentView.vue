<template>
  <div class="agent-page">
    <div class="agent-grain" :style="{ backgroundImage: `url(${grain})` }" aria-hidden="true"></div>
    <img class="agent-corners" :src="corners" alt="" />
    <header class="agent-header">
      <RouterLink class="agent-brand" to="/" aria-label="返回首页"><AppIcon name="book" :size="29" /><strong>KnowAgent</strong></RouterLink>
      <span class="agent-divider"></span><span class="agent-header__title">AI 助手</span>
      <button class="agent-new" type="button" :disabled="sending || loadingHistory" @click="newSession"><span aria-hidden="true">＋</span> 新建对话</button>
    </header>
    <main ref="scrollArea" class="agent-scroll" aria-label="对话内容" @scroll="updateScrollPosition">
      <div class="agent-content">
        <div v-if="loadingHistory" class="agent-notice" role="status">正在加载会话历史…</div>
        <div v-else-if="historyError" class="agent-notice agent-notice--error" role="alert">
          <strong>会话历史暂时无法加载</strong><p>{{ historyError }}</p>
          <button type="button" @click="loadHistory">重试</button><button type="button" @click="newSession">新建对话</button>
        </div>
        <div v-if="!messages.length && !historyError && !loadingHistory" class="agent-welcome">
          <img :src="mascot" alt="" /><div><p class="agent-eyebrow">你好，我是你的学习助手</p><h1>今天想了解什么？</h1><p>从一个问题开始，一起整理思路、探索知识。</p></div>
        </div>
        <div v-for="(message, index) in messages" :key="message.message_id || `${message.turn_id || 'local'}-${message.role}-${index}`" :class="['agent-message', `agent-message--${message.role}`]">
          <template v-if="message.role === 'user'"><div class="agent-user-text">{{ message.content }}</div><span class="agent-user-avatar" aria-hidden="true">我</span></template>
          <template v-else>
            <img class="agent-avatar" :src="mascot" alt="" />
            <div class="agent-answer">
              <div class="agent-answer__label">KnowAgent <span>学习助手</span></div>
              <div v-if="message.tools?.length" class="agent-tools" aria-label="工具执行状态">
                <div v-for="tool in message.tools" :key="tool.id" class="agent-tool"><span class="agent-tool__icon"><AppIcon name="spark" :size="18" /></span><span>{{ tool.name }}</span><span :class="['agent-tool__state', `agent-tool__state--${tool.status}`]">{{ tool.status === 'running' ? '进行中' : tool.status === 'success' ? '已完成' : '执行失败' }}</span></div>
              </div>
              <div v-if="message.content" class="agent-markdown" @click="copyCode" v-html="renderMarkdown(message.content)"></div>
              <p v-if="message.status === 'running' && !message.content" class="agent-thinking" role="status">正在思考…</p>
              <div v-if="message.status === 'failed'" class="agent-answer__error" role="alert">
                {{ message.error || '回答未完成，请稍后重试。' }}
                <span>{{ ['AGENT_ERROR', 'MESSAGE_PERSISTENCE_ERROR', 'AGENT_TURN_CONFLICT'].includes(message.errorCode || '') ? '本轮用户消息已记录；重新填写并发送会作为新一轮处理。' : '网络中断后可使用原轮次重试，避免重复执行。' }}</span>
                <button v-if="!['AGENT_ERROR', 'MESSAGE_PERSISTENCE_ERROR', 'AGENT_TURN_CONFLICT'].includes(message.errorCode || '')" type="button" :disabled="sending" @click="retryTurn(index)">重试本轮</button>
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
        <div class="agent-composer__footer"><span>{{ draft.length }}/8000</span><button type="submit" :disabled="!draft.trim() || sending || loadingHistory || !!historyError" aria-label="发送消息">↑</button></div>
      </form>
      <p>AI 生成的内容可能存在错误，请核实重要信息。</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/common/AppIcon.vue'
import { AgentApiError, createAgentSession, getAgentHistory, streamAgentChat } from '../api/agent'
import { applyAgentEvent } from '../features/agent/events'
import { renderMarkdown } from '../features/agent/markdown'
import type { ChatMessage } from '../features/agent/types'
import mascot from '../../KnowAgent_UI_Style_Baseline/02_agent/assets/assistant-mascot.png'
import grain from '../../KnowAgent_UI_Style_Baseline/02_agent/assets/paper-grain.svg'
import corners from '../../KnowAgent_UI_Style_Baseline/02_agent/assets/chat-paper-corners.svg'

const storageKey = 'knowagent.agent.current-session'
const sessionId = ref('')
const messages = ref<ChatMessage[]>([])
const draft = ref('')
const sending = ref(false)
const loadingHistory = ref(false)
const historyError = ref('')
const scrollArea = ref<HTMLElement | null>(null)
let controller: AbortController | undefined
let followBottom = true
let disposed = false

function saveSession(id: string) { try { localStorage.setItem(storageKey, id) } catch { /* Session remains usable until this page is closed. */ } }
async function newSession() {
  if (sending.value) return
  controller?.abort()
  const current = new AbortController(); controller = current
  loadingHistory.value = true; historyError.value = ''
  try {
    const session = await createAgentSession(undefined, current.signal)
    if (disposed || current.signal.aborted) return
    sessionId.value = session.session_id; saveSession(sessionId.value); messages.value = []; draft.value = ''; followBottom = true
  } catch (error) {
    if (!disposed && !current.signal.aborted) historyError.value = error instanceof Error ? error.message : '请稍后重试。'
  } finally { if (controller === current) { controller = undefined; loadingHistory.value = false } }
}
async function loadHistory() {
  controller?.abort()
  const current = new AbortController(); controller = current
  loadingHistory.value = true; historyError.value = ''
  try {
    const result = await getAgentHistory(sessionId.value, current.signal)
    if (disposed || current.signal.aborted) return
    messages.value = result.messages.map((message) => ({ ...message, status: message.role === 'assistant' ? 'complete' : undefined }))
    followBottom = true; scrollToBottom()
  } catch (error) {
    if (!disposed && !current.signal.aborted) {
      if (error instanceof AgentApiError && error.status === 404) { await newSession(); return }
      historyError.value = error instanceof Error ? error.message : '请稍后重试。'
    }
  } finally { if (controller === current) { controller = undefined; loadingHistory.value = false } }
}
function updateScrollPosition() { const el = scrollArea.value; if (el) followBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 100 }
function scrollToBottom() { if (followBottom) void nextTick(() => { const el = scrollArea.value; if (el && followBottom) el.scrollTop = el.scrollHeight }) }
function onKeydown(event: KeyboardEvent) { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); void send() } }
async function send() {
  const text = draft.value
  if (!text.trim() || text.length > 8000 || sending.value || loadingHistory.value || historyError.value) return
  const turnId = crypto.randomUUID()
  draft.value = ''; followBottom = true
  messages.value.push({ role: 'user', content: text, turn_id: turnId })
  messages.value.push({ role: 'assistant', content: '', turn_id: turnId, status: 'running', tools: [] })
  const answer = messages.value[messages.value.length - 1]!
  await runTurn(answer, text, turnId)
}
async function runTurn(answer: ChatMessage, text: string, turnId: string) {
  if (sending.value) return
  answer.content = ''; answer.status = 'running'; answer.error = undefined; answer.errorCode = undefined; answer.tools = []
  sending.value = true
  const current = new AbortController(); controller = current
  scrollToBottom()
  try { await streamAgentChat(sessionId.value, turnId, text, (event) => { applyAgentEvent(answer, event); scrollToBottom() }, current.signal) }
  catch (error) { if (!disposed && !current.signal.aborted) { answer.status = 'failed'; answer.error = error instanceof Error ? error.message : '请求失败，请稍后重试。'; answer.errorCode = error instanceof AgentApiError && error.status === 409 ? 'AGENT_TURN_CONFLICT' : undefined } }
  finally { if (controller === current) controller = undefined; if (!disposed) sending.value = false; scrollToBottom() }
}
async function retryTurn(index: number) {
  const answer = messages.value[index]
  const user = messages.value[index - 1]
  if (!answer || answer.role !== 'assistant' || !answer.turn_id || !user || user.role !== 'user') return
  await runTurn(answer, user.content, answer.turn_id)
}
function restoreDraft(index: number) { const previous = messages.value[index - 1]; if (previous?.role === 'user') draft.value = previous.content }
async function copyCode(event: MouseEvent) {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('.agent-code-copy')
  const code = button?.parentElement?.nextElementSibling?.querySelector('code')
  if (!button || !code) return
  try { await navigator.clipboard.writeText(code.textContent || ''); button.textContent = '已复制'; window.setTimeout(() => { button.textContent = '复制' }, 2000) }
  catch { button.textContent = '复制失败' }
}
onMounted(() => {
  let existing: string | null = null
  try { existing = localStorage.getItem(storageKey) } catch { /* Storage may be unavailable. */ }
  if (existing && existing.trim()) { sessionId.value = existing; void loadHistory() } else void newSession()
})
onBeforeUnmount(() => { disposed = true; controller?.abort() })
</script>

<style scoped>
.agent-page { position:relative; height:100dvh; min-height:400px; display:flex; flex-direction:column; overflow:hidden; isolation:isolate; color:var(--ka-text); background:radial-gradient(circle at 95% 0%,#fff1da,transparent 35%),var(--ka-page); }
.agent-grain { position:absolute; inset:0; z-index:-1; opacity:.04; pointer-events:none; }
.agent-corners { position:absolute; z-index:-1; right:0; bottom:0; width:min(600px,60vw); opacity:.6; pointer-events:none; }
.agent-header { flex:none; height:72px; display:flex; align-items:center; gap:24px; padding:0 clamp(20px,4vw,48px); border-bottom:1px solid var(--ka-border); background:rgba(255,252,246,.6); }
.agent-brand { display:flex; align-items:center; gap:9px; font-size:22px; letter-spacing:-.03em; }.agent-brand svg { color:var(--ka-primary); }.agent-divider { height:26px; width:1px; background:var(--ka-border); }.agent-header__title { font-weight:700; font-size:17px; }.agent-new { margin-left:auto; border:1px solid var(--ka-border); border-radius:999px; padding:9px 15px; color:var(--ka-text); background:var(--ka-surface); }.agent-new span { color:var(--ka-primary-hover); font-size:20px; vertical-align:-1px; }
.agent-scroll { min-height:0; flex:1; overflow-y:auto; overscroll-behavior:contain; }.agent-content { width:min(100% - 48px,1120px); margin:auto; padding:42px 0 28px; }.agent-welcome { display:flex; align-items:center; justify-content:center; gap:24px; min-height:42vh; }.agent-welcome img { width:140px; }.agent-welcome h1 { margin:0 0 12px; font-size:32px; }.agent-welcome p { color:var(--ka-text-secondary); }.agent-eyebrow { color:var(--ka-primary-hover)!important; font-weight:700; }
.agent-message { margin-bottom:36px; }.agent-message--user { display:flex; justify-content:flex-end; align-items:flex-start; gap:12px; }.agent-user-text { max-width:70%; padding:14px 22px; border-radius:24px; background:#fce4c4; line-height:1.6; white-space:pre-wrap; overflow-wrap:anywhere; }.agent-user-avatar { display:grid; width:38px; height:38px; flex:none; place-items:center; border-radius:50%; color:#a46d37; background:#f5dfc3; font-size:13px; font-weight:700; }.agent-message--assistant { display:flex; gap:24px; align-items:flex-start; }.agent-avatar { width:76px; height:76px; flex:none; object-fit:contain; }.agent-answer { min-width:0; flex:1; max-width:960px; padding-top:10px; }.agent-answer__label { font-weight:700; margin-bottom:16px; }.agent-answer__label span { margin-left:6px; color:var(--ka-text-muted); font-size:12px; font-weight:400; }.agent-thinking { color:var(--ka-text-secondary); }.agent-tools { margin-bottom:18px; padding:4px 18px; border:1px solid var(--ka-border); border-left:3px solid var(--ka-primary); border-radius:16px; background:rgba(255,252,246,.72); }.agent-tool { display:flex; align-items:center; gap:12px; padding:12px 0; }.agent-tool + .agent-tool { border-top:1px solid var(--ka-border); }.agent-tool__icon { color:var(--ka-primary); }.agent-tool__state { margin-left:auto; font-size:12px; color:#a56a2c; }.agent-tool__state--success { color:#548460; }.agent-tool__state--failed { color:#b35245; }
.agent-notice { padding:18px; border-radius:16px; background:var(--ka-surface); color:var(--ka-text-secondary); }.agent-notice--error { color:#a34f40; }.agent-notice p { margin:8px 0; }.agent-notice button,.agent-answer__error button { margin-right:14px; padding:0; border:0; color:var(--ka-primary-hover); background:none; text-decoration:underline; }.agent-answer__error { margin-top:15px; color:#a34f40; font-size:13px; }.agent-answer__error span { display:block; margin:6px 0; color:var(--ka-text-secondary); }
.agent-composer-wrap { flex:none; width:min(100% - 48px,1120px); margin:0 auto; padding:12px 0 14px; }.agent-composer { padding:15px 18px 10px; border:1px solid var(--ka-border); border-radius:24px; background:rgba(255,252,246,.96); box-shadow:0 10px 35px var(--ka-shadow); }.agent-composer:focus-within { border-color:var(--ka-primary); }.agent-composer textarea { display:block; width:100%; max-height:160px; min-height:46px; resize:vertical; border:0; outline:0; color:var(--ka-text); background:transparent; line-height:1.6; }.agent-composer textarea::placeholder { color:var(--ka-text-muted); }.agent-composer__footer { display:flex; justify-content:space-between; align-items:center; color:var(--ka-text-muted); font-size:12px; }.agent-composer__footer button { width:40px; height:40px; border:0; border-radius:50%; color:white; background:var(--ka-primary); font-size:25px; }.agent-composer__footer button:disabled { opacity:.45; cursor:not-allowed; }.agent-composer-wrap > p { margin:8px 0 0; text-align:center; color:var(--ka-text-muted); font-size:11px; }
.agent-markdown { color:var(--ka-text); line-height:1.8; overflow-wrap:anywhere; }.agent-markdown :deep(h1),.agent-markdown :deep(h2),.agent-markdown :deep(h3) { line-height:1.4; margin:22px 0 12px; }.agent-markdown :deep(h1) { font-size:24px; }.agent-markdown :deep(h2) { font-size:20px; }.agent-markdown :deep(h3) { font-size:18px; }.agent-markdown :deep(a) { color:var(--ka-primary-hover); text-decoration:underline; }.agent-markdown :deep(pre) { margin:0; padding:16px; overflow-x:auto; background:#f7ebdd; border-radius:0 0 14px 14px; line-height:1.7; }.agent-markdown :deep(code) { font-family:Consolas,monospace; }.agent-markdown :deep(.agent-code-head) { display:flex; justify-content:space-between; align-items:center; margin-top:16px; padding:8px 14px; border-radius:14px 14px 0 0; background:#f2dfc9; color:var(--ka-text-secondary); font-size:12px; }.agent-markdown :deep(.agent-code-copy) { border:0; color:var(--ka-primary-hover); background:transparent; }.agent-markdown :deep(.hljs-keyword),.agent-markdown :deep(.hljs-selector-tag) { color:#a45836; }.agent-markdown :deep(.hljs-string) { color:#64805a; }.agent-markdown :deep(.hljs-number),.agent-markdown :deep(.hljs-literal) { color:#ad7838; }.agent-markdown :deep(.hljs-comment) { color:#9a8b78; }
@media (max-width:767px) { .agent-header { height:64px; gap:12px; padding:0 16px; }.agent-brand { font-size:18px; }.agent-header__title { font-size:14px; }.agent-new { font-size:12px; padding:7px 10px; }.agent-content { width:calc(100% - 32px); padding-top:24px; }.agent-message--assistant { gap:12px; }.agent-avatar { width:48px; height:48px; }.agent-user-text { max-width:85%; }.agent-welcome { flex-direction:column; text-align:center; gap:4px; }.agent-welcome img { width:110px; }.agent-welcome h1 { font-size:26px; }.agent-composer-wrap { width:calc(100% - 24px); padding-bottom:8px; }.agent-composer { border-radius:20px; }.agent-tool { font-size:14px; } }
</style>
