export type AgentEvent =
  | { type: 'agent_started'; data: Record<string, never> }
  | { type: 'message_delta'; data: { content: string } }
  | { type: 'tool_started'; data: { tool: string; call_id: string } }
  | { type: 'tool_completed'; data: { tool: string; call_id: string; ok: boolean } }
  | { type: 'agent_completed'; data: { final_response: string } }
  | { type: 'agent_error'; data: { code: string; message: string } }

export interface HistoryMessage { role: 'user' | 'assistant'; content: string }
export interface HistoryResponse { session_id: string; messages: HistoryMessage[] }
export interface ToolState { id: string; name: string; status: 'running' | 'success' | 'failed' }
export interface ChatMessage { role: 'user' | 'assistant'; content: string; status?: 'running' | 'complete' | 'failed'; tools?: ToolState[]; error?: string }
