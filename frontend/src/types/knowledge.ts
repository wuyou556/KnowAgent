export interface KnowledgeSourceSummary { id: string; name: string }
export interface KnowledgePointNode { source_id: string | null; id: string; title: string; full_title: string; object_key: string }
export interface Category { id: string; title: string; knowledge_points: KnowledgePointNode[] }
export interface KnowledgeTreeResponse { categories: Category[] }
export interface ContentTitle { chapter_key: string; title: string; level: number; path: string[]; order: number }
export interface KnowledgePointDetail extends KnowledgePointNode { category: { id: string; title: string }; source: KnowledgeSourceSummary | null; content: string; content_titles: ContentTitle[]; created_at: string; updated_at: string }
