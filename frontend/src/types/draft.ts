export interface ParsedKnowledgePoint { title: string; content: string }
export interface ParsedCategory { title: string; knowledge_points: ParsedKnowledgePoint[] }
export interface ParsedDraft { categories: ParsedCategory[] }
export interface EditableKnowledgePoint { uiKey: string; title: string; content: string }
export interface EditableCategory { uiKey: string; title: string; knowledgePoints: EditableKnowledgePoint[] }
export interface EditableDraft { categories: EditableCategory[] }
