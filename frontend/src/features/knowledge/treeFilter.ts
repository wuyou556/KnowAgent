import type { Category } from '../../types/knowledge'
export function filterCategories(categories: Category[], query: string): Category[] {
  const normalized = query.trim().toLocaleLowerCase()
  if (!normalized) return categories
  return categories.flatMap((category) => {
    if (category.title.toLocaleLowerCase().includes(normalized) || category.source?.name.toLocaleLowerCase().includes(normalized)) return [category]
    const knowledge_points = category.knowledge_points.filter((point) => point.title.toLocaleLowerCase().includes(normalized))
    return knowledge_points.length ? [{ ...category, knowledge_points }] : []
  })
}
