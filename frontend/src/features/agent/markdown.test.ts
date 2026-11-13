// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { renderMarkdown } from './markdown'

describe('agent markdown', () => {
  it('renders code highlighting and copy button without unsafe HTML or URLs', () => {
    const html = renderMarkdown('## 标题\n\n<script>alert(1)</script> [x](javascript:alert(1))\n\n```js\nconst a = 1\n```')
    const container = document.createElement('div'); container.innerHTML = html
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('a[href^="javascript:"]')).toBeNull()
    expect(container.querySelector('.agent-code-copy')?.textContent).toBe('复制')
    expect(container.querySelector('pre code')?.textContent).toContain('const a = 1')
    expect(container.querySelector('.hljs-keyword')).not.toBeNull()
  })
})
