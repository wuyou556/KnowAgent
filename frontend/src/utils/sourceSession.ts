import { auth } from '../features/auth/session'
import type { RecentSourceSession } from '../types/session'

const storageKey = () => `knowagent.recent-source.${auth.user?.id ?? 'anonymous'}`

function isRecentSource(value: unknown): value is RecentSourceSession {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
  const data = value as Record<string, unknown>
  return typeof data.sourceId === 'string'
    && typeof data.filename === 'string'
    && typeof data.createdAt === 'string'
}

export function saveRecentSource(source: RecentSourceSession): void {
  try { sessionStorage.setItem(storageKey(), JSON.stringify({ sourceId: source.sourceId, filename: source.filename, createdAt: source.createdAt })) } catch { /* Storage is optional. */ }
}

export function getRecentSource(sourceId?: string): RecentSourceSession | null {
  try {
    const raw = sessionStorage.getItem(storageKey())
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    return isRecentSource(parsed) && (!sourceId || parsed.sourceId === sourceId)
      ? { sourceId: parsed.sourceId, filename: parsed.filename, createdAt: parsed.createdAt } : null
  } catch { return null }
}
