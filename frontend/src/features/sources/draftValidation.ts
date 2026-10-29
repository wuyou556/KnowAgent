import type { EditableDraft } from '../../types/draft'

export type DraftFieldErrors = Record<string, { title?: string; content?: string }>

/** UI-only required-field feedback; does not change the backend DTO contract. */
export function validateDraftFields(draft: EditableDraft): DraftFieldErrors {
  const errors: DraftFieldErrors = {}
  const checkTitle = (key: string, title: string) => {
    if (!title.trim()) errors[key] = { title: '请输入知识点标题' }
  }
  for (const major of draft.majorPoints) {
    checkTitle(major.uiKey, major.title)
    for (const sub of major.children) {
      checkTitle(sub.uiKey, sub.title)
      for (const leaf of sub.children) {
        checkTitle(leaf.uiKey, leaf.title)
        if (!leaf.content.trim()) errors[leaf.uiKey] = { ...errors[leaf.uiKey], content: '请输入知识点正文' }
      }
    }
  }
  return errors
}
