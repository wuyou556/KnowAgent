import type { KnowledgePointNode, SourceTree } from '../../types/knowledge'

export function filterNode(node: KnowledgePointNode, query: string): KnowledgePointNode | null {
  if (node.title.toLocaleLowerCase().includes(query)) return node
  const children = node.children.map((child) => filterNode(child, query)).filter((child): child is KnowledgePointNode => child !== null)
  return children.length ? { ...node, children } : null
}

export function filterSources(sources: SourceTree[], query: string): SourceTree[] {
  const normalized = query.trim().toLocaleLowerCase()
  if (!normalized) return sources
  return sources.flatMap((source) => {
    const points = source.points.map((point) => filterNode(point, normalized)).filter((point): point is KnowledgePointNode => point !== null)
    return points.length ? [{ ...source, points }] : []
  })
}
