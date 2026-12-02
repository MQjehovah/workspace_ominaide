/**
 * Markdown support for the notes canvas (Excalidraw scenes).
 *
 * Stored as a fenced block so the scene survives save/reload without turning
 * the note into a giant HTML blob. The payload is URI-encoded to keep the fence
 * on a single line and avoid accidental ``` sequences inside JSON strings.
 *
 * ```omniaide-canvas
 * uri:%7B%22elements%22...
 * ```
 */

const FENCE = 'omniaide-canvas'

function decodePayload(raw: string): string {
  const content = (raw || '').trim()
  if (content.startsWith('uri:')) {
    try {
      return decodeURIComponent(content.slice(4))
    } catch {
      return ''
    }
  }
  return content
}

function canvasBlockRule(state: any, startLine: number, endLine: number, silent: boolean): boolean {
  const start = state.bMarks[startLine] + state.tShift[startLine]
  const max = state.eMarks[startLine]
  const first = state.src.slice(start, max).trim()
  if (!first.startsWith('```' + FENCE)) return false

  let nextLine = startLine + 1
  let content = ''
  let closed = false
  for (; nextLine < endLine; nextLine++) {
    const s = state.bMarks[nextLine] + state.tShift[nextLine]
    const e = state.eMarks[nextLine]
    const line = state.src.slice(s, e)
    if (line.trim() === '```') {
      closed = true
      nextLine += 1
      break
    }
    content += (content ? '\n' : '') + line
  }
  if (!closed) return false
  if (silent) return true

  const token = state.push('omniaide_canvas', 'div', 0)
  token.block = true
  token.content = content.trim()
  token.map = [startLine, nextLine]
  state.line = nextLine
  return true
}

export function installMarkdownCanvas(md: any): void {
  if (!md || md.__omniaideCanvasInstalled) return
  md.__omniaideCanvasInstalled = true
  md.block.ruler.before('fence', 'omniaide_canvas', canvasBlockRule, {
    alt: ['paragraph', 'reference', 'blockquote', 'list'],
  })
  md.renderer.rules.omniaide_canvas = (tokens: any[], idx: number) => {
    const json = decodePayload(String(tokens[idx].content || ''))
    return `<div data-canvas-json="${encodeURIComponent(json)}"></div>`
  }
}

/** Node → Markdown: fenced block with a URI-encoded scene. */
export function serializeCanvasMarkdown(state: any, node: any): void {
  const data = String(node.attrs?.data || '{"elements":[]}')
  state.write('```' + FENCE + '\nuri:' + encodeURIComponent(data) + '\n```')
  state.closeBlock(node)
}
