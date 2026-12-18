import type { AgentEvent, ChatMessage } from './types'

export function applyAgentEvent(message: ChatMessage, event: AgentEvent): void {
  if (event.type === 'message_delta') message.content += event.data.content
  if (event.type === 'tool_started') {
    const tools = message.tools ?? (message.tools = [])
    if (!tools.some((tool) => tool.id === event.data.call_id)) tools.push({ id: event.data.call_id, name: event.data.tool, status: 'running' })
  }
  if (event.type === 'tool_completed') {
    const tools = message.tools ?? (message.tools = [])
    const tool = tools.find((item) => item.id === event.data.call_id)
    if (tool) tool.status = event.data.ok ? 'success' : 'failed'
    else tools.push({ id: event.data.call_id, name: event.data.tool, status: event.data.ok ? 'success' : 'failed' })
  }
  if (event.type === 'summary_proposal') {
    message.message_id = event.data.message_id
    message.summary_proposal = { proposal_id: event.data.proposal_id }
  }
  if (event.type === 'draft_ready') {
    const statuses = ['awaiting_review', 'importing', 'completed', 'failed', 'cancelled'] as const
    const status = statuses.includes(event.data.status as (typeof statuses)[number]) ? event.data.status as (typeof statuses)[number] : 'awaiting_review'
    if (event.data.message_id) message.message_id = event.data.message_id
    message.draft = { task_id: event.data.task_id ?? '', markdown: event.data.draft_markdown ?? '', revision: event.data.revision ?? 1, status, error: null, confirmed_revision: null }
  }
  if (event.type === 'agent_completed') { message.content = event.data.final_response ?? message.content; message.message_id = event.data.message_id ?? message.message_id; message.status = 'complete' }
  if (event.type === 'agent_error') { message.status = 'failed'; message.error = event.data.message; message.errorCode = event.data.code }
}
