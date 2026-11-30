import { InputRule, Node, mergeAttributes, nodeInputRule } from '@tiptap/core'

import {
  MATH_BLOCK_INPUT_RE,
  MATH_INLINE_INPUT_RE,
  installMarkdownMath,
  serializeMathBlockMarkdown,
  serializeMathInlineMarkdown,
} from '../utils/markdownMath'

const latexAttribute = {
  latex: {
    default: '',
    parseHTML: (el: HTMLElement) => el.getAttribute('data-latex') || '',
    renderHTML: (attrs: Record<string, any>) => ({ 'data-latex': String(attrs.latex ?? '') }),
  },
}

/**
 * 行内公式(原子节点)。输入 `$x$` 即时转换; 编辑器中由 MathNodeView 用
 * katex.renderToString 渲染, 双击编辑源代码; Markdown 序列化为 `$x$`。
 */
export const MathInline = Node.create({
  name: 'mathInline',
  group: 'inline',
  inline: true,
  atom: true,
  selectable: true,

  addAttributes() {
    return { ...latexAttribute }
  },

  parseHTML() {
    return [{ tag: 'span[data-math-inline]' }]
  },

  renderHTML({ HTMLAttributes }) {
    return ['span', mergeAttributes(HTMLAttributes, { 'data-math-inline': '', class: 'math-inline' })]
  },

  addInputRules() {
    return [
      nodeInputRule({
        find: MATH_INLINE_INPUT_RE,
        type: this.type,
        getAttributes: (match: RegExpMatchArray) => ({ latex: match[2] }),
      }),
    ]
  },

  addStorage() {
    return {
      markdown: {
        serialize: serializeMathInlineMarkdown,
        parse: { setup: installMarkdownMath },
      },
    }
  },
})

/**
 * 输入规则: 多行块级公式的收尾行。依次输入
 *
 *   $$
 *   \frac{a}{b}
 *   $$
 *
 * 在最后一行输入 `$$` 时, 把上方的起始 `$$` 与中间各行合并为一个公式节点。
 * 只在收尾行本身只有一个 `$`、且上方存在独占一行的 `$$` 时触发。
 */
const MULTILINE_BLOCK_CLOSE_RE = /(?:^|\s)(\$\$)$/

function createMultilineBlockRule(): InputRule {
  return new InputRule({
    find: MULTILINE_BLOCK_CLOSE_RE,
    handler: ({ state, range }) => {
      const $from = state.doc.resolve(range.from)
      if ($from.depth !== 1) return null
      const paragraph = $from.parent
      if (paragraph.type.name !== 'paragraph') return null
      // 输入规则触发时第二个 `$` 还没写入文档。
      if (paragraph.textContent !== '$') return null
      if ($from.parentOffset !== paragraph.content.size) return null

      const closeIndex = $from.index(0)
      let openerIndex = -1
      for (let i = closeIndex - 1; i >= 0 && closeIndex - i <= 200; i--) {
        const child = state.doc.child(i)
        if (child.type.name !== 'paragraph') return null
        if (child.textContent.trim() === '$$') {
          openerIndex = i
          break
        }
      }
      if (openerIndex < 0 || closeIndex - openerIndex < 2) return null
      // Guard against swallowing a large section of unrelated text.
      if (closeIndex - openerIndex > 200) return null

      const lines: string[] = []
      for (let i = openerIndex + 1; i < closeIndex; i++) {
        lines.push(state.doc.child(i).textContent)
      }
      while (lines.length && !lines[0].trim()) lines.shift()
      while (lines.length && !lines[lines.length - 1].trim()) lines.pop()
      const latex = lines.join('\n')
      if (!latex.trim()) return null

      let openerStart = 0
      for (let i = 0; i < openerIndex; i++) openerStart += state.doc.child(i).nodeSize
      const block = state.schema.nodes.mathBlock.create({ latex })
      state.tr.replaceWith(openerStart, $from.after(1), block)
      return
    },
  })
}

/**
 * 块级公式(原子节点)。输入 `$$x$$` 即时转换; 整段匹配时直接替换段落,
 * 避免留下空段落; Markdown 序列化为 `$$\n...\n$$`。
 */
export const MathBlock = Node.create({
  name: 'mathBlock',
  group: 'block',
  atom: true,
  selectable: true,

  addAttributes() {
    return { ...latexAttribute }
  },

  parseHTML() {
    return [{ tag: 'div[data-math-block]' }]
  },

  renderHTML({ HTMLAttributes }) {
    return ['div', mergeAttributes(HTMLAttributes, { 'data-math-block': '', class: 'math-block' })]
  },

  addInputRules() {
    return [
      createMultilineBlockRule(),
      new InputRule({
        find: MATH_BLOCK_INPUT_RE,
        handler: ({ state, range, match }) => {
          const latex = match[2] || ''
          const block = state.schema.nodes.mathBlock.create({ latex })
          const $from = state.doc.resolve(range.from)
          const wholeParagraph = $from.parent.isTextblock
            && range.from === $from.start()
            && range.to === $from.end()
          // 与 nodeInputRule 一致: handleTextInput 触发时最后一个字符尚未写入文档
          state.tr.insertText(match[0][match[0].length - 1], range.to)
          if (wholeParagraph) {
            state.tr.replaceWith($from.before(1), $from.after(1), block)
          } else {
            const start = range.from + match[0].lastIndexOf(match[1])
            state.tr.replaceWith(start, start + match[1].length, block)
          }
        },
      }),
    ]
  },

  addStorage() {
    return {
      markdown: {
        serialize: serializeMathBlockMarkdown,
        parse: { setup: installMarkdownMath },
      },
    }
  },
})
