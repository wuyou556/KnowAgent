import { describe, expect, it } from 'vitest'
import { parseSourceId } from '../sourceId'

describe('source ID navigation input', () => {
  const uuid = 'ce290a02-b4ee-4bf9-9cba-871fd2645d3b'

  it('normalizes pasted UUIDs without restricting their version', () => {
    expect(parseSourceId(uuid)).toBe(uuid)
    expect(parseSourceId(`  ${uuid.toUpperCase()}  `)).toBe(uuid)
    expect(parseSourceId(uuid.replaceAll('-', ''))).toBe(uuid)
    expect(parseSourceId('00000000-0000-0000-0000-000000000000')).toBe('00000000-0000-0000-0000-000000000000')
  })

  it.each(['', '   ', 'notes.md', '/sources/id', '../upload', 'https://example.com', 'source-1', 'zz290a02-b4ee-4bf9-9cba-871fd2645d3b', 'ce290a02b4ee-4bf9-9cba-871fd2645d3b'])('rejects malformed source input: %s', (value) => {
    expect(parseSourceId(value)).toBeNull()
  })
})
