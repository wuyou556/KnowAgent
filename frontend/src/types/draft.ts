export type ParseMethod = 'heading_classification' | 'full_text_fallback'
export interface ParsedKnowledgePoint { title: string; content: string }
export interface ParsedCategory { category_id: string | null; title: string; knowledge_points: ParsedKnowledgePoint[] }
export interface ParsedDraft { categories: ParsedCategory[]; parse_method: ParseMethod; fallback_reason: string | null }
export interface EditableKnowledgePoint { uiKey: string; title: string; content: string }
export interface EditableCategory { uiKey: string; categoryId: string | null; title: string; knowledgePoints: EditableKnowledgePoint[] }
export interface EditableDraft { categories: EditableCategory[]; parseMethod: ParseMethod; fallbackReason: string | null }
