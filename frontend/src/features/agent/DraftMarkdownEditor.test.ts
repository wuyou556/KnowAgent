// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, defineComponent, h, nextTick, ref, type App } from 'vue'
import DraftMarkdownEditor from './DraftMarkdownEditor.vue'

let app: App | undefined
function mount(initial = '# 原始标题', disabled = false) {
  const root = document.createElement('div')
  document.body.appendChild(root)
  const wrapper = defineComponent({ setup() { const text = ref(initial); return () => h(DraftMarkdownEditor, { modelValue: text.value, disabled, 'onUpdate:modelValue': value => { text.value = value } }) } })
  app = createApp(wrapper); app.mount(root)
  return root
}
afterEach(() => { app?.unmount(); document.body.replaceChildren(); vi.unstubAllGlobals() })
describe('Markdown 草稿编辑器', () => {
  it('源码高亮并保留编辑内容，预览安全渲染后可切回源码', async () => {
    const root = mount()
    expect(root.querySelector('.hljs-section')).not.toBeNull()
    const textarea = root.querySelector('textarea')!
    textarea.value = '# 新标题\n\n<script>alert(1)</script>\n\n**加粗**'
    textarea.dispatchEvent(new Event('input')); await nextTick()
    expect(root.querySelector('.draft-editor__highlight')?.textContent).toContain('新标题')
    const buttons = root.querySelectorAll<HTMLButtonElement>('.draft-editor__toolbar button')
    buttons[1].click(); await nextTick()
    expect(root.querySelector('.draft-editor__preview h1')?.textContent).toBe('新标题')
    expect(root.querySelector('.draft-editor__preview strong')?.textContent).toBe('加粗')
    expect(root.querySelector('.draft-editor__preview script')).toBeNull()
    buttons[0].click(); await nextTick()
    expect(root.querySelector('textarea')?.value).toBe(textarea.value)
  })
  it('复制当前内容并在失败时提示', async () => {
    const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('无权限'))
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const root = mount()
    const button = root.querySelector<HTMLButtonElement>('.draft-editor__footer button')!
    button.click(); await vi.waitFor(() => expect(button.textContent).toBe('已复制'))
    expect(writeText).toHaveBeenCalledWith('# 原始标题')
    button.click(); await vi.waitFor(() => expect(root.querySelector('[role="alert"]')?.textContent).toContain('复制失败'))
  })
  it('只读时仍可预览但不能编辑', async () => {
    const root = mount('# 标题', true)
    expect(root.querySelector<HTMLTextAreaElement>('textarea')?.disabled).toBe(true)
    root.querySelectorAll<HTMLButtonElement>('.draft-editor__toolbar button')[1].click(); await nextTick()
    expect(root.querySelector('.draft-editor__preview h1')?.textContent).toBe('标题')
  })
})
