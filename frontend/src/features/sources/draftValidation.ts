import type { EditableDraft } from '../../types/draft'
export type DraftFieldErrors = Record<string, { title?: string; content?: string }>
export function validateDraftFields(draft: EditableDraft): DraftFieldErrors {
  const errors: DraftFieldErrors = {}
  for (const category of draft.categories) {
    if (!category.title.trim()) errors[category.uiKey] = { title: '请输入分类标题' }
    for (const point of category.knowledgePoints) {
      if (!point.title.trim()) errors[point.uiKey] = { title: '请输入知识点标题' }
      if (!point.content.trim()) errors[point.uiKey] = { ...errors[point.uiKey], content: '请输入知识点正文' }
    }
  }
  return errors
}
