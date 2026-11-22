<template>
  <div class="page-wrapper vibe-page" :class="{ mobile: isMobile }" :style="pageStyle">
    <div v-if="isMobile" class="mobile-topbar">
      <template v-if="!selected">
        <div class="mt-title">
          VibeCoding <span class="mt-count">{{ filteredSessions.length }}</span>
        </div>
        <div class="mt-right">
          <el-select
            v-model="selectedMachine"
            clearable
            placeholder="全部设备"
            size="small"
            class="mt-machine"
            @change="onMachineChange"
          >
            <el-option
              v-for="m in machines"
              :key="m.machine_id"
              :value="m.machine_id"
              :label="`${m.name || m.machine_id}${m.online ? '' : ' · 离线'}`"
            />
          </el-select>
          <el-button text :icon="Refresh" :loading="loadingSessions" @click="refreshAll" />
          <el-button
            circle
            size="small"
            type="primary"
            :icon="Plus"
            :disabled="!selectedMachine"
            @click="openCreate"
          />
        </div>
      </template>
      <template v-else>
        <el-button text :icon="ArrowLeft" class="mt-back" @click="backToList" />
        <div class="mt-session">
          <div class="mt-session-title">{{ selected.title || '未命名会话' }}</div>
          <div class="mt-session-sub">
            <span class="status-dot" :class="{ running, online: connected }"></span>
            <span class="mt-status">{{ running ? '运行中' : (connected ? '已连接' : '连接中…') }}</span>
            <span class="meta-sep">·</span>
            <span class="mt-agent">{{ selected.agent || 'OpenCode' }}</span>
            <span class="meta-sep">·</span>
            <span class="mt-machine">{{ selected.machine_name || selected.machine_id }}</span>
            <template v-if="selected.project">
              <span class="meta-sep">·</span>
              <span class="mt-path">{{ selected.project }}</span>
            </template>
          </div>
        </div>
        <el-dropdown trigger="click" @command="onMobileAction">
          <el-button text :icon="MoreFilled" />
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="refresh">刷新</el-dropdown-item>
              <el-dropdown-item v-if="running" command="stop">停止执行</el-dropdown-item>
              <el-dropdown-item v-if="selected.project" command="copy">复制目录</el-dropdown-item>
              <el-dropdown-item command="delete" divided>删除会话</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </template>
    </div>

    <div v-if="!isMobile" class="page-header vibe-header">
      <div class="header-left">
        <div>
          <h2>VibeCoding</h2>
          <div class="sub">
            连接桌面端的 OpenCode，查看会话、实时输出并继续对话。
            <span v-if="selectedMachineName"> · {{ selectedMachineName }}</span>
          </div>
        </div>
      </div>
      <div class="header-actions">
        <el-select
          v-model="selectedMachine"
          clearable
          placeholder="全部设备"
          :style="isMobile ? 'flex:1;width:auto' : 'width:180px'"
          @change="onMachineChange"
        >
          <el-option
            v-for="m in machines"
            :key="m.machine_id"
            :value="m.machine_id"
            :label="`${m.name || m.machine_id}${m.online ? '' : ' · 离线'}`"
          >
            <span>{{ m.name || m.machine_id }}</span>
            <span class="machine-state" :class="{ online: m.online }">
              {{ m.online ? '在线' : '离线' }}
            </span>
          </el-option>
        </el-select>
        <el-button :icon="Refresh" :loading="loadingSessions" @click="refreshAll">刷新</el-button>
        <el-button type="primary" :icon="Plus" :disabled="!selectedMachine" @click="openCreate">
          新建会话
        </el-button>
      </div>
    </div>

    <el-alert
      v-if="error"
      :title="error"
      type="error"
      show-icon
      :closable="false"
      class="vibe-alert"
    />

    <div class="vibe-layout" :class="{ mobile: isMobile }">
      <aside v-if="!isMobile || !selected" class="vibe-side">
        <div class="side-head">
          <span>会话</span>
          <span class="side-count">{{ filteredSessions.length }}</span>
        </div>
        <div class="side-search">
          <el-input
            v-model="searchText"
            placeholder="搜索会话 / 项目"
            :prefix-icon="Search"
            clearable
            size="small"
          />
        </div>
        <div v-if="loadingSessions && !sessions.length" class="side-empty">
          <el-icon class="is-loading"><Loading /></el-icon> 正在读取…
        </div>
        <div v-else-if="!filteredSessions.length" class="side-empty">
          没有会话。先启动桌面端并打开 OpenCode。
        </div>
        <div
          v-for="item in filteredSessions"
          :key="keyOf(item)"
          class="session-item"
          :class="{ active: isSelected(item) }"
          @click="openSession(item)"
        >
          <div class="session-title">
            <span class="dot" :class="{ running: item.running }"></span>
            {{ item.title || '未命名会话' }}
          </div>
          <div class="session-project ellipsis" v-if="item.project">{{ item.project }}</div>
          <div class="session-meta">
            <span class="machine-chip" :title="item.machine_name || item.machine_id">
              <el-icon><Monitor /></el-icon>
              <span class="ellipsis">{{ item.machine_name || item.machine_id }}</span>
            </span>
            <span v-if="item.agent" class="agent-badge">{{ item.agent }}</span>
            <span class="meta-spacer"></span>
            <span v-if="item.running" class="running-tag">运行中</span>
            <span v-else-if="item.machine_online === false" class="offline-tag">离线</span>
            <span v-else-if="item.updated" class="updated">{{ formatTime(item.updated) }}</span>
          </div>
        </div>
      </aside>

      <main v-if="!isMobile || selected" class="vibe-main">
        <div v-if="!selected" class="main-empty">
          <el-icon><VideoCamera /></el-icon>
          <div>选择左侧会话，或新建一个 OpenCode 会话</div>
        </div>

        <template v-else>
          <div v-if="!isMobile" class="session-head">
            <div class="head-info">
              <div class="head-title">{{ selected.title || '未命名会话' }}</div>
              <div class="head-sub">
                <el-tag v-if="running" type="warning" effect="light" size="small">运行中</el-tag>
                <el-tag v-else-if="connected" type="success" effect="light" size="small">已连接</el-tag>
                <el-tag v-else type="info" effect="light" size="small">连接中…</el-tag>
                <span class="head-agent">{{ selected.agent || 'OpenCode' }}</span>
                <span class="meta-sep">·</span>
                <span class="machine-chip">
                  <el-icon><Monitor /></el-icon>
                  <span class="ellipsis">{{ selected.machine_name || selected.machine_id }}</span>
                </span>
                <span class="meta-sep">·</span>
                <span class="head-project" :title="selected.project || '未知目录'">
                  {{ selected.project || '未知目录' }}
                </span>
                <el-button
                  v-if="selected.project"
                  text
                  size="small"
                  :icon="CopyDocument"
                  class="copy-btn"
                  @click="copyProject"
                >
                  复制目录
                </el-button>
              </div>
            </div>
            <div class="head-actions">
              <el-button v-if="running" type="danger" plain :icon="CircleClose" @click="stopSession">
                停止
              </el-button>
              <el-button :icon="Delete" @click="deleteSession">删除</el-button>
            </div>
          </div>

          <div class="messages-wrap">
            <div
              ref="messagesEl"
              class="messages"
              @scroll="onMessagesScroll"
            >
              <div v-if="loadingDetail && !messages.length" class="main-empty">
                <el-icon class="is-loading"><Loading /></el-icon> 读取历史…
              </div>
              <div v-else-if="!messages.length && !running" class="main-empty">
                暂无消息，在下方输入指令开始。
              </div>
              <div
                v-for="(message, index) in messages"
                :key="message.id || index"
                class="msg"
                :class="message.role === 'user' ? 'is-user' : 'is-assistant'"
              >
                <div v-if="message.role !== 'user'" class="msg-avatar">AI</div>
                <div class="msg-content">
                  <div class="msg-role">
                    {{ message.role === 'user' ? '你' : (message.agent || 'OpenCode') }}
                    <span v-if="message.model" class="msg-model">{{ message.model }}</span>
                  </div>
                  <div class="msg-bubble">
                    <template v-for="(part, partIndex) in message.parts || []" :key="partIndex">
                      <div
                        v-if="part.type === 'text'"
                        class="md-body"
                        v-html="renderMarkdown(part.text)"
                      ></div>
                      <details v-else-if="part.type === 'reasoning'" class="reasoning">
                        <summary>思考过程</summary>
                        <div
                          class="reasoning-body md-body"
                          v-html="renderMarkdown(part.text)"
                        ></div>
                      </details>
                      <div v-else-if="part.type === 'tool'" class="tool-call" :class="part.status">
                        <span class="tool-icon">⚙</span>
                        <span class="tool-name">{{ part.name || 'tool' }}</span>
                        <span v-if="part.status" class="tool-status">{{ part.status }}</span>
                        <button
                          v-if="part.input && Object.keys(part.input).length"
                          class="link-btn"
                          @click="showToolInput(part)"
                        >
                          参数
                        </button>
                      </div>
                      <div v-else-if="part.type === 'file'" class="tool-call">
                        <span class="tool-icon">📄</span>
                        <span class="tool-name">{{ part.name || '文件' }}</span>
                      </div>
                    </template>
                  </div>
                </div>
              </div>
              <div v-if="running" class="typing">
                <span class="typing-dots"><i></i><i></i><i></i></span>
                OpenCode 正在执行
              </div>
            </div>
            <button v-if="showJump" class="jump-btn" @click="scrollToBottom">
              ↓ 最新
            </button>
          </div>

          <div v-if="permission" class="interaction-card permission-card">
            <div class="card-title">需要确认</div>
            <div class="card-desc">{{ permission.action || 'OpenCode 请求执行一个操作' }}</div>
            <div v-if="permission.message" class="card-note">{{ permission.message }}</div>
            <pre v-if="permission.resources && permission.resources.length" class="card-resources">{{
              permission.resources.join('\n')
            }}</pre>
            <div class="card-actions">
              <el-button type="primary" @click="replyPermission('once')">允许一次</el-button>
              <el-button @click="replyPermission('always')">总是允许</el-button>
              <el-button type="danger" plain @click="replyPermission('reject')">拒绝</el-button>
            </div>
          </div>

          <div v-if="form" class="interaction-card form-card">
            <div class="card-title">{{ form.title || '需要你的选择' }}</div>
            <div v-for="field in form.fields || []" :key="field.key" class="form-field">
              <label>
                {{ field.title || field.label || field.key }}
                <span v-if="field.required" class="required">*</span>
              </label>
              <el-input
                v-if="!field.type || ['string', 'text'].includes(field.type)"
                v-model="formValues[field.key]"
                :placeholder="field.placeholder || ''"
              />
              <el-input
                v-else-if="field.type === 'number' || field.type === 'integer'"
                v-model="formValues[field.key]"
                type="number"
              />
              <el-select
                v-else-if="field.type === 'select' || field.type === 'multiselect'"
                v-model="formValues[field.key]"
                :multiple="field.type === 'multiselect'"
                style="width: 100%"
              >
                <el-option
                  v-for="option in field.options || []"
                  :key="optionValue(option)"
                  :value="optionValue(option)"
                  :label="optionLabel(option)"
                />
              </el-select>
              <el-switch
                v-else-if="field.type === 'boolean'"
                v-model="formValues[field.key]"
              />
              <el-input
                v-else
                v-model="formValues[field.key]"
                :placeholder="field.placeholder || ''"
              />
            </div>
            <div class="card-actions">
              <el-button type="primary" :loading="replyingForm" @click="submitForm">提交</el-button>
              <el-button @click="form = null">稍后</el-button>
            </div>
          </div>

          <div class="composer">
            <div class="composer-box">
              <el-input
                ref="composerRef"
                v-model="prompt"
                type="textarea"
                :rows="isMobile ? 1 : 3"
                :autosize="isMobile ? { minRows: 1, maxRows: 4 } : false"
                resize="none"
                class="composer-input"
                placeholder="继续对话，例如：帮我修复这个报错…"
                @focus="onComposerFocus"
                @compositionend="syncComposerValue"
                @keydown.ctrl.enter.prevent="sendPrompt"
                @keydown.meta.enter.prevent="sendPrompt"
              />
              <button
                type="button"
                class="send-fab"
                :disabled="sending"
                :class="{ 'is-empty': !prompt.trim() }"
                :title="sending ? '发送中' : '发送'"
                aria-label="发送"
                @mousedown.prevent
                @click="onSendClick"
              >
                <el-icon v-if="!sending"><Promotion /></el-icon>
                <el-icon v-else class="is-loading"><Loading /></el-icon>
              </button>
            </div>
            <div v-if="!isMobile" class="composer-hint">Ctrl/⌘ + Enter 发送</div>
          </div>
        </template>
      </main>
    </div>

    <button
      v-if="isMobile && !selected"
      class="mobile-fab"
      :disabled="!selectedMachine"
      aria-label="新建会话"
      @click="openCreate"
    >
      ＋
    </button>

    <el-dialog v-model="createOpen" title="新建 OpenCode 会话" :fullscreen="isMobile" :width="isMobile ? '92%' : '520px'">
      <div class="create-form">
        <label>项目目录</label>
        <el-select
          v-model="newProject"
          filterable
          allow-create
          default-first-option
          style="width: 100%"
          placeholder="选择项目，或直接输入目录路径"
        >
          <el-option
            v-for="project in projects"
            :key="project.path"
            :value="project.path"
            :label="`${project.name || project.path} · ${project.path}`"
          />
        </el-select>
        <label>标题（可选）</label>
        <el-input v-model="newTitle" placeholder="例如：修复登录报错" />
      </div>
      <template #footer>
        <el-button @click="createOpen = false">取消</el-button>
        <el-button type="primary" :loading="creating" :disabled="!newProject.trim()" @click="createSession">
          创建并打开
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, CircleClose, CopyDocument, Delete, Loading, Monitor, MoreFilled, Plus, Promotion, Refresh, Search, VideoCamera } from '@element-plus/icons-vue'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import client from '@/api/client'

type AnyMap = Record<string, any>

const md = new MarkdownIt({ html: false, linkify: true, breaks: true })

const machines = ref<AnyMap[]>([])
const sessions = ref<AnyMap[]>([])
const selectedMachine = ref('')
const selected = ref<AnyMap | null>(null)
const detail = ref<AnyMap | null>(null)
const messages = ref<AnyMap[]>([])
const loadingSessions = ref(false)
const loadingDetail = ref(false)
const error = ref('')
const connected = ref(false)
const prompt = ref('')
const sending = ref(false)
const running = ref(false)
const permission = ref<AnyMap | null>(null)
const form = ref<AnyMap | null>(null)
const formValues = ref<Record<string, any>>({})
const replyingForm = ref(false)
const messagesEl = ref<HTMLElement | null>(null)
const composerRef = ref<any>(null)
const stickToBottom = ref(true)
const showJump = ref(false)
const isMobile = ref(false)
const viewportHeight = ref(0)
const searchText = ref('')
let mediaQuery: MediaQueryList | null = null

const createOpen = ref(false)
const creating = ref(false)
const projects = ref<AnyMap[]>([])
const newProject = ref('')
const newTitle = ref('')

let socket: WebSocket | null = null
let wsRetry = 0
let wsTimer: any = null
let sessionsTimer: any = null
let detailTimer: any = null
let detailDebounce: any = null
let watchedSession = ''
let disposed = false

const filteredSessions = computed(() => {
  const query = searchText.value.trim().toLowerCase()
  let list = sessions.value
  if (selectedMachine.value) {
    list = list.filter(item => item.machine_id === selectedMachine.value)
  }
  if (query) {
    list = list.filter(item =>
      `${item.title || ''} ${item.project || ''} ${item.machine_name || ''}`
        .toLowerCase()
        .includes(query),
    )
  }
  return list
})

const pageStyle = computed(() => {
  if (!isMobile.value || !viewportHeight.value) return undefined
  // The page lives below the 60px app header inside .layout-content.
  return { height: `${Math.max(320, viewportHeight.value - 60)}px` }
})

const selectedMachineName = computed(() => {
  const machine = machines.value.find(m => m.machine_id === selectedMachine.value)
  return machine?.name || selectedMachine.value || ''
})

function formatTime(value: number): string {
  if (!value) return ''
  const date = new Date(value)
  const now = Date.now()
  const diff = now - date.getTime()
  if (diff < 60_000) return '刚刚'
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`
  return `${date.getMonth() + 1}/${date.getDate()} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

function backToList(): void {
  unwatch()
  selected.value = null
  detail.value = null
  messages.value = []
  permission.value = null
  form.value = null
  running.value = false
  clearInterval(detailTimer)
}

async function copyProject(): Promise<void> {
  if (!selected.value?.project) return
  try {
    await navigator.clipboard.writeText(selected.value.project)
    ElMessage.success('目录已复制')
  } catch {
    ElMessage.warning('复制失败')
  }
}

function renderMarkdown(text: string): string {
  return DOMPurify.sanitize(md.render(String(text || '')))
}

function isRenderableMessage(message: AnyMap): boolean {
  const parts = Array.isArray(message?.parts) ? message.parts : []
  return parts.some((part: AnyMap) => {
    const type = String(part?.type || '')
    if (type === 'text' || type === 'reasoning') return String(part?.text || '').trim().length > 0
    if (type === 'tool' || type === 'file') return true
    return false
  })
}

function keyOf(item: AnyMap): string {
  return `${item.machine_id || ''}|${item.session_id || item.id || ''}`
}

function isSelected(item: AnyMap): boolean {
  return !!selected.value && keyOf(selected.value) === keyOf(item)
}

function sessionIdOf(item: AnyMap | null): string {
  if (!item) return ''
  return String(item.session_id || item.id || '')
}

function machineIdOf(item: AnyMap | null): string {
  if (!item) return ''
  return String(item.machine_id || '')
}

function requestId(): string {
  return `web-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
}

function wsSend(payload: AnyMap): void {
  if (!socket || socket.readyState !== WebSocket.OPEN) return
  socket.send(JSON.stringify({ channel: 'vibecoding', ...payload }))
}

async function loadMachines(): Promise<void> {
  try {
    const res = await client.get('/vibecoding/machines')
    machines.value = Array.isArray(res.data) ? res.data : []
    if (!selectedMachine.value) {
      const online = machines.value.find(m => m.online)
      if (online) selectedMachine.value = online.machine_id
    }
  } catch (e: any) {
    error.value = e?.response?.data?.detail || '读取设备列表失败'
  }
}

async function loadSessions(): Promise<void> {
  if (loadingSessions.value) return
  loadingSessions.value = true
  try {
    const res = await client.get('/vibecoding/sessions')
    sessions.value = Array.isArray(res.data?.sessions) ? res.data.sessions : []
    error.value = ''
    if (selected.value) {
      const next = sessions.value.find(item => keyOf(item) === keyOf(selected.value!))
      if (next) selected.value = { ...selected.value, ...next }
    }
  } catch (e: any) {
    error.value = e?.response?.data?.detail || '读取会话失败，请确认桌面端在线'
  } finally {
    loadingSessions.value = false
  }
}

async function loadProjects(machineId: string): Promise<void> {
  if (!machineId) return
  try {
    const res = await client.get(`/vibecoding/machines/${encodeURIComponent(machineId)}/projects`)
    const raw = res.data?.projects ?? res.data ?? []
    projects.value = (Array.isArray(raw) ? raw : [])
      .filter((item: AnyMap) => item && item.path)
  } catch {
    projects.value = []
  }
}

async function loadDetail(silent = false): Promise<void> {
  if (!selected.value || loadingDetail.value) return
  loadingDetail.value = true
  try {
    const machineId = machineIdOf(selected.value)
    const sessionId = sessionIdOf(selected.value)
    const res = await client.get(
      `/vibecoding/machines/${encodeURIComponent(machineId)}/sessions/${encodeURIComponent(sessionId)}`,
    )
    detail.value = res.data || {}
    messages.value = (Array.isArray(res.data?.messages) ? res.data.messages : [])
      .filter(isRenderableMessage)
    running.value = res.data?.running === true
    error.value = ''
    if (stickToBottom.value) scrollToBottom()
  } catch (e: any) {
    if (!silent) error.value = e?.response?.data?.detail || '读取会话详情失败'
  } finally {
    loadingDetail.value = false
  }
}

function scheduleDetailReload(delay = 350): void {
  clearTimeout(detailDebounce)
  detailDebounce = setTimeout(() => loadDetail(true), delay)
}

function schedulePolling(): void {
  clearInterval(detailTimer)
  detailTimer = setInterval(() => {
    if (!selected.value) return
    loadDetail(true)
  }, running.value ? 1500 : 5000)
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadMachines(), loadSessions()])
  if (selected.value) await loadDetail()
}

function onMachineChange(): void {
  if (selected.value && selected.value.machine_id !== selectedMachine.value) {
    selected.value = null
    detail.value = null
    messages.value = []
    permission.value = null
    form.value = null
    unwatch()
  }
}

async function openSession(item: AnyMap): Promise<void> {
  selected.value = { ...item }
  detail.value = null
  messages.value = []
  permission.value = null
  form.value = null
  stickToBottom.value = true
  await loadDetail()
  watch(item)
  schedulePolling()
}

function watch(item: AnyMap): void {
  const sessionId = sessionIdOf(item)
  if (!sessionId || !socket || socket.readyState !== WebSocket.OPEN) return
  if (watchedSession && watchedSession !== sessionId) {
    wsSend({ type: 'session.watch', session_id: watchedSession, watching: false })
  }
  watchedSession = sessionId
  wsSend({ type: 'session.watch', session_id: sessionId, watching: true })
}

function unwatch(): void {
  if (watchedSession) {
    wsSend({ type: 'session.watch', session_id: watchedSession, watching: false })
    watchedSession = ''
  }
}

function readComposerValue(): string {
  const el = composerRef.value?.textarea as HTMLTextAreaElement | undefined
  return el ? el.value : prompt.value
}

function syncComposerValue(): void {
  const value = readComposerValue()
  if (value !== prompt.value) prompt.value = value
}

function onSendClick(): void {
  // IME composition can leave v-model behind until the field blurs; read the DOM first.
  syncComposerValue()
  if (!prompt.value.trim()) {
    composerRef.value?.focus?.()
    return
  }
  sendPrompt()
}

async function sendPrompt(): Promise<void> {
  syncComposerValue()
  if (!selected.value || !prompt.value.trim() || sending.value) return
  const machineId = machineIdOf(selected.value)
  const sessionId = sessionIdOf(selected.value)
  sending.value = true
  try {
    await client.post(
      `/vibecoding/machines/${encodeURIComponent(machineId)}/sessions/${encodeURIComponent(sessionId)}/prompt`,
      { text: prompt.value.trim() },
    )
    prompt.value = ''
    running.value = true
    stickToBottom.value = true
    await loadDetail(true)
    schedulePolling()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '发送失败')
  } finally {
    sending.value = false
  }
}

async function stopSession(): Promise<void> {
  if (!selected.value) return
  try {
    await client.post(
      `/vibecoding/machines/${encodeURIComponent(machineIdOf(selected.value))}/sessions/${encodeURIComponent(sessionIdOf(selected.value))}/interrupt`,
    )
    running.value = false
    scheduleDetailReload(200)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '停止失败')
  }
}

async function deleteSession(): Promise<void> {
  if (!selected.value) return
  try {
    await ElMessageBox.confirm('删除这个会话？该操作不可撤销。', '删除会话', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await client.delete(
      `/vibecoding/machines/${encodeURIComponent(machineIdOf(selected.value))}/sessions/${encodeURIComponent(sessionIdOf(selected.value))}`,
    )
    unwatch()
    selected.value = null
    detail.value = null
    messages.value = []
    await loadSessions()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '删除失败')
  }
}

async function openCreate(): Promise<void> {
  newProject.value = ''
  newTitle.value = ''
  createOpen.value = true
  await loadProjects(selectedMachine.value)
  if (!newProject.value && projects.value.length) newProject.value = projects.value[0].path
}

async function createSession(): Promise<void> {
  if (!selectedMachine.value || !newProject.value.trim() || creating.value) return
  creating.value = true
  try {
    const res = await client.post(
      `/vibecoding/machines/${encodeURIComponent(selectedMachine.value)}/sessions`,
      { project: newProject.value.trim(), title: newTitle.value.trim(), agent: '' },
    )
    createOpen.value = false
    await loadSessions()
    const created = res.data?.session
    if (created?.id) {
      const row = sessions.value.find(
        item => item.machine_id === selectedMachine.value && sessionIdOf(item) === String(created.id),
      )
      if (row) await openSession(row)
      else {
        await openSession({
          id: created.id,
          session_id: created.id,
          machine_id: selectedMachine.value,
          title: created.title || newTitle.value || '新会话',
          project: created.project || newProject.value,
        })
      }
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '创建会话失败')
  } finally {
    creating.value = false
  }
}

function replyPermission(decision: 'once' | 'always' | 'reject'): void {
  if (!selected.value || !permission.value) return
  wsSend({
    type: 'oc.request',
    request_id: requestId(),
    action: 'session.permission.reply',
    machine_id: machineIdOf(selected.value),
    payload: {
      session_id: sessionIdOf(selected.value),
      permission_id: permission.value.request_id || permission.value.id || '',
      decision,
    },
  })
  permission.value = null
  scheduleDetailReload(300)
}

function initialFormValues(source: AnyMap): Record<string, any> {
  const values: Record<string, any> = {}
  for (const field of source?.fields || []) {
    const key = field?.key
    if (!key) continue
    const type = field.type || 'string'
    if (type === 'boolean') values[key] = field.default === true
    else if (type === 'multiselect') values[key] = Array.isArray(field.default) ? field.default : []
    else if (field.default !== undefined) values[key] = field.default
    else values[key] = type === 'select' ? '' : ''
  }
  return values
}

function optionValue(option: any): any {
  if (option && typeof option === 'object') return option.value ?? option.id ?? option.key
  return option
}

function optionLabel(option: any): string {
  if (option && typeof option === 'object') return option.label ?? option.name ?? String(option.value ?? '')
  return String(option)
}

async function submitForm(): Promise<void> {
  if (!selected.value || !form.value || replyingForm.value) return
  const answer: AnyMap = {}
  for (const field of form.value.fields || []) {
    const key = field.key
    if (!key || field.hidden === true) continue
    const value = formValues.value[key]
    const empty = value === undefined || value === null || value === '' || (Array.isArray(value) && !value.length)
    if (field.required && empty) {
      ElMessage.warning(`请填写「${field.title || field.label || key}」`)
      return
    }
    if (!empty) answer[key] = value
  }
  replyingForm.value = true
  wsSend({
    type: 'oc.request',
    request_id: requestId(),
    action: 'session.form.reply',
    machine_id: machineIdOf(selected.value),
    payload: {
      session_id: sessionIdOf(selected.value),
      form_id: form.value.form_id || form.value.id || '',
      answer,
    },
  })
  form.value = null
  formValues.value = {}
  replyingForm.value = false
  scheduleDetailReload(300)
}

function showToolInput(part: AnyMap): void {
  ElMessageBox.alert(`<pre style="white-space:pre-wrap;max-height:50vh;overflow:auto">${escapeHtml(JSON.stringify(part.input, null, 2))}</pre>`, part.name || '工具参数', {
    dangerouslyUseHTMLString: true,
    confirmButtonText: '关闭',
  })
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch] as string))
}

function scrollToBottom(): void {
  nextTick(() => {
    const el = messagesEl.value
    if (!el) return
    el.scrollTop = el.scrollHeight
    showJump.value = false
  })
}

function onMessagesScroll(): void {
  const el = messagesEl.value
  if (!el) return
  stickToBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 80
  showJump.value = !stickToBottom.value
}

function connectSocket(): void {
  if (disposed) return
  const token = localStorage.getItem('token')
  if (!token) return
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const base = import.meta.env.BASE_URL.replace(/\/$/, '')
  try {
    socket = new WebSocket(
      `${proto}://${window.location.host}${base}/ws/host?role=viewer&token=${encodeURIComponent(token)}`,
    )
  } catch {
    scheduleReconnect()
    return
  }
  socket.onopen = () => {
    wsRetry = 0
    connected.value = true
    wsSend({ type: 'viewer.prefs', detail_events: 'watched' })
    if (selected.value) watch(selected.value)
  }
  socket.onmessage = event => {
    try {
      onSocketMessage(JSON.parse(event.data))
    } catch {
      // ignore malformed frames
    }
  }
  socket.onclose = () => {
    connected.value = false
    socket = null
    scheduleReconnect()
  }
  socket.onerror = () => socket?.close()
}

function scheduleReconnect(): void {
  if (disposed || wsTimer) return
  wsRetry = Math.min(wsRetry + 1, 6)
  wsTimer = setTimeout(() => {
    wsTimer = null
    connectSocket()
  }, Math.min(30000, 1000 * 2 ** (wsRetry - 1)))
}

function onSocketMessage(msg: AnyMap): void {
  if (!msg || typeof msg !== 'object') return
  if (msg.type === 'device.status') {
    void loadMachines()
    void loadSessions()
    return
  }
  if (msg.channel !== 'vibecoding') return
  if (msg.type === 'oc.response') {
    if (msg.ok === false && msg.error) ElMessage.error(String(msg.error))
    if (msg.action === 'session.permission.reply' || msg.action === 'session.form.reply') {
      scheduleDetailReload(300)
    }
    return
  }
  if (msg.type !== 'oc.event') return
  if (!selected.value || String(msg.session_id || '') !== sessionIdOf(selected.value)) return
  const event = String(msg.event || '')
  const data = (msg.data && typeof msg.data === 'object') ? msg.data : {}
  if (event === 'permission.asked') {
    permission.value = data
  } else if (event === 'permission.replied') {
    permission.value = null
  } else if (event === 'form.created') {
    const raw = data.form && typeof data.form === 'object' ? data.form : data
    form.value = raw
    formValues.value = initialFormValues(raw)
  } else if (event === 'form.replied' || event === 'form.cancelled') {
    form.value = null
  } else if (event === 'session.execution.started') {
    running.value = true
  } else if (
    event === 'session.execution.succeeded' ||
    event === 'session.execution.failed' ||
    event === 'session.execution.interrupted'
  ) {
    running.value = false
  }
  scheduleDetailReload(event.startsWith('session.text') || event.startsWith('session.reasoning') || event.startsWith('session.tool') ? 250 : 400)
}

onMounted(async () => {
  mediaQuery = window.matchMedia('(max-width: 900px)')
  isMobile.value = mediaQuery.matches
  mediaQuery.addEventListener('change', onMediaChange)
  syncBodyLock()
  updateViewport()
  window.visualViewport?.addEventListener('resize', updateViewport)
  window.addEventListener('resize', updateViewport)
  await loadMachines()
  await loadSessions()
  connectSocket()
  sessionsTimer = setInterval(() => {
    if (!document.hidden) void loadSessions()
  }, 5000)
})

function onMobileAction(command: string): void {
  if (command === 'refresh') void refreshAll()
  else if (command === 'stop') void stopSession()
  else if (command === 'copy') void copyProject()
  else if (command === 'delete') void deleteSession()
}

function updateViewport(): void {
  viewportHeight.value = window.visualViewport?.height || window.innerHeight
  if (stickToBottom.value) scrollToBottom()
}

function syncBodyLock(): void {
  if (isMobile.value) document.body.classList.add('vibe-locked')
  else document.body.classList.remove('vibe-locked')
}

function onComposerFocus(): void {
  setTimeout(() => {
    if (stickToBottom.value) scrollToBottom()
    window.scrollTo(0, 0)
  }, 80)
}

function onMediaChange(event: MediaQueryListEvent): void {
  isMobile.value = event.matches
  syncBodyLock()
}

onBeforeUnmount(() => {
  disposed = true
  mediaQuery?.removeEventListener('change', onMediaChange)
  window.visualViewport?.removeEventListener('resize', updateViewport)
  window.removeEventListener('resize', updateViewport)
  document.body.classList.remove('vibe-locked')
  clearInterval(sessionsTimer)
  clearInterval(detailTimer)
  clearTimeout(detailDebounce)
  clearTimeout(wsTimer)
  unwatch()
  socket?.close()
  socket = null
})
</script>

<style scoped>
.vibe-page { padding-bottom: 18px; }
:global(body.vibe-locked .layout-content) { overflow: hidden !important; }
.vibe-alert { margin-bottom: 14px; }
.machine-state { float: right; color: #94a3b8; font-size: 11px; }
.machine-state.online { color: #10b981; }

.vibe-layout {
  display: grid;
  grid-template-columns: 280px minmax(0, 1fr);
  gap: 16px;
  height: calc(100vh - 150px);
  min-height: 520px;
}

.vibe-side {
  background: var(--color-card-bg);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  overflow: auto;
  padding: 10px;
}

.side-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 4px 8px 10px;
  font-size: 12px;
  font-weight: 650;
  color: #64748b;
}
.side-count { font-weight: 500; color: #94a3b8; }
.side-empty { padding: 18px 10px; font-size: 12px; color: #94a3b8; line-height: 1.6; }

.session-item {
  padding: 10px;
  border-radius: 10px;
  cursor: pointer;
  border: 1px solid transparent;
  margin-bottom: 4px;
}
.session-item:hover { background: #f6f8fc; }
.session-item.active { background: #eef2ff; border-color: #c7d2fe; }
.session-title {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 13px;
  font-weight: 600;
  color: #1f2937;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.dot { width: 7px; height: 7px; border-radius: 50%; background: #cbd5e1; flex: 0 0 auto; }
.dot.running { background: #f59e0b; box-shadow: 0 0 0 3px rgba(245, 158, 11, .14); }
.session-meta {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-top: 6px;
  font-size: 10.5px;
  color: #94a3b8;
  min-width: 0;
}
.ellipsis { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; min-width: 0; }
.machine-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  max-width: 58%;
  padding: 2px 7px;
  border-radius: 999px;
  background: #f4f6fb;
  color: #64748b;
  font-size: 10.5px;
  line-height: 1.5;
}
.machine-chip .el-icon { font-size: 11px; flex-shrink: 0; }
.meta-spacer { flex: 1; min-width: 4px; }
.running-tag { color: #f59e0b; white-space: nowrap; }
.offline-tag { color: #ef4444; white-space: nowrap; }

.vibe-main {
  background: var(--color-card-bg);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
}
.main-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: #94a3b8;
  font-size: 13px;
  padding: 40px;
}
.main-empty .el-icon { font-size: 28px; }

.session-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
  padding: 14px 16px;
  border-bottom: 1px solid var(--color-border);
}
.head-title { font-size: 15px; font-weight: 650; color: #111827; }
.head-sub {
  margin-top: 6px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: #94a3b8;
  min-width: 0;
}
.head-actions { display: flex; gap: 8px; align-items: center; flex-shrink: 0; }

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  background: #f6f7fb;
  scroll-behavior: smooth;
}

.msg { display: flex; align-items: flex-start; gap: 8px; margin-bottom: 16px; }
.msg.is-user { flex-direction: row-reverse; }
.msg-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: linear-gradient(135deg, #6366f1, #a855f7);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: .3px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 18px;
  box-shadow: 0 4px 10px -4px rgba(99, 102, 241, .7);
}
.msg-content { min-width: 0; max-width: min(86%, 860px); display: flex; flex-direction: column; }
.msg.is-user .msg-content { align-items: flex-end; }
.msg-role {
  margin: 0 4px 4px;
  font-size: 10.5px;
  color: #94a3b8;
  display: flex;
  align-items: center;
  gap: 5px;
}
.msg-model { color: #c3cbd8; font-size: 10px; }
.msg-bubble {
  max-width: 100%;
  padding: 10px 13px;
  background: #fff;
  border: 1px solid #e9edf5;
  border-radius: 14px;
  border-top-left-radius: 4px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .03);
  color: #1f2937;
}
.msg.is-user .msg-bubble {
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  border: none;
  color: #fff;
  border-radius: 14px;
  border-top-right-radius: 4px;
  box-shadow: 0 4px 14px -6px rgba(79, 70, 229, .75);
}

.md-body { font-size: 13.5px; line-height: 1.72; word-break: break-word; }
.md-body :deep(p) { margin: 0 0 8px; }
.md-body :deep(p:last-child) { margin-bottom: 0; }
.md-body :deep(h1), .md-body :deep(h2), .md-body :deep(h3), .md-body :deep(h4) {
  margin: 12px 0 6px;
  line-height: 1.4;
  font-weight: 650;
  color: #111827;
}
.md-body :deep(h1) { font-size: 17px; }
.md-body :deep(h2) { font-size: 16px; }
.md-body :deep(h3) { font-size: 15px; }
.md-body :deep(h4) { font-size: 14px; }
.md-body :deep(ul), .md-body :deep(ol) { margin: 6px 0; padding-left: 20px; }
.md-body :deep(li) { margin: 2px 0; }
.md-body :deep(li::marker) { color: #818cf8; }
.md-body :deep(a) { color: #4f46e5; text-decoration: underline; text-underline-offset: 2px; }
.md-body :deep(strong) { font-weight: 650; }
.md-body :deep(hr) { border: none; border-top: 1px solid #e9edf5; margin: 12px 0; }
.md-body :deep(blockquote) {
  margin: 8px 0;
  padding: 6px 10px;
  border-left: 3px solid #c7d2fe;
  background: #f8fafc;
  border-radius: 0 8px 8px 0;
  color: #64748b;
}
.md-body :deep(code) {
  font-family: 'SFMono-Regular', 'Cascadia Code', Consolas, monospace;
  font-size: 12px;
  background: #eef2ff;
  color: #4338ca;
  padding: 1px 5px;
  border-radius: 5px;
}
.md-body :deep(pre) {
  margin: 8px 0;
  padding: 10px 12px;
  border-radius: 9px;
  background: #0f172a;
  color: #e2e8f0;
  overflow-x: auto;
  font-size: 12px;
  line-height: 1.55;
}
.md-body :deep(pre code) { background: transparent; color: inherit; padding: 0; font-size: 12px; }
.md-body :deep(table) { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 12px; }
.md-body :deep(th), .md-body :deep(td) { border: 1px solid #e5e7eb; padding: 5px 8px; text-align: left; }
.md-body :deep(th) { background: #f8fafc; font-weight: 600; }
.md-body :deep(img) { max-width: 100%; border-radius: 8px; }

.msg.is-user .md-body { color: #fff; }
.msg.is-user .md-body :deep(a) { color: #fff; }
.msg.is-user .md-body :deep(code) { background: rgba(255, 255, 255, .18); color: #fff; }
.msg.is-user .md-body :deep(pre) { background: rgba(15, 23, 42, .5); color: #e2e8f0; }
.msg.is-user .md-body :deep(blockquote) { border-left-color: rgba(255, 255, 255, .55); background: rgba(255, 255, 255, .1); color: #eef2ff; }
.msg.is-user .md-body :deep(th), .msg.is-user .md-body :deep(td) { border-color: rgba(255, 255, 255, .25); }
.msg.is-user .md-body :deep(th) { background: rgba(255, 255, 255, .1); }
.msg.is-user .md-body :deep(h1), .msg.is-user .md-body :deep(h2),
.msg.is-user .md-body :deep(h3), .msg.is-user .md-body :deep(h4) { color: #fff; }

.reasoning {
  margin: 2px 0 9px;
  border: 1px solid #e8ebf3;
  border-radius: 10px;
  background: #fbfcff;
  overflow: hidden;
}
.reasoning summary {
  list-style: none;
  cursor: pointer;
  padding: 7px 10px;
  font-size: 11px;
  color: #64748b;
}
.reasoning summary::-webkit-details-marker { display: none; }
.reasoning summary::before { content: '▸ '; color: #a5b4fc; }
.reasoning[open] summary::before { content: '▾ '; }
.reasoning-body {
  max-height: 260px;
  overflow: auto;
  padding: 0 10px 9px;
  font-size: 11.5px;
  color: #64748b;
  border-top: 1px dashed #eef1f8;
}
.reasoning-body :deep(p) { margin: 0 0 6px; }
.reasoning-body :deep(pre) { background: #f1f5f9; color: #475569; }

.tool-call {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  margin: 4px 6px 2px 0;
  padding: 4px 9px;
  border-radius: 999px;
  background: #f7f8fc;
  border: 1px solid #e9edf5;
  font-size: 11.5px;
  color: #475569;
}
.tool-call.running { border-color: #c7d2fe; background: #eef2ff; }
.tool-call.error, .tool-call.failed { border-color: #fecaca; background: #fef2f2; }
.tool-icon { font-size: 11px; }
.tool-name {
  font-family: 'SFMono-Regular', Consolas, monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 240px;
}
.tool-status { font-size: 10px; color: #94a3b8; }
.tool-call.running .tool-status { color: #4f46e5; }
.tool-call.error .tool-status, .tool-call.failed .tool-status { color: #dc2626; }
.link-btn {
  border: none;
  background: transparent;
  color: #6366f1;
  font-size: 10.5px;
  padding: 0 2px;
  cursor: pointer;
}

.typing { display: flex; align-items: center; gap: 8px; font-size: 12px; color: #64748b; padding: 4px 2px 12px; }
.typing-dots { display: inline-flex; gap: 3px; }
.typing-dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #6366f1;
  animation: pulse 1.2s ease-in-out infinite;
}
.typing-dots i:nth-child(2) { animation-delay: .18s; }
.typing-dots i:nth-child(3) { animation-delay: .36s; }
@keyframes pulse { 0%, 100% { opacity: .25; transform: scale(.8); } 50% { opacity: 1; transform: scale(1); } }

.interaction-card {
  margin: 0 16px 10px;
  border: 1px solid #fde68a;
  background: #fffbeb;
  border-radius: 10px;
  padding: 12px;
}
.card-title { font-size: 13px; font-weight: 650; color: #92400e; }
.card-desc { margin-top: 5px; font-size: 12.5px; color: #78350f; }
.card-note { margin-top: 4px; font-size: 11.5px; color: #a16207; }
.card-resources {
  margin-top: 8px;
  max-height: 140px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
  font-size: 11px;
  background: #fff;
  border-radius: 8px;
  padding: 8px;
}
.card-actions { display: flex; gap: 8px; margin-top: 10px; }

.form-field { margin-top: 10px; }
.form-field label { display: block; font-size: 12px; color: #64748b; margin-bottom: 5px; }
.required { color: #ef4444; }

.composer { border-top: 1px solid var(--color-border); padding: 12px 16px; background: #fff; }
.composer-box { position: relative; }
.composer-box :deep(.el-textarea__inner) { padding-right: 52px; }
.send-fab {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 3;
  width: 34px;
  height: 34px;
  border: none;
  border-radius: 50%;
  background: #4f46e5;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 4px 12px -4px rgba(79, 70, 229, .8);
  transition: background .15s, opacity .15s;
}
.send-fab:hover { background: #4338ca; }
.send-fab.is-empty { opacity: .55; }
.send-fab.is-empty:hover { opacity: .8; }
.send-fab:disabled { opacity: .4; cursor: not-allowed; box-shadow: none; }
.composer-hint { margin-top: 6px; font-size: 11px; color: #94a3b8; }

.create-form { display: flex; flex-direction: column; gap: 8px; }
.create-form label { font-size: 12px; color: #64748b; margin-top: 6px; }

/* --- polish --- */
.header-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
.back-btn { margin-left: -6px; }
.header-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
.side-search { padding: 0 2px 8px; }
.session-project {
  margin-top: 3px;
  font-size: 10.5px;
  color: #aab4c5;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.agent-badge {
  font-size: 9.5px;
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #64748b;
}
.updated { font-size: 10px; color: #b6c0cf; white-space: nowrap; }
.copy-btn { margin-left: 4px; font-size: 11px; }
.head-agent { color: #64748b; font-weight: 500; font-size: 11.5px; }
.head-project {
  max-width: 420px;
  padding: 2px 8px;
  border-radius: 6px;
  background: #f4f6fb;
  color: #64748b;
  font-family: 'SFMono-Regular', Consolas, monospace;
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.messages-wrap { flex: 1; min-height: 0; position: relative; display: flex; }
.messages {
  flex: 1;
  min-height: 0;
  overscroll-behavior: contain;
}
.jump-btn {
  position: absolute;
  right: 14px;
  bottom: 12px;
  border: none;
  border-radius: 999px;
  background: #4f46e5;
  color: #fff;
  font-size: 11.5px;
  padding: 6px 12px;
  cursor: pointer;
  box-shadow: 0 8px 20px -8px rgba(79, 70, 229, .85);
  z-index: 2;
}
.jump-btn:hover { background: #4338ca; }

.mobile-topbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 0 0 auto;
  padding: 2px 2px 8px;
}
.mt-title {
  flex: 1;
  min-width: 0;
  font-size: 18px;
  font-weight: 700;
  color: #111827;
  letter-spacing: -.02em;
}
.mt-count {
  margin-left: 4px;
  font-size: 11px;
  font-weight: 500;
  color: #94a3b8;
}
.mt-right { display: flex; align-items: center; gap: 4px; }
.mt-machine { width: 132px; }
.mt-back { margin-left: -8px; }
.mt-session { flex: 1; min-width: 0; }
.mt-session-title {
  font-size: 14px;
  font-weight: 650;
  color: #111827;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.mt-session-sub {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 2px;
  font-size: 10.5px;
  color: #94a3b8;
  overflow: hidden;
  white-space: nowrap;
}
.mt-status { flex-shrink: 0; }
.mt-agent { flex-shrink: 0; color: #64748b; font-weight: 500; }
.mt-machine { flex-shrink: 0; max-width: 84px; overflow: hidden; text-overflow: ellipsis; }
.mt-path { min-width: 0; overflow: hidden; text-overflow: ellipsis; color: #b0b9c7; }
.meta-sep { color: #cbd5e1; flex-shrink: 0; }
.status-dot { width: 6px; height: 6px; border-radius: 50%; background: #cbd5e1; }
.status-dot.running { background: #f59e0b; }
.status-dot.online { background: #10b981; }
.mobile-fab {
  position: fixed;
  right: 18px;
  bottom: calc(18px + env(safe-area-inset-bottom));
  width: 54px;
  height: 54px;
  border: none;
  border-radius: 50%;
  background: #4f46e5;
  color: #fff;
  font-size: 26px;
  line-height: 1;
  box-shadow: 0 12px 28px -10px rgba(79, 70, 229, .9);
  z-index: 5;
  cursor: pointer;
}
.mobile-fab:disabled { opacity: .45; cursor: not-allowed; }

@media (max-width: 900px) {
  .vibe-page.mobile {
    display: flex;
    flex-direction: column;
    height: calc(100dvh - var(--header-height));
    max-width: none;
    padding: 10px 10px 0;
    overflow: hidden;
  }
  .vibe-page.mobile .vibe-header {
    flex: 0 0 auto;
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
    margin-bottom: 10px;
  }
  .vibe-page.mobile .vibe-header h2 { font-size: 19px; }
  .vibe-page.mobile .header-actions { width: 100%; justify-content: stretch; }
  .vibe-page.mobile .header-actions .el-button { flex: 0 0 auto; }
  .vibe-page.mobile .vibe-layout {
    flex: 1;
    min-height: 0;
    height: auto;
    display: flex;
    gap: 0;
  }
  .vibe-page.mobile .vibe-side {
    width: 100%;
    height: 100%;
    max-height: none;
    border-radius: 14px;
    padding-bottom: 84px;
  }
  .vibe-page.mobile .vibe-main {
    width: 100%;
    height: 100%;
    min-height: 0;
    border-radius: 14px;
  }
  .vibe-page.mobile .session-head {
    flex-wrap: wrap;
    padding: 10px 12px;
  }
  .vibe-page.mobile .head-actions {
    width: 100%;
    justify-content: flex-end;
    flex-wrap: wrap;
  }
  .vibe-page.mobile .head-sub { display: flex; flex-wrap: wrap; align-items: center; gap: 2px; }
  .vibe-page.mobile .copy-btn { margin-left: 0; }
  .vibe-page.mobile {
    background: #f6f7fb;
  }
  .vibe-page.mobile .mobile-topbar {
    margin: 0 -10px 8px;
    padding: calc(6px + env(safe-area-inset-top)) 12px 10px;
    background: rgba(246, 247, 251, .94);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid rgba(226, 232, 240, .75);
  }
  .vibe-page.mobile .vibe-side {
    background: transparent;
    border: none;
    box-shadow: none;
  }
  .vibe-page.mobile .side-head { padding: 2px 2px 8px; }
  .vibe-page.mobile .side-search :deep(.el-input__wrapper) {
    border-radius: 999px;
    background: #fff;
    box-shadow: 0 1px 2px rgba(15, 23, 42, .04);
    padding: 2px 12px;
  }
  .vibe-page.mobile .session-item {
    background: #fff;
    border: 1px solid #edf0f6;
    border-radius: 14px;
    margin-bottom: 8px;
    padding: 11px 12px;
    box-shadow: 0 1px 2px rgba(15, 23, 42, .03);
  }
  .vibe-page.mobile .session-item.active {
    background: #eef2ff;
    border-color: #c7d2fe;
    box-shadow: 0 4px 14px -10px rgba(79, 70, 229, .55);
  }
  .vibe-page.mobile .session-title { font-size: 13.5px; }
  .vibe-page.mobile .session-project { font-size: 10.5px; }
  .vibe-page.mobile .session-meta { flex-wrap: wrap; row-gap: 5px; }
  .vibe-page.mobile .machine-chip { max-width: 100%; }
  .vibe-page.mobile .vibe-main { border-radius: 16px; background: #fff; }
  .vibe-page.mobile .messages {
    padding: 10px 10px 6px;
    background: #f6f7fb;
  }
  .vibe-page.mobile .msg { gap: 6px; margin-bottom: 13px; }
  .vibe-page.mobile .msg-avatar {
    width: 24px;
    height: 24px;
    margin-top: 16px;
    font-size: 9px;
  }
  .vibe-page.mobile .msg-content { max-width: calc(100% - 30px); }
  .vibe-page.mobile .msg.is-user .msg-content { max-width: 86%; }
  .vibe-page.mobile .msg-bubble {
    padding: 9px 11px;
    border-radius: 13px;
  }
  .vibe-page.mobile .md-body { font-size: 14px; line-height: 1.7; }
  .vibe-page.mobile .md-body :deep(pre) { font-size: 11.5px; padding: 9px 10px; }
  .vibe-page.mobile .md-body :deep(code) { font-size: 11.5px; }
  .vibe-page.mobile .md-body :deep(ul), .vibe-page.mobile .md-body :deep(ol) { padding-left: 18px; }
  .vibe-page.mobile .reasoning-body { max-height: 200px; }
  .vibe-page.mobile .tool-name { max-width: 170px; }
  .vibe-page.mobile .interaction-card {
    margin: 0 10px 8px;
    border-radius: 13px;
    box-shadow: 0 8px 24px -18px rgba(15, 23, 42, .45);
  }
  .vibe-page.mobile .composer {
    padding: 8px 10px calc(8px + env(safe-area-inset-bottom));
    background: #fff;
    border-top: 1px solid #eef1f7;
  }
  .vibe-page.mobile .composer-box :deep(.el-textarea__inner) {
    background: #f1f3f9;
    border: none;
    border-radius: 22px;
    box-shadow: none;
    padding: 10px 50px 10px 14px;
    font-size: 16px;
    line-height: 1.5;
  }
  .vibe-page.mobile .send-fab {
    width: 36px;
    height: 36px;
    right: 7px;
    bottom: 7px;
    background: linear-gradient(135deg, #4f46e5, #6366f1);
  }
  .vibe-page.mobile .side-search :deep(.el-input__inner) { font-size: 16px; }
  .vibe-page.mobile .session-item { padding: 11px 10px; }
  .vibe-page.mobile .jump-btn { bottom: 10px; right: 12px; }
  .vibe-page.mobile .vibe-alert { margin-bottom: 8px; }
}
</style>
