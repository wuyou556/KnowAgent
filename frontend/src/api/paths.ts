export const apiPaths = {
  uploadMarkdown: '/upload/markdown',
  sources: '/sources',
  sourceStatus: (sourceId: string) => `/sources/${encodeURIComponent(sourceId)}`,
  sourceResult: (sourceId: string) => `/sources/${encodeURIComponent(sourceId)}/result`,
  sourceConfirm: (sourceId: string) => `/sources/${encodeURIComponent(sourceId)}/confirm`,
  sourceReject: (sourceId: string) => `/sources/${encodeURIComponent(sourceId)}/reject`,
  knowledgePoints: '/knowledge-points',
  knowledgePoint: (id: string) => `/knowledge-points/${encodeURIComponent(id)}`,
} as const
