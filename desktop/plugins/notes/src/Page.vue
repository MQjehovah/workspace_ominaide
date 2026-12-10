<template>
  <div class="notes-page" :style="{ '--notes-sidebar-width': `${sidebarWidth}px` }">
    <div class="sidebar">
      <div class="sidebar-hd">
        <span class="sidebar-title">笔记</span>
        <button class="new-btn" title="新建笔记" @click="createNote">+</button>
      </div>
      <div class="quick-capture">
        <input
          v-model="quickText"
          class="quick-input"
          placeholder="快速记录… Enter 保存"
          @keyup.enter="quickAdd"
        />
        <button v-if="quickText" class="quick-ai" title="AI 扩写成完整笔记" @click="quickAi">✨</button>
      </div>
      <div class="notes-scroll">
        <section v-if="favoriteNotes.length" class="fav-section">
          <div class="side-section-hd">
            <span>收藏</span>
            <span class="side-section-count">{{ favoriteNotes.length }}</span>
          </div>
          <div
            v-for="note in favoriteNotes"
            :key="'fav-' + note.id"
            class="fav-item"
            :class="{ active: note.id === currentId }"
            @click="openNote(note.id)"
          >
            <span class="fav-star">★</span>
            <span class="fav-title">{{ note.title || '无标题' }}</span>
            <button class="fav-remove" title="取消收藏" @click.stop="toggleFavorite(note.id)">×</button>
          </div>
        </section>
        <div class="side-section-hd tree-hd">
          <span>全部笔记</span>
          <span class="side-section-count">{{ noteCount }}</span>
        </div>
        <div class="notes-list">
          <TreeNode
            v-for="node in tree"
            :key="node.id"
            :node="node"
            :current-id="currentId"
            :depth="0"
            :favorites="favorites"
            @select="openNote"
            @create-child="(id) => createChildNote(id)"
            @delete="deleteNode"
            @favorite="toggleFavorite"
            @move="handleMove"
          />
          <div v-if="tree.length === 0" class="tree-empty">暂无笔记</div>
        </div>
      </div>
    </div>
    <div
      class="sidebar-resizer"
      title="拖动调整侧边栏宽度，双击复位"
      @mousedown.prevent="startSidebarResize"
      @dblclick="resetSidebarWidth"
    ></div>
    <div class="editor-area" v-if="currentId">
      <div class="editor-header">
        <input v-model="title" class="title-input" placeholder="无标题" @input="markDirty" />
        <div class="header-actions">
          <span class="save-status" :class="{ dirty: saveStatus === '未保存' }">{{ saveStatus }}</span>
          <button class="save-btn" @click="openRag('ask')" title="基于笔记知识库问答">问答</button>
          <button class="save-btn" @click="openRag('search')" title="语义搜索笔记">搜索</button>
          <button class="save-btn" :disabled="!currentId" @click="exportMarkdown" title="导出为 Markdown">导出</button>
          <button class="save-btn" :disabled="!currentId" @click="openHistory" title="版本历史">历史</button>
          <button class="save-btn" :disabled="!currentId" @click="openShare" title="生成公开分享链接">分享</button>
          <button class="save-btn" :disabled="!currentId" @click="doSave">保存 (Ctrl+S)</button>
          <button class="del-btn" @click="deleteNote">删除</button>
        </div>
      </div>
      <div class="editor-host">
        <TipTapEditor ref="editorRef" :key="currentId" v-model="content" @update:model-value="markDirty" @open-note="openEmbeddedNote" />
      </div>
    </div>
    <div class="empty-area" v-else>
      <p>选择或创建一篇笔记</p>
    </div>

    <div v-if="shareOpen" class="history-overlay" @click.self="shareOpen = false">
      <div class="history-modal share-modal">
        <div class="history-hd">
          <span>分享笔记</span>
          <button class="history-close" @click="shareOpen = false">✕</button>
        </div>
        <div v-if="shareLoading" class="share-loading">加载中…</div>
        <div v-else class="share-body">
          <template v-if="shareInfo?.token">
            <p class="share-tip">任何拿到链接的人都可以只读查看这篇笔记，无需登录。</p>
            <div class="share-link-row">
              <input
                class="share-input"
                :value="shareLink"
                readonly
                @focus="($event.target as HTMLInputElement).select()"
              />
              <button class="save-btn" @click="copyShare">{{ shareCopied ? '已复制' : '复制' }}</button>
            </div>
            <div class="share-meta">
              <span v-if="shareInfo.views">{{ shareInfo.views }} 次浏览</span>
              <span v-if="shareInfo.expires_at">{{ fmtVersionTime(shareInfo.expires_at) }} 过期</span>
              <span v-else>永久有效</span>
            </div>
            <div class="share-actions">
              <button class="del-btn" @click="revokeShare">取消分享</button>
            </div>
          </template>
          <template v-else>
            <p class="share-tip">生成一个公开只读链接，任何人打开都能查看这篇笔记。</p>
            <div class="share-expiry">
              <span>有效期</span>
              <select v-model.number="shareExpiry">
                <option :value="0">永久</option>
                <option :value="7">7 天</option>
                <option :value="30">30 天</option>
              </select>
            </div>
            <button class="save-btn share-create" :disabled="shareCreating" @click="createShare">
              {{ shareCreating ? '创建中…' : '创建分享链接' }}
            </button>
          </template>
        </div>
      </div>
    </div>

    <div v-if="historyOpen" class="history-overlay" @click.self="historyOpen = false">
      <div class="history-modal">
        <div class="history-hd">
          <span>版本历史</span>
          <button class="history-close" @click="historyOpen = false">✕</button>
        </div>
        <div class="history-body">
          <div v-if="versions.length === 0" class="history-empty">暂无历史版本</div>
          <div v-for="v in versions" :key="v.id" class="history-item" :class="{ active: v.id === selectedVersion?.id }" @click="loadVersion(v)">
            <div class="history-ver">v{{ v.version }}</div>
            <div class="history-main">
              <div class="history-title">{{ v.title || '无标题' }}</div>
              <div class="history-time">{{ fmtVersionTime(v.created_at) }}</div>
            </div>
            <button class="history-restore" @click.stop="restoreVersion(v)">恢复</button>
          </div>
        </div>
        <div v-if="selectedVersion" class="history-preview">
          <div class="history-preview-hd">预览 v{{ selectedVersion.version }} <button class="history-restore" @click="restoreVersion(selectedVersion)">恢复此版本</button></div>
          <div class="history-preview-body">{{ selectedVersion.text }}</div>
        </div>
      </div>
    </div>

    <div v-if="ragOpen" class="history-overlay" @click.self="ragOpen = false">
      <div class="history-modal rag-modal">
        <div class="history-hd">
          <span>{{ ragMode === 'ask' ? '知识库问答' : '语义搜索' }}</span>
          <button class="history-close" @click="ragOpen = false">✕</button>
        </div>
        <div class="rag-body">
          <textarea
            v-if="ragMode === 'ask'"
            v-model="ragQuery"
            class="rag-input"
            rows="3"
            placeholder="问一个问题，例如：Q3 预算的结论是什么？"
            @keydown.ctrl.enter="runRag"
          />
          <input
            v-else
            v-model="ragQuery"
            class="rag-input"
            placeholder="输入关键词或自然语言描述"
            @keyup.enter="runRag"
          />
          <button class="save-btn rag-run" :disabled="ragLoading" @click="runRag">
            {{ ragLoading ? '检索中…' : (ragMode === 'ask' ? '基于我的笔记回答' : '搜索笔记') }}
          </button>
          <div v-if="ragAnswer" class="rag-answer md-body" v-html="ragAnswerHtml"></div>
          <div v-for="s in ragSources" :key="'s' + s.index" class="rag-item" @click="openSource(s.note_id)">
            <div class="rag-item-hd"><b>[{{ s.index }}] {{ s.title }}</b><span>{{ Math.round((s.score || 0) * 100) }}%</span></div>
            <div class="rag-snippet">{{ s.snippet }}</div>
          </div>
          <div v-for="r in ragResults" :key="'r' + r.note_id" class="rag-item" @click="openSource(r.note_id)">
            <div class="rag-item-hd"><b>{{ r.title }}</b><span>{{ Math.round((r.score || 0) * 100) }}%</span></div>
            <div class="rag-snippet">{{ r.snippet }}</div>
          </div>
          <div v-if="ragSearched && !ragResults.length && !ragSources.length" class="rag-empty">没有找到相关笔记</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import TipTapEditor from './TipTapEditor.vue'
import TreeNode from './TreeNode.vue'
import { normalizeStoredContent } from './normalizeNote'
import { renderMarkdown } from '../../../../frontend/src/utils/markdown'
import { pickDefaultBotId } from '../../../../frontend/src/components/editor/utils/aiPrompts'

const tree = ref<any[]>([])
const currentId = ref<number | null>(null)
const title = ref('')
const content = ref('')
const editorRef = ref<any>(null)
const saveStatus = ref('')
let hideSaveTimer: any = null
let suppressDirty = false
const historyOpen = ref(false)

// ---- Share links (same backend as web/mobile) ----
const shareOpen = ref(false)
const shareLoading = ref(false)
const shareCreating = ref(false)
const shareExpiry = ref(0)
const shareInfo = ref<any>(null)
const shareLink = ref('')
const shareCopied = ref(false)
let shareCopiedTimer: any = null

async function getServerBase(): Promise<string> {
  try {
    const base = await window.mqbox?.config?.get('serverUrl')
    return String(base || 'https://mqgeek.com/ominaide').replace(/\/$/, '')
  } catch {
    return 'https://mqgeek.com/ominaide'
  }
}

async function loadShare(): Promise<void> {
  if (!currentId.value) return
  shareLoading.value = true
  try {
    const res = await window.mqbox?.api.get(`/plugins/notes/${currentId.value}/share`) || {}
    shareInfo.value = res.shared ? res : null
    if (res.token) shareLink.value = `${await getServerBase()}/share/${res.token}`
    else shareLink.value = ''
  } catch {
    shareInfo.value = null
  } finally {
    shareLoading.value = false
  }
}

async function openShare(): Promise<void> {
  if (!currentId.value) return
  shareOpen.value = true
  shareExpiry.value = 0
  shareCopied.value = false
  await loadShare()
}

async function createShare(): Promise<void> {
  if (!currentId.value) return
  shareCreating.value = true
  try {
    const res = await window.mqbox?.api.post(`/plugins/notes/${currentId.value}/share`, {
      expires_days: shareExpiry.value || null,
    }) || {}
    shareInfo.value = { shared: true, ...res }
    shareLink.value = `${await getServerBase()}/share/${res.token}`
    shareCopied.value = false
  } catch (e) {
    console.error('[notes] share failed:', e)
  } finally {
    shareCreating.value = false
  }
}

async function copyShare(): Promise<void> {
  if (!shareLink.value) return
  try {
    await navigator.clipboard.writeText(shareLink.value)
  } catch {
    const el = document.createElement('textarea')
    el.value = shareLink.value
    document.body.appendChild(el)
    el.select()
    try { document.execCommand('copy') } catch { /* ignore */ }
    document.body.removeChild(el)
  }
  shareCopied.value = true
  if (shareCopiedTimer) clearTimeout(shareCopiedTimer)
  shareCopiedTimer = setTimeout(() => { shareCopied.value = false }, 1600)
}

async function revokeShare(): Promise<void> {
  if (!currentId.value) return
  if (!confirm('取消分享后，原链接会立即失效。')) return
  try {
    await window.mqbox?.api.delete(`/plugins/notes/${currentId.value}/share`)
    shareInfo.value = null
    shareLink.value = ''
  } catch (e) {
    console.error('[notes] revoke share failed:', e)
  }
}

// ---- Sidebar width (draggable) + favorites ----
const SIDEBAR_WIDTH_KEY = 'notes_sidebar_width'
const FAVORITES_KEY = 'notes_favorites'

function clampSidebarWidth(width: number): number {
  return Math.min(520, Math.max(180, Math.round(width) || 240))
}

const sidebarWidth = ref(clampSidebarWidth(Number(localStorage.getItem(SIDEBAR_WIDTH_KEY)) || 240))
let resizingSidebar = false

function startSidebarResize(event: MouseEvent): void {
  if (resizingSidebar) return
  resizingSidebar = true
  const startX = event.clientX
  const startWidth = sidebarWidth.value
  const onMove = (moveEvent: MouseEvent) => {
    sidebarWidth.value = clampSidebarWidth(startWidth + moveEvent.clientX - startX)
  }
  const onUp = () => {
    resizingSidebar = false
    document.removeEventListener('mousemove', onMove)
    document.removeEventListener('mouseup', onUp)
    document.body.style.cursor = ''
    document.body.style.userSelect = ''
    try { localStorage.setItem(SIDEBAR_WIDTH_KEY, String(sidebarWidth.value)) } catch { /* ignore */ }
  }
  document.body.style.cursor = 'col-resize'
  document.body.style.userSelect = 'none'
  document.addEventListener('mousemove', onMove)
  document.addEventListener('mouseup', onUp)
}

function resetSidebarWidth(): void {
  sidebarWidth.value = 240
  try { localStorage.setItem(SIDEBAR_WIDTH_KEY, '240') } catch { /* ignore */ }
}

const favorites = ref<number[]>([])

async function loadFavorites(): Promise<void> {
  try {
    const res = await window.mqbox?.api.get('/plugins/notes/favorites') || {}
    favorites.value = (res.ids || []).map(Number).filter((n: number) => Number.isFinite(n) && n > 0)
  } catch {
    favorites.value = []
  }
}

/** Move favorites saved by an earlier local-only build to the server once. */
async function migrateLocalFavorites(): Promise<void> {
  let ids: number[] = []
  try {
    const raw = localStorage.getItem(FAVORITES_KEY)
    if (!raw) return
    const parsed = JSON.parse(raw)
    ids = Array.isArray(parsed) ? parsed.map(Number).filter(n => Number.isFinite(n) && n > 0) : []
    localStorage.removeItem(FAVORITES_KEY)
  } catch {
    return
  }
  for (const id of ids) {
    try { await window.mqbox?.api.post(`/plugins/notes/${id}/favorite`, { favorite: true }) } catch { /* ignore stale ids */ }
  }
}

async function toggleFavorite(id: number): Promise<void> {
  const next = !favorites.value.includes(id)
  const set = new Set(favorites.value)
  if (next) set.add(id)
  else set.delete(id)
  favorites.value = [...set]
  try {
    await window.mqbox?.api.post(`/plugins/notes/${id}/favorite`, { favorite: next })
  } catch (e) {
    const revert = new Set(favorites.value)
    if (next) revert.delete(id)
    else revert.add(id)
    favorites.value = [...revert]
    console.error('[notes] favorite toggle failed:', e)
  }
}

const favoriteNotes = computed(() => {
  const notes = flattenTree(tree.value).filter((n: any) => !n.is_folder)
  const byId = new Map<number, any>(notes.map((n: any) => [n.id, n]))
  return favorites.value.map(id => byId.get(id)).filter(Boolean)
})

const noteCount = computed(() => flattenTree(tree.value).filter((n: any) => !n.is_folder).length)
const versions = ref<any[]>([])
const selectedVersion = ref<any>(null)

// ---- Notes RAG (hybrid search + cited Q&A) ----
const ragOpen = ref(false)
const ragMode = ref<'ask' | 'search'>('ask')
const ragQuery = ref('')
const ragLoading = ref(false)
const ragAnswer = ref('')
const ragAnswerHtml = computed(() => renderMarkdown(ragAnswer.value))
const ragSources = ref<any[]>([])
const ragResults = ref<any[]>([])
const ragSearched = ref(false)

function openRag(mode: 'ask' | 'search') {
  ragMode.value = mode
  ragOpen.value = true
  ragAnswer.value = ''
  ragSources.value = []
  ragResults.value = []
  ragSearched.value = false
}

async function runRag() {
  const q = ragQuery.value.trim()
  if (!q || ragLoading.value) return
  ragLoading.value = true
  ragAnswer.value = ''
  ragSources.value = []
  ragResults.value = []
  ragSearched.value = false
  try {
    if (ragMode.value === 'ask') {
      const res = await window.mqbox?.api.post('/plugins/notes/rag/ask', { question: q }) || {}
      ragAnswer.value = res.answer || ''
      ragSources.value = res.sources || []
    } else {
      const res = await window.mqbox?.api.post('/plugins/notes/rag/search', { q }) || {}
      ragResults.value = res.results || []
      ragSearched.value = true
    }
  } catch (e) {
    console.error('[notes] RAG failed:', e)
    ragAnswer.value = '检索失败，请稍后再试。'
  } finally {
    ragLoading.value = false
  }
}

function openSource(noteId: number) {
  if (!noteId) return
  ragOpen.value = false
  openNote(noteId)
}

function fmtVersionTime(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

async function openHistory() {
  if (!currentId.value) return
  historyOpen.value = true
  selectedVersion.value = null
  try {
    const res = await window.mqbox?.api.get(`/plugins/notes/${currentId.value}/versions`) || { versions: [] }
    versions.value = res.versions || []
  } catch (e) {
    console.error('[notes] load versions failed:', e)
    versions.value = []
  }
}

async function loadVersion(v: any) {
  if (!currentId.value) return
  try {
    const res = await window.mqbox?.api.get(`/plugins/notes/${currentId.value}/versions/${v.id}`) || {}
    selectedVersion.value = { ...res, version: v.version, text: res.content || '' }
  } catch (e) {
    console.error('[notes] load version failed:', e)
  }
}

async function restoreVersion(v: any) {
  if (!currentId.value || !confirm(`确定恢复到 v${v.version}?当前内容会先保存为历史版本。`)) return
  try {
    const res = await window.mqbox?.api.post(`/plugins/notes/${currentId.value}/versions/${v.id}/restore`, {})
    if (res?.content !== undefined) {
      title.value = res.title || ''
      content.value = normalizeStoredContent(res.content)
      historyOpen.value = false
      showSaved()
    }
  } catch (e) {
    console.error('[notes] restore version failed:', e)
  }
}

function showSaved() {
  saveStatus.value = '已保存'
  if (hideSaveTimer) clearTimeout(hideSaveTimer)
  hideSaveTimer = setTimeout(() => { saveStatus.value = '' }, 2000)
}

async function doSave() {
  if (!currentId.value) return
  const mq = (window as any).mqbox
  if (!mq?.api) {
    console.error('[notes] mqbox.api unavailable')
    saveStatus.value = '保存失败: API 不可用'
    return
  }
  // Shared editor uses Markdown as the canonical format.
  const toSave = content.value
  try {
    const res = await mq.api.put(`/plugins/notes/${currentId.value}`, { title: title.value, content: toSave })
    console.log('[notes] save OK, resp:', res?.id || res)
    showSaved()
    await loadTree()
  } catch (e) {
    console.error('[notes] save failed:', e)
    saveStatus.value = '保存失败: ' + ((e as any)?.message || String(e))
  }
}

function exportMarkdown() {
  if (!editorRef.value?.getMarkdown) return
  const md = editorRef.value.getMarkdown()
  if (!md) { saveStatus.value = '内容为空'; return }
  const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = (title.value || '笔记') + '.md'
  a.click()
  URL.revokeObjectURL(url)
  showSaved()
}

function scheduleSave() {
  // kept for compat: just marks dirty, manual save via button / Ctrl+S
  markDirty()
}

function markDirty() {
  if (suppressDirty) return
  saveStatus.value = '未保存'
}

function handleKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key === 's') {
    e.preventDefault()
    doSave()
  }
}

async function loadTree() {
  try {
    const res = await window.mqbox?.api.get('/plugins/notes/tree') || []
    tree.value = Array.isArray(res) ? res : []
  } catch { tree.value = [] }
}

async function createNote() {
  try {
    const res = await window.mqbox?.api.post('/plugins/notes', {
      title: '无标题', content: '',
    })
    if (res?.id) {
      suppressDirty = true
      currentId.value = res.id
      title.value = ''; content.value = ''
      saveStatus.value = ''
      setTimeout(() => { suppressDirty = false }, 300)
    }
    await loadTree()
  } catch {}
}

// ---- Quick capture (merged from quick-notes) ----
const quickText = ref('')
const quickLoading = ref(false)

async function quickAdd() {
  const text = quickText.value.trim()
  if (!text || quickLoading.value) return
  quickLoading.value = true
  try {
    const res = await window.mqbox?.api.post('/plugins/notes', { title: text, content: '' })
    if (res?.id) {
      await openNote(res.id)
      quickText.value = ''
    }
    await loadTree()
  } catch (e) {
    console.error('[notes] quick add failed:', e)
  }
  quickLoading.value = false
}

async function quickAi() {
  const text = quickText.value.trim()
  if (!text || quickLoading.value) return
  quickLoading.value = true
  try {
    let botId: number | null = null
    try {
      botId = pickDefaultBotId(await window.mqbox?.api.get('/bots') || [])
    } catch { botId = null }
    const chat = await window.mqbox?.api.post('/chat', {
      message: `请把下面这条灵感/想法扩写成一篇有条理、内容充实的笔记（用中文，Markdown 格式，包含小标题）。\n\n灵感：${text}`,
      ...(botId ? { bot_id: botId } : {}),
    })
    const content = chat?.reply || text
    const res = await window.mqbox?.api.post('/plugins/notes', { title: text.slice(0, 30), content })
    if (res?.id) {
      await openNote(res.id)
      quickText.value = ''
    }
    await loadTree()
  } catch (e) {
    console.error('[notes] AI expand failed:', e)
    // Fallback: save as plain note
    await quickAdd()
  }
  quickLoading.value = false
}

async function createChildNote(parentId: number) {
  try {
    const res = await window.mqbox?.api.post('/plugins/notes', {
      title: '无标题', content: '', parent_id: parentId,
    })
    console.log('createChild response:', res)
    await loadTree()
  } catch (e) { console.error('createChild error:', e) }
}

async function openNote(id: number) {
  const allNotes = flattenTree(tree.value)
  const note = allNotes.find((n: any) => n.id === id)
  if (note?.is_folder) return
  suppressDirty = true
  currentId.value = id
  try {
    const res = await window.mqbox?.api.get(`/plugins/notes/${id}`) || {}
    title.value = res.title || ''
    content.value = normalizeStoredContent(res.content)
    saveStatus.value = ''
  } catch (e) {
    console.error('[notes] open note failed:', e)
    saveStatus.value = '加载失败'
  } finally {
    // allow dirty marking again after the editor finished applying content
    setTimeout(() => { suppressDirty = false }, 300)
  }
}

function flattenTree(nodes: any[]): any[] {
  const result: any[] = []
  for (const n of nodes) {
    result.push(n)
    if (n.children?.length) result.push(...flattenTree(n.children))
  }
  return result
}

function openEmbeddedNote(id: number) {
  const all = flattenTree(tree.value)
  const note = all.find((n: any) => n.id === id)
  if (note) {
    openNote(id)
  } else {
    // note not in tree (folder or missing) — still try to open
    openNote(id)
  }
}

function findNodePath(nodes: any[], id: number): any[] {
  for (const n of nodes) {
    if (n.id === id) return [n]
    if (n.children?.length) {
      const path = findNodePath(n.children, id)
      if (path.length) return [n, ...path]
    }
  }
  return []
}

async function handleMove(sourceId: number, targetId: number, position: 'before' | 'after' | 'inside') {
  if (sourceId === targetId) return
  const all = flattenTree(tree.value)
  const target = all.find((n: any) => n.id === targetId)
  const source = all.find((n: any) => n.id === sourceId)
  if (!target || !source) return

  const descendants = flattenTree([source]).map((n: any) => n.id)
  if (descendants.includes(targetId)) return

  let parentId: number | null
  let sortOrder: number
  if (position === 'inside') {
    parentId = target.id
    sortOrder = (target.children || []).filter((n: any) => n.id !== sourceId).length
  } else {
    parentId = target.parent_id ?? null
    const siblings = all
      .filter((n: any) => (n.parent_id ?? null) === parentId && n.id !== sourceId)
      .sort((a: any, b: any) => (a.sort_order ?? 0) - (b.sort_order ?? 0) || a.id - b.id)
    const idx = siblings.findIndex((n: any) => n.id === targetId)
    sortOrder = (idx >= 0 ? idx : 0) + (position === 'after' ? 1 : 0)
  }

  if (source.is_folder && parentId !== null) {
    console.warn('folders cannot be nested')
    return
  }

  try {
    await window.mqbox?.api.post(`/plugins/notes/${sourceId}/move`, { parent_id: parentId, sort_order: sortOrder })
    await loadTree()
  } catch (e) {
    console.error('move failed', e)
  }
}

function findSiblings(nodes: any[], parentId: number | null): any[] | null {
  if (parentId === null) return tree.value
  for (const n of nodes) {
    if (n.id === parentId) return n.children || []
    if (n.children?.length) {
      const found = findSiblings(n.children, parentId)
      if (found !== null) return found
    }
  }
  return null
}

window.addEventListener('beforeunload', () => {
  if (currentId.value && saveStatus.value === '未保存') {
    // Do not auto-save; rely on manual save. (Auto-save was causing lost content.)
  }
})

async function deleteNote() {
  if (!currentId.value || !confirm('确定删除？')) return
  try {
    await window.mqbox?.api.delete(`/plugins/notes/${currentId.value}`)
    currentId.value = null; title.value = ''; content.value = ''
    await loadTree()
  } catch {}
}

async function deleteNode(id: number) {
  if (!confirm('确定删除？')) return
  try {
    await window.mqbox?.api.delete(`/plugins/notes/${id}`)
    if (currentId.value === id) { currentId.value = null; title.value = ''; content.value = '' }
    await loadTree()
  } catch {}
}

onMounted(async () => {
  await loadTree()
  await migrateLocalFavorites()
  await loadFavorites()
  // Support `?id=123` / `?noteId=123` from the panel, search results and deep links.
  const params = new URLSearchParams(window.location.search)
  const requestedId = Number(params.get('id') || params.get('noteId') || 0)
  if (Number.isFinite(requestedId) && requestedId > 0) {
    await openNote(requestedId)
  }
  window.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<style scoped>
.notes-page { --notes-sidebar-width: 240px; display:flex; height:100vh; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; }
.sidebar { width:var(--notes-sidebar-width, 240px); min-width:180px; max-width:520px; border-right:1px solid #e8e8e8; display:flex; flex-direction:column; flex-shrink:0; overflow:hidden; }
.sidebar-hd { display:flex; justify-content:space-between; align-items:center; padding:12px 16px; border-bottom:1px solid #e8e8e8; }
.new-btn { width:28px; height:28px; border-radius:6px; border:1px solid #e0e0e0; background:#fff; cursor:pointer; font-size:14px; display:flex; align-items:center; justify-content:center; }
.new-btn:hover { background:#f5f5f5; }
.quick-capture { display:flex; align-items:center; gap:6px; padding:8px 12px; }
.quick-input { flex:1; min-width:0; padding:6px 10px; border:1px solid #e0e0e0; border-radius:6px; font-size:12px; outline:none; }
.quick-input:focus { border-color:#6366f1; }
.quick-ai { flex-shrink:0; width:26px; height:26px; border:none; border-radius:6px; background:linear-gradient(135deg,#6366f1,#a855f7); color:#fff; cursor:pointer; font-size:13px; display:flex; align-items:center; justify-content:center; }
.quick-ai:hover { filter:brightness(1.1); }
.notes-scroll { flex:1; min-height:0; overflow-y:auto; padding: 4px 0 12px; }
.notes-list { overflow:visible; }
.side-section-hd { display:flex; align-items:center; justify-content:space-between; padding:6px 16px 5px; font-size:11px; font-weight:600; color:#8a94a6; letter-spacing:.02em; }
.side-section-count { color:#b6bfcc; font-weight:500; }
.tree-hd { margin-top:4px; }
.fav-section { padding-bottom:2px; }
.fav-item { display:flex; align-items:center; gap:6px; margin:0 8px; padding:5px 8px; border-radius:6px; font-size:13px; color:#374151; cursor:pointer; }
.fav-item:hover { background:#f5f7fa; }
.fav-item.active { background:#e8f1fd; color:#1a73d1; font-weight:500; }
.fav-star { flex-shrink:0; font-size:11px; color:#f5a623; }
.fav-title { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.fav-remove { display:none; border:none; background:transparent; color:#9aa4b2; cursor:pointer; font-size:13px; line-height:1; padding:0 2px; }
.fav-item:hover .fav-remove { display:block; }
.tree-empty { padding:16px; color:#9aa4b2; font-size:12px; }
.sidebar-resizer { flex:0 0 5px; width:5px; margin-left:-3px; cursor:col-resize; position:relative; z-index:6; }
.sidebar-resizer::after { content:''; position:absolute; top:0; bottom:0; left:2px; width:1px; background:transparent; transition:background .12s; }
.sidebar-resizer:hover::after { background:#9db4d6; }

.editor-area { flex:1; display:flex; flex-direction:column; padding:12px 20px; min-width:0; }
.editor-header { display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; gap:12px; }
.editor-host { flex:1; min-height:0; display:flex; flex-direction:column; }
.editor-host :deep(.tiptap-editor) { flex:1 1 auto; min-height:0; height:auto; }
.title-input { flex:1; font-size:22px; font-weight:700; border:none; outline:none; padding:4px 0; }
.header-actions { display:flex; align-items:center; gap:8px; flex-shrink:0; }
.save-status { font-size:11px; color:#67c23a; transition:opacity 0.3s; }
.save-status.dirty { color:#e6a23c; }
.save-btn { padding:4px 12px; border-radius:6px; border:1px solid #409eff; background:#ecf5ff; color:#409eff; cursor:pointer; font-size:12px; }
.save-btn:hover { background:#d9ecff; }
.del-btn { padding:4px 12px; border-radius:6px; border:1px solid #f56c6c; background:#fff; color:#f56c6c; cursor:pointer; font-size:12px; }
.del-btn:hover { background:#fef0f0; }
.history-overlay { position:fixed; inset:0; background:rgba(0,0,0,0.35); z-index:100; display:flex; align-items:center; justify-content:center; }
.share-modal { width:480px; }
.share-body { padding:16px; display:flex; flex-direction:column; gap:10px; }
.share-tip { margin:0; font-size:12.5px; color:#64748b; line-height:1.7; }
.share-link-row { display:flex; gap:8px; }
.share-input { flex:1; min-width:0; padding:7px 9px; border:1px solid #e2e8f0; border-radius:6px; font-size:12px; }
.share-meta { display:flex; gap:10px; font-size:11px; color:#94a3b8; }
.share-actions { display:flex; justify-content:flex-end; }
.share-expiry { display:flex; align-items:center; gap:10px; font-size:12px; color:#64748b; }
.share-expiry select { padding:5px 8px; border:1px solid #e2e8f0; border-radius:6px; font-size:12px; }
.share-create { width:100%; }
.share-loading { padding:30px; text-align:center; color:#94a3b8; font-size:12px; }
.history-modal { width:560px; max-width:90vw; max-height:80vh; background:#fff; border-radius:12px; display:flex; flex-direction:column; overflow:hidden; box-shadow:0 12px 40px rgba(0,0,0,0.2); }
.history-hd { display:flex; justify-content:space-between; align-items:center; padding:12px 16px; border-bottom:1px solid #e5e7eb; font-weight:600; }
.history-close { border:none; background:transparent; cursor:pointer; font-size:16px; color:#9ca3af; }
.history-body { flex:1; overflow-y:auto; padding:8px; min-height:120px; }
.history-empty { text-align:center; color:#9ca3af; padding:30px; font-size:13px; }
.history-item { display:flex; align-items:center; gap:10px; padding:8px 10px; border-radius:8px; cursor:pointer; }
.history-item:hover { background:#f3f4f6; }
.history-item.active { background:#e0f2fe; }
.history-ver { font-size:11px; font-weight:700; color:#3b82f6; background:#eff6ff; border-radius:6px; padding:2px 6px; flex-shrink:0; }
.history-main { flex:1; min-width:0; }
.history-title { font-size:13px; color:#374151; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.history-time { font-size:11px; color:#9ca3af; margin-top:2px; }
.history-restore { padding:4px 10px; border:1px solid #3b82f6; background:#eff6ff; color:#3b82f6; border-radius:6px; font-size:12px; cursor:pointer; flex-shrink:0; }
.history-restore:hover { background:#dbeafe; }
.history-preview { border-top:1px solid #e5e7eb; max-height:240px; display:flex; flex-direction:column; }
.history-preview-hd { display:flex; justify-content:space-between; align-items:center; padding:8px 16px; font-size:12px; color:#6b7280; }
.history-preview-body { flex:1; overflow-y:auto; padding:8px 16px 16px; font-size:13px; color:#374151; white-space:pre-wrap; word-break:break-word; }
.rag-modal { width:600px; }
.rag-body { flex:1; overflow-y:auto; padding:14px 16px 18px; display:flex; flex-direction:column; gap:10px; }
.rag-input { width:100%; box-sizing:border-box; padding:8px 10px; border:1px solid #e0e0e0; border-radius:8px; font-size:13px; outline:none; resize:vertical; font-family:inherit; }
.rag-input:focus { border-color:#6366f1; }
.rag-run { align-self:flex-end; }
.rag-answer { line-height:1.72; font-size:13px; color:#374151; background:#f5f7fa; border-radius:8px; padding:10px 12px; word-break:break-word; }
.rag-answer :deep(p) { margin:0 0 8px; }
.rag-answer :deep(p:last-child) { margin-bottom:0; }
.rag-answer :deep(h1), .rag-answer :deep(h2), .rag-answer :deep(h3), .rag-answer :deep(h4) { margin:10px 0 6px; font-weight:650; line-height:1.4; }
.rag-answer :deep(ul), .rag-answer :deep(ol) { margin:6px 0; padding-left:20px; }
.rag-answer :deep(code) { font-family:'SFMono-Regular', Consolas, monospace; font-size:12px; background:#e8ecf5; color:#4338ca; padding:1px 5px; border-radius:4px; }
.rag-answer :deep(pre) { margin:8px 0; padding:9px 11px; border-radius:8px; background:#0f172a; color:#e2e8f0; overflow-x:auto; font-size:12px; }
.rag-answer :deep(pre code) { background:transparent; color:inherit; padding:0; }
.rag-answer :deep(.md-math-block) { margin:8px 0; overflow-x:auto; overflow-y:hidden; }
.rag-answer :deep(.katex-display) { margin:6px 0; }
.rag-item { border:1px solid #e5e7eb; border-radius:8px; padding:10px 12px; cursor:pointer; transition:border-color .15s, background .15s; }
.rag-item:hover { border-color:#6366f1; background:#f5f3ff; }
.rag-item-hd { display:flex; justify-content:space-between; gap:8px; font-size:13px; color:#374151; }
.rag-item-hd span { color:#9ca3af; font-size:11px; flex-shrink:0; }
.rag-snippet { margin-top:6px; font-size:12px; color:#6b7280; line-height:1.6; }
.rag-empty { text-align:center; color:#9ca3af; font-size:13px; padding:20px; }
.empty-area { flex:1; display:flex; align-items:center; justify-content:center; color:#ccc; font-size:14px; }
</style>

<style>
/* Notes window scrollbars: thin, rounded, no chunky default track. */
.notes-page ::-webkit-scrollbar { width: 10px; height: 10px; }
.notes-page ::-webkit-scrollbar-track { background: transparent; }
.notes-page ::-webkit-scrollbar-thumb {
  background: #d4dae4;
  border-radius: 999px;
  border: 3px solid transparent;
  background-clip: content-box;
}
.notes-page ::-webkit-scrollbar-thumb:hover { background: #b7c0cf; background-clip: content-box; }
.notes-page ::-webkit-scrollbar-corner { background: transparent; }
</style>
