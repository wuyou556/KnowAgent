/* @vitest-environment jsdom */
import { afterEach, describe, expect, it } from 'vitest'
import { createApp, nextTick, reactive } from 'vue'
import DraftEditor from '../DraftEditor.vue'
import { adaptParsedResult } from '../draftAdapter'

let app: ReturnType<typeof createApp> | undefined
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })

describe('DraftEditor category target', () => {
  it('switches existing/new categories and validates stale ids', async () => {
    const draft = reactive(adaptParsedResult({ parse_method: 'heading_classification', fallback_reason: null,
      categories: [{ category_id: 'missing', title: '旧分类', knowledge_points: [{ title: '点', content: '内容' }] }] })!)
    const root = document.createElement('div'); document.body.appendChild(root)
    app = createApp(DraftEditor, { draft, categories: [{ id: 'valid', title: '已有分类' }] })
    const instance = app.mount(root) as unknown as { validate: () => boolean }
    expect(instance.validate()).toBe(false)
    await nextTick()
    expect(root.textContent).toContain('目标分类已失效')
    const select = root.querySelector('select')!
    select.value = 'valid'; select.dispatchEvent(new Event('change')); await nextTick()
    expect(draft.categories[0]!.categoryId).toBe('valid')
    expect(draft.categories[0]!.title).toBe('已有分类')
    expect(root.querySelector<HTMLInputElement>('input[aria-label="分类标题"]')!.readOnly).toBe(true)
    expect(instance.validate()).toBe(true)
    select.value = ''; select.dispatchEvent(new Event('change')); await nextTick()
    expect(draft.categories[0]!.categoryId).toBeNull()
    expect(root.querySelector<HTMLInputElement>('input[aria-label="分类标题"]')!.readOnly).toBe(false)
  })
})
