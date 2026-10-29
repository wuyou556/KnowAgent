export interface KnowledgePointNode {
  id: string
  title: string
  full_title: string
  level: number
  children: KnowledgePointNode[]
}

export interface SourceTree {
  source_id: string
  source_name: string
  points: KnowledgePointNode[]
}

export interface SourceTreeResponse {
  sources: SourceTree[]
}
