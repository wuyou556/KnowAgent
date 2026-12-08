// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import KnowledgeView from './KnowledgeView.vue'
import { getKnowledgePoint, getKnowledgeTree } from '../api/knowledge'

vi.mock('../api/knowledge', () => ({ getKnowledgeTree: vi.fn(), getKnowledgePoint: vi.fn() }))
const node = (id: string, title: string) => ({ id, title, full_title: title, object_key: `${id}.md` })
const tree = { categories: [{ id: 'c1', title: '分类一', knowledge_points: [node('p1', '知识一'), node('p2', '知识二')] }, { id: 'c2', title: '分类二', knowledge_points: [node('p3', '知识三')] }] }
const point = (id: string) => ({ ...node(id, `正文${id}`), category: { id: id === 'p3' ? 'c2' : 'c1', title: '分类' }, content: `## 内容${id}`, content_titles: [], created_at: '', updated_at: '' })
let app: App | undefined
async function flush() { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
async function mount() {
  const root = document.createElement('div'); document.body.appendChild(root)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/knowledge', component: KnowledgeView }, { path: '/agent', component: { template: '<div></div>' } }] })
  await router.push('/knowledge'); await router.isReady()
  app = createApp(KnowledgeView); app.use(router); app.mount(root); await flush()
  return root
}
afterEach(() => { app?.unmount(); document.body.innerHTML = ''; vi.restoreAllMocks(); vi.resetAllMocks() })

describe('知识库页面', () => {
  it('连续展示当前分类的知识点，点击目录滚动并支持搜索和切换分类', async () => {
    const scroll = vi.fn(); vi.stubGlobal('HTMLElement', HTMLElement); Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: scroll })
    vi.mocked(getKnowledgeTree).mockResolvedValue(tree)
    vi.mocked(getKnowledgePoint).mockImplementation(async id => point(id))
    const root = await mount()
    expect(getKnowledgePoint).toHaveBeenCalledTimes(2)
    expect([...root.querySelectorAll('.reader-heading h2')].map(el => el.textContent)).toEqual(['知识一', '知识二'])
    expect(root.textContent).toContain('内容p1'); expect(root.textContent).toContain('内容p2')
    expect(root.querySelector<HTMLButtonElement>('.reader-edit')?.disabled).toBe(true)
    const buttons = root.querySelectorAll<HTMLButtonElement>('.directory-group__item')
    buttons[1].click(); await flush()
    expect(scroll).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' })
    expect(buttons[1].getAttribute('aria-current')).toBe('true')
    root.querySelectorAll<HTMLButtonElement>('.directory-group__category')[1].click(); await flush()
    expect([...root.querySelectorAll('.reader-heading h2')].map(el => el.textContent)).toEqual(['知识三'])
    expect(root.textContent).toContain('内容p3')
    const input = root.querySelector<HTMLInputElement>('.directory-search input')!
    input.value = '知识一'; input.dispatchEvent(new Event('input')); await nextTick()
    expect(root.querySelectorAll('.directory-group__item')).toHaveLength(1)
    root.querySelector<HTMLButtonElement>('.directory-group__toggle')!.click(); await nextTick()
    expect(root.querySelector('.directory-group__item')).toBeNull()
  })
  it('空知识库展示空状态', async () => {
    vi.mocked(getKnowledgeTree).mockResolvedValue({ categories: [] })
    const root = await mount()
    expect(root.textContent).toContain('你的知识库还是空的')
    expect(getKnowledgePoint).not.toHaveBeenCalled()
  })
  it('单个知识点加载失败后可重试，其他知识点仍显示', async () => {
    vi.mocked(getKnowledgeTree).mockResolvedValue(tree)
    vi.mocked(getKnowledgePoint).mockImplementation(async id => { if (id === 'p1' && vi.mocked(getKnowledgePoint).mock.calls.filter(call => call[0] === 'p1').length === 1) throw new Error('网络异常'); return point(id) })
    const root = await mount()
    expect(root.textContent).toContain('知识点暂时无法加载'); expect(root.textContent).toContain('内容p2')
    root.querySelector<HTMLButtonElement>('.point-status button')!.click(); await flush()
    expect(root.textContent).toContain('内容p1')
  })
  it('切换分类后忽略旧请求的迟到结果', async () => {
    vi.mocked(getKnowledgeTree).mockResolvedValue(tree)
    let resolveOld!: (value: ReturnType<typeof point>) => void
    vi.mocked(getKnowledgePoint).mockImplementation(id => id === 'p1' ? new Promise(resolve => { resolveOld = resolve }) : Promise.resolve(point(id)))
    const root = await mount()
    const oldSignal = vi.mocked(getKnowledgePoint).mock.calls[0][1]!.signal!
    root.querySelectorAll<HTMLButtonElement>('.directory-group__category')[1].click(); await flush()
    expect(oldSignal.aborted).toBe(true)
    resolveOld(point('p1')); await flush()
    expect(root.textContent).toContain('内容p3'); expect(root.textContent).not.toContain('内容p1')
  })
})
