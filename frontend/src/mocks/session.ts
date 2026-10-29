import { reactive } from 'vue'
import type { PrototypeSourceStatus } from './prototype'

/** In-memory demonstration state only. A browser refresh resets it. */
export const prototypeSession = reactive({
  statusBySource: {} as Record<string, PrototypeSourceStatus>,
  filenameBySource: {} as Record<string, string>,
})
export const mockSourceId = 'source-python-001'
export const mockFilename = 'Python 入门与实践.md'
