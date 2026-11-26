import { beforeEach, describe, expect, it } from 'vitest'
import { auth } from '../features/auth/session'
import { getRecentSource, saveRecentSource } from './sourceSession'

describe('source session storage', () => {
  beforeEach(() => { auth.user = { id: 'user-a', username: 'alice' }; sessionStorage.clear() })
  it('round-trips a source session and filters a different source', () => {
    const source = { sourceId: 'source-1', filename: 'notes.md', createdAt: '2026-10-29T00:00:00Z' }
    saveRecentSource(source)
    expect(getRecentSource('source-1')).toEqual(source)
    expect(getRecentSource('source-2')).toBeNull()
  })

  it('isolates stored source by user', () => {
    saveRecentSource({ sourceId: 'private', filename: '私有.md', createdAt: 'now' })
    auth.user = { id: 'user-b', username: 'bob' }
    expect(getRecentSource()).toBeNull()
  })

  it('falls back safely for malformed or unavailable storage', () => {
    sessionStorage.setItem('knowagent.recent-source.user-a', '{bad json')
    expect(getRecentSource()).toBeNull()
    sessionStorage.clear()
    expect(getRecentSource('source-1')).toBeNull()
  })
})

