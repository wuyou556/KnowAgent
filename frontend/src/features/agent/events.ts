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
  if (event.type === 'agent_completed') { message.content = event.data.final_response; message.status = 'complete' }
  if (event.type === 'agent_error') { message.status = 'failed'; message.error = event.data.message; message.errorCode = event.data.code }
}
