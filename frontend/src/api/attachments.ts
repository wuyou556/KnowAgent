import { readRequest, writeRequest } from './client'

export interface ChatAttachment { id: string; filename: string; source_id: string | null; status: string }

function parseItem(value: unknown): ChatAttachment {
  if (!value || typeof value !== 'object') throw new Error('附件响应格式无效')
  const item = value as Record<string, unknown>
  if (typeof item.id !== 'string' || typeof item.filename !== 'string' || typeof item.status !== 'string' || !(item.source_id === null || typeof item.source_id === 'string')) throw new Error('附件响应格式无效')
  return item as unknown as ChatAttachment
}

export async function listChatAttachments(session: string, signal?: AbortSignal): Promise<ChatAttachment[]> {
  const data = await readRequest({ url: `/agent/sessions/${encodeURIComponent(session)}/attachments`, signal })
  if (!Array.isArray(data)) throw new Error('附件列表格式无效')
  return data.map(parseItem)
}

export async function uploadChatAttachment(session: string, file: File, signal?: AbortSignal): Promise<ChatAttachment> {
  const data = new FormData(); data.append('file', file)
  return parseItem(await writeRequest({ url: `/agent/sessions/${encodeURIComponent(session)}/attachments`, data, signal }))
}
