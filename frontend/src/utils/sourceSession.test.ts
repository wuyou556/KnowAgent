import { describe, expect, it } from 'vitest'
import { getRecentSource, saveRecentSource } from './sourceSession'

describe('source session storage', () => {
  it('round-trips a source session and filters a different source', () => {
    const source = { sourceId: 'source-1', filename: 'notes.md', createdAt: '2026-10-29T00:00:00Z' }
    saveRecentSource(source)
    expect(getRecentSource('source-1')).toEqual(source)
    expect(getRecentSource('source-2')).toBeNull()
  })

  it('falls back safely for malformed or unavailable storage', () => {
    sessionStorage.setItem('knowagent.recent-source', '{bad json')
    expect(getRecentSource()).toBeNull()
    sessionStorage.clear()
    expect(getRecentSource('source-1')).toBeNull()
  })
})

