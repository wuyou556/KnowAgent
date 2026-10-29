/**
 * Server-side parsed draft. `full_title` and `level` are derived fields from
 * the parser response and are intentionally optional here: confirmation does
 * not depend on either field.
 */
export interface ParsedContentPoint {
  title: string
  content: string
  full_title?: string
  level?: number
}

export interface ParsedSubPoint {
  title: string
  children: ParsedContentPoint[]
  full_title?: string
  level?: number
}

export interface ParsedMajorPoint {
  title: string
  children: ParsedSubPoint[]
  full_title?: string
  level?: number
}

export interface ParsedDraft {
  major_points: ParsedMajorPoint[]
}

export interface EditableContentPoint {
  uiKey: string
  title: string
  content: string
}

export interface EditableSubPoint {
  uiKey: string
  title: string
  children: EditableContentPoint[]
}

export interface EditableMajorPoint {
  uiKey: string
  title: string
  children: EditableSubPoint[]
}

export interface EditableDraft {
  majorPoints: EditableMajorPoint[]
}
