/* @vitest-environment jsdom */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, defineComponent, h, nextTick, ref } from 'vue'
import { adaptParsedResult } from '../draftAdapter'

const mocks = vi.hoisted(() => ({ tree: vi.fn(), session: vi.fn() }))
vi.mock('../../../api/knowledge', () => ({ getKnowledgeTree: mocks.tree }))
vi.mock('../draftSession', () => ({ createDraftSession: mocks.session }))
vi.mock('vue-router', () => ({
  RouterLink: defineComponent({ setup: (_, { slots }) => () => h('a', slots.default?.()) }),
  useRoute: () => ({ params: { sourceId: 'source-1' } }),
  useRouter: () => ({ push: vi.fn() }),
}))
vi.mock('element-plus', () => ({ ElDialog: defineComponent({ setup: () => () => null }) }))
import SourceConfirmView from '../../../views/SourceConfirmView.vue'

let app: ReturnType<typeof createApp> | undefined
const settle = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
beforeEach(() => { mocks.tree.mockReset(); mocks.session.mockReset() })
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })

describe('source confirm view', () => {
  it('warns about LLM fallback and retries category loading without losing edits', async () => {
    const draft = ref(adaptParsedResult({ parse_method: 'full_text_fallback', fallback_reason: '无标题',
      categories: [{ category_id: null, title: '原分类', knowledge_points: [{ title: '点', content: '原文' }] }] }))
    const session = { result: ref({ parse_status: 'awaiting_confirm' }), draft, loading: ref(false), busy: ref(false),
      checking: ref(false), loadError: ref(null), submitError: ref(null), statusError: ref(null),
      needsStatusCheck: ref(false), canWrite: ref(true), load: vi.fn(), checkStatus: vi.fn(), submit: vi.fn(), dispose: vi.fn() }
    mocks.session.mockReturnValue(session)
    mocks.tree.mockRejectedValueOnce(new Error('加载失败')).mockResolvedValueOnce({ categories: [{ id: 'c1', title: 'Python' }] })
    const root = document.createElement('div'); document.body.appendChild(root)
    app = createApp(SourceConfirmView); app.mount(root); await settle()
    expect(root.textContent).toContain('已使用全文 LLM 兜底解析')
    expect(root.textContent).toContain('无标题')
    expect(root.textContent).toContain('无法加载已有分类')
    expect([...root.querySelectorAll('button')].find(button => button.textContent?.includes('确认导入知识库'))?.disabled).toBe(true)
    draft.value!.categories[0]!.title = '用户编辑'; await nextTick()
    const retry = [...root.querySelectorAll('button')].find(button => button.textContent?.includes('重新加载分类'))!
    retry.click(); await settle()
    expect(root.textContent).not.toContain('无法加载已有分类')
    expect(draft.value!.categories[0]!.title).toBe('用户编辑')
    expect([...root.querySelectorAll('option')].some(option => option.textContent === 'Python')).toBe(true)
    expect([...root.querySelectorAll('button')].find(button => button.textContent?.includes('确认导入知识库'))?.disabled).toBe(false)
  })
})
