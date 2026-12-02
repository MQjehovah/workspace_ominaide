import { Node, mergeAttributes } from '@tiptap/core'
import { VueNodeViewRenderer } from '@tiptap/vue-3'
import CanvasBoardView from './CanvasBoardView.vue'
import { installMarkdownCanvas, serializeCanvasMarkdown } from '../utils/markdownCanvas'

export const EMPTY_CANVAS = '{"elements":[]}'

/**
 * Inline canvas for notes: flowcharts, mind maps and freehand drawing in one
 * Excalidraw scene. Stored as a fenced ```omniaide-canvas block in Markdown.
 */
export const CanvasBoard = Node.create({
  name: 'canvasBoard',
  group: 'block',
  atom: true,
  selectable: true,
  draggable: false,
  isolating: true,
  defining: true,

  addAttributes() {
    return {
      data: {
        default: EMPTY_CANVAS,
        parseHTML: (el: HTMLElement) => {
          const encoded = el.getAttribute('data-canvas-json') || ''
          if (!encoded) return EMPTY_CANVAS
          try { return decodeURIComponent(encoded) } catch { return EMPTY_CANVAS }
        },
        renderHTML: (attrs: Record<string, any>) => ({
          'data-canvas-json': encodeURIComponent(String(attrs.data || EMPTY_CANVAS)),
        }),
      },
    }
  },

  parseHTML() {
    return [{ tag: 'div[data-canvas-json]' }]
  },

  renderHTML({ HTMLAttributes }) {
    return ['div', mergeAttributes(HTMLAttributes, { 'data-canvas': '' })]
  },

  addNodeView() {
    // All pointer/keyboard events belong to Excalidraw, not ProseMirror.
    return VueNodeViewRenderer(CanvasBoardView, { stopEvent: () => true })
  },

  addStorage() {
    return {
      markdown: {
        serialize: serializeCanvasMarkdown,
        parse: { setup: installMarkdownCanvas },
      },
    }
  },
})
