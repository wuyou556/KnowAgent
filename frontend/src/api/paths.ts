export const apiPaths = {
  knowledgePoints: '/knowledge-points',
  knowledgePoint: (id: string) => `/knowledge-points/${encodeURIComponent(id)}`,
} as const
