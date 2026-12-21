export type AgentEvent =
  | { type: 'agent_started'; data: { message_id?: string } }
  | { type: 'message_delta'; data: { content: string } }
  | { type: 'tool_started'; data: { tool: string; call_id: string } }
  | { type: 'tool_completed'; data: { tool: string; call_id: string; ok: boolean } }
  | { type: 'summary_proposal'; data: { proposal_id: string; message_id: string } }
  | { type: 'draft_ready'; data: { task_id?: string; message_id?: string; revision?: number; status?: string; draft_markdown?: string } }
  | { type: 'agent_completed'; data: { final_response?: string; message_id?: string } }
  | { type: 'agent_error'; data: { code: string; message: string; draft_task_id?: string } }

export interface AgentSession { session_id: string; title: string | null; created_at: string; updated_at: string }
export interface AgentSessionListItem extends AgentSession { last_message_preview: string | null; last_message_at: string | null }
export interface AgentSessionListResponse { items: AgentSessionListItem[]; total: number; page: number; page_size: number }
export interface MessageAttachment { filename: string; size: number }
export type ImportReviewAction = 'add' | 'merge' | 'skip' | 'review'
export interface ImportCandidate { id: string; title: string; content: string; version: string | null }
export interface ImportItemEdit { id: number; action: ImportReviewAction; target_id: string | null; category: string; title: string; content: string }
export interface ImportReviewItem extends ImportItemEdit { source_category: string; source_title: string; source_content: string; candidates: ImportCandidate[]; reason: string | null }
export interface MessageDraft { review_items?: ImportReviewItem[] | null; task_id: string; markdown: string; revision: number; status: 'awaiting_review' | 'importing' | 'completed' | 'failed' | 'cancelled'; error: string | null; confirmed_revision: number | null }
export type MessageContentPart = { type: 'text'; text: string } | { type: 'image'; attachment_id: string }
export interface SummaryProposal { proposal_id: string }
export interface HistoryMessage { message_id: string; turn_id: string; role: 'user' | 'assistant'; content: string; content_parts?: MessageContentPart[] | null; created_at: string; attachment: MessageAttachment | null; draft: MessageDraft | null; summary_proposal?: SummaryProposal | null }
export interface HistoryResponse extends AgentSession { messages: HistoryMessage[]; has_more: boolean; next_cursor: string | null }
export interface ToolState { id: string; name: string; status: 'running' | 'success' | 'failed' }
export interface ChatMessage { role: 'user' | 'assistant'; content: string; content_parts?: MessageContentPart[] | null; uploadedImage?: boolean; message_id?: string; turn_id?: string; created_at?: string; attachment?: MessageAttachment | null; draft?: MessageDraft | null; summary_proposal?: SummaryProposal | null; summaryError?: string; status?: 'running' | 'complete' | 'failed'; tools?: ToolState[]; error?: string; errorCode?: string; retryPdf?: File; runId?: string; canRetryPdf?: boolean; resumeRun?: AgentRun }

export interface AgentRun { run_id: string; turn_id: string; message_id: string | null; is_compaction: boolean; status: 'queued' | 'running' | 'succeeded' | 'failed' | 'interrupted'; last_seq: number }
