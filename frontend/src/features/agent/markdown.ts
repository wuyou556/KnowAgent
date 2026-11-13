import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import hljs from 'highlight.js/lib/common'

const markdown = new MarkdownIt({
  html: false,
  linkify: true,
  highlight(code, language) {
    if (language && hljs.getLanguage(language)) return hljs.highlight(code, { language, ignoreIllegals: true }).value
    return ''
  },
})

const defaultFence = markdown.renderer.rules.fence!
markdown.renderer.rules.fence = (tokens, index, options, env, self) => {
  const language = tokens[index]?.info.trim().split(/\s+/)[0] || '代码'
  return `<div class="agent-code-head"><span>${markdown.utils.escapeHtml(language)}</span><button class="agent-code-copy" type="button">复制</button></div>${defaultFence(tokens, index, options, env, self)}`
}

export function renderMarkdown(content: string): string {
  return DOMPurify.sanitize(markdown.render(content))
}
