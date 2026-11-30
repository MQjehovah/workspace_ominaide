/**
 * Prompts used by the notes editor "AI 编辑" actions.
 *
 * The editor only sends an action key plus the selected text, so each host
 * (web / desktop plugin) has to turn that into a concrete instruction before
 * calling the backend `/chat` endpoint.
 */
export const AI_ACTION_PROMPTS: Record<string, string> = {
  rewrite: '请改写下面的文字，保持原意但更自然流畅，只返回改写后的内容。',
  polish: '请润色下面的文字，让表达更准确流畅，只返回润色后的内容。',
  fix: '请纠正下面文字中的错别字和语法错误，只返回修改后的内容。',
  summarize: '请用简洁的中文总结下面的内容，只返回总结。',
  translate: '请把下面的内容翻译成英文，只返回译文。',
  expand: '请扩写下面的内容，补充细节并保持原意，只返回扩写后的内容。',
  to_table: '请把下面的内容整理成 Markdown 表格，只返回表格。',
  continue: '请自然续写下面的内容，只返回续写部分。',
  outline: '请为下面的内容生成层级大纲，只返回大纲。',
  restructure: '请重新组织下面的内容结构，使逻辑更清晰，只返回整理后的内容。',
}

export function buildAiEditorMessage(data: any): string {
  const action = String(data?.action || '')
  const instruction = String(
    data?.instruction || data?.prompt || data?.system || AI_ACTION_PROMPTS[action] || '',
  ).trim()
  const source = String(
    data?.text || data?.content || data?.selection || data?.before || data?.context || '',
  )
  return [instruction, source].filter(Boolean).join('\n\n')
}

/** Pick the default bot id from a `/bots` response. */
export function pickDefaultBotId(data: any): number | null {
  const list = Array.isArray(data) ? data : (data?.items || data?.bots || [])
  const bot = list.find((item: any) => item?.is_default) || list[0]
  const id = Number(bot?.id)
  return Number.isFinite(id) && id > 0 ? id : null
}
