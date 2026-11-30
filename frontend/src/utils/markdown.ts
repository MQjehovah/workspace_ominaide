/**
 * Shared Markdown renderer for chat/AI answers.
 *
 * Uses the same math rules as the notes editor so that `$...$` and `$$...$$`
 * survive round-trips, and renders them with KaTeX for display.
 */
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import katex from 'katex'
import 'katex/dist/katex.min.css'
import { installMarkdownMath } from '../components/editor/utils/markdownMath'

const escapeHtml = (text: string): string =>
  text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')

export function renderTex(latex: string, displayMode: boolean): string {
  const src = String(latex || '')
  if (!src.trim()) return ''
  try {
    return katex.renderToString(src, {
      displayMode,
      throwOnError: false,
      output: 'htmlAndMathml',
      strict: 'ignore',
    })
  } catch {
    return `<code>${escapeHtml(src)}</code>`
  }
}

export function createMarkdownRenderer(): MarkdownIt {
  const md = new MarkdownIt({ html: false, linkify: true, breaks: true })
  installMarkdownMath(md)
  md.renderer.rules.math_inline = (tokens: any[], idx: number) =>
    renderTex(String(tokens[idx].content), false)
  md.renderer.rules.math_block = (tokens: any[], idx: number) =>
    `<div class="md-math-block">${renderTex(String(tokens[idx].content), true)}</div>`
  return md
}

const md = createMarkdownRenderer()

/**
 * LLMs often emit LaTeX with `\[...\]` / `\(...\)` delimiters instead of the
 * Markdown `$$...$$` / `$...$` form. Normalise before rendering so both show up.
 */
export function normalizeMathDelimiters(text: string): string {
  return String(text || '')
    .replace(/\\\[([\s\S]+?)\\\]/g, (_m, expr: string) => `\n$$\n${expr.trim()}\n$$\n`)
    .replace(/\\\(([\s\S]+?)\\\)/g, (_m, expr: string) => `$${expr.trim()}$`)
}

export function renderMarkdown(text: string): string {
  return DOMPurify.sanitize(md.render(normalizeMathDelimiters(text)))
}
