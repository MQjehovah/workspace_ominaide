<template>
  <div class="page-wrapper research-page">
    <div class="page-header research-head">
      <div>
        <h2>深度研究</h2>
        <p class="page-sub">自动拆解问题、检索网页与个人笔记，生成带引用的研究报告并保存为笔记。</p>
      </div>
      <el-button :icon="Refresh" :loading="loading" @click="loadTasks">刷新</el-button>
    </div>

    <section class="page-card research-composer">
      <div class="composer-main">
        <el-input
          v-model="query"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 5 }"
          resize="none"
          placeholder="输入你想深入研究的问题，例如：2026 年个人 AI Agent 本地化部署的主流方案与差异"
          @keydown.meta.enter.prevent="startResearch"
          @keydown.ctrl.enter.prevent="startResearch"
        />
        <div class="composer-row">
          <div class="composer-options">
            <el-select v-model="depth" size="small" style="width: 132px">
              <el-option label="快速（约 3 问）" value="quick" />
              <el-option label="标准（约 5 问）" value="standard" />
              <el-option label="深入（约 7 问）" value="deep" />
            </el-select>
            <label class="save-toggle">
              <el-switch v-model="saveNote" size="small" />
              <span>保存为笔记</span>
            </label>
            <span class="composer-hint">⌘ / Ctrl + Enter 开始</span>
          </div>
          <el-button type="primary" :loading="starting" :disabled="!query.trim()" @click="startResearch">
            开始研究
          </el-button>
        </div>
      </div>
      <div class="composer-examples">
        <button v-for="sample in sampleQuestions" :key="sample" type="button" @click="query = sample">
          {{ sample }}
        </button>
      </div>
    </section>

    <div class="research-layout">
      <aside class="page-card research-history">
        <div class="panel-head">
          <h3>研究记录</h3>
          <span class="muted">{{ tasks.length }} 条</span>
        </div>
        <div v-if="tasks.length === 0" class="empty-soft">
          <p>还没有研究任务，输入一个问题开始吧。</p>
        </div>
        <div v-else class="task-list">
          <button
            v-for="task in tasks"
            :key="task.id"
            type="button"
            class="task-item"
            :class="{ active: selectedId === task.id }"
            @click="selectTask(task.id)"
          >
            <div class="task-query">{{ task.query }}</div>
            <div class="task-meta">
              <span class="status-dot" :class="task.status"></span>
              <span>{{ statusLabel(task.status) }}</span>
              <span>· {{ depthLabel(task.depth) }}</span>
              <span v-if="task.created_at">· {{ fmt(task.created_at) }}</span>
            </div>
          </button>
        </div>
      </aside>

      <main class="research-detail">
        <div v-if="!selectedTask" class="page-card empty-detail">
          <el-icon :size="34"><Search /></el-icon>
          <h3>开始一次深度研究</h3>
          <p class="muted">选择左侧任务查看结果，或在上方输入一个值得深挖的问题。</p>
        </div>
        <template v-else>
          <section class="page-card task-head-card">
            <div class="task-head-top">
              <div class="task-head-main">
                <div class="task-title-row">
                  <h3>{{ selectedTask.query }}</h3>
                  <span class="status-chip" :class="selectedTask.status">{{ statusLabel(selectedTask.status) }}</span>
                </div>
                <div class="task-head-meta">
                  <span>{{ depthLabel(selectedTask.depth) }}</span>
                  <span v-if="selectedTask.created_at">· {{ fmt(selectedTask.created_at) }}</span>
                  <span v-if="selectedTask.note_id" class="note-link" @click="openNote">· 已保存为笔记 #{{ selectedTask.note_id }}</span>
                </div>
              </div>
              <div class="task-head-actions">
                <el-button
                  v-if="activeStatus(selectedTask.status)"
                  size="small"
                  @click="cancelTask(selectedTask)"
                >取消</el-button>
                <el-popconfirm title="删除这条研究记录？" @confirm="deleteTask(selectedTask)">
                  <template #reference>
                    <el-button size="small" type="danger" plain>删除</el-button>
                  </template>
                </el-popconfirm>
              </div>
            </div>
            <div v-if="activeStatus(selectedTask.status) || selectedTask.status === 'done'" class="task-progress">
              <el-progress
                :percentage="selectedTask.progress || 0"
                :status="selectedTask.status === 'done' ? 'success' : selectedTask.status === 'failed' ? 'exception' : undefined"
                :stroke-width="7"
              />
              <span class="progress-stage">{{ selectedTask.stage || '处理中' }}</span>
            </div>
            <div v-if="selectedTask.error" class="task-error">{{ selectedTask.error }}</div>
          </section>

          <section v-if="(selectedTask.plan || []).length" class="page-card plan-card">
            <div class="panel-head">
              <h3>研究子问题</h3>
              <span class="muted">{{ selectedTask.plan.length }} 个方向</span>
            </div>
            <div class="plan-list">
              <div v-for="(q, index) in selectedTask.plan" :key="index" class="plan-item">
                <span class="plan-index">{{ index + 1 }}</span>
                <span>{{ typeof q === 'string' ? q : q.question || q.text || '' }}</span>
              </div>
            </div>
          </section>

          <section v-if="(selectedTask.sources || []).length" class="page-card sources-card">
            <div class="panel-head">
              <h3>参考来源</h3>
              <span class="muted">{{ selectedTask.sources.length }} 条</span>
            </div>
            <div class="source-grid">
              <a
                v-for="(source, index) in selectedTask.sources"
                :key="index"
                class="source-item"
                :href="source.type === 'web' ? source.url : undefined"
                :target="source.type === 'web' ? '_blank' : undefined"
                rel="noopener"
                :class="{ note: source.type === 'note' }"
              >
                <div class="source-head">
                  <span class="source-index">[{{ index + 1 }}]</span>
                  <span class="source-tag">{{ source.type === 'note' ? '笔记' : source.site || '网页' }}</span>
                </div>
                <div class="source-title">{{ source.title || source.url }}</div>
                <div v-if="source.snippet" class="source-snippet">{{ source.snippet }}</div>
                <div v-if="source.type === 'web'" class="source-url">{{ source.url }}</div>
              </a>
            </div>
          </section>

          <section v-if="selectedTask.report" class="page-card report-card">
            <div class="report-toolbar">
              <h3>研究报告</h3>
              <el-button size="small" :icon="CopyDocument" @click="copyReport">复制报告</el-button>
            </div>
            <div class="md-body report-body" v-html="renderMarkdown(selectedTask.report)"></div>
          </section>
          <section v-else-if="activeStatus(selectedTask.status)" class="page-card report-loading">
            <el-icon class="spin" :size="22"><Loading /></el-icon>
            <p>{{ selectedTask.stage || '正在研究…' }}</p>
            <span class="muted">正在检索网页、读取正文并综合整理，请稍候</span>
          </section>
        </template>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { CopyDocument, Loading, Refresh, Search } from '@element-plus/icons-vue'
import client from '@/api/client'
import { formatBackendDate } from '@/utils/date'
import { renderMarkdown } from '@/utils/markdown'

const router = useRouter()
const query = ref('')
const depth = ref('standard')
const saveNote = ref(true)
const starting = ref(false)
const loading = ref(false)
const tasks = ref<any[]>([])
const selectedId = ref<number | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

const sampleQuestions = [
  '个人 AI 助手本地化部署的主要方案与差异',
  '2026 年主流 coding agent 的架构对比',
  '如何设计可靠的长期记忆与主动提醒机制',
]

const selectedTask = computed(() => tasks.value.find((task) => task.id === selectedId.value) || null)

function fmt(value: string) {
  return value ? formatBackendDate(value) : ''
}

function statusLabel(status: string) {
  return {
    queued: '排队中',
    running: '研究中',
    done: '已完成',
    failed: '失败',
    cancelled: '已取消',
  }[status] || status || '未知'
}

function depthLabel(value: string) {
  return { quick: '快速', standard: '标准', deep: '深入' }[value] || value
}

function activeStatus(status: string) {
  return status === 'queued' || status === 'running'
}

async function loadTasks(silent = false) {
  if (!silent) loading.value = true
  try {
    const { data } = await client.get('/research', { params: { limit: 50 } })
    tasks.value = data.items || []
    if (selectedId.value == null || !tasks.value.some((t) => t.id === selectedId.value)) {
      selectedId.value = tasks.value[0]?.id ?? null
    }
  } catch {
    if (!silent) ElMessage.error('加载研究任务失败')
  } finally {
    if (!silent) loading.value = false
  }
}

async function refreshSelected() {
  const current = selectedTask.value
  if (!current) return
  try {
    const { data } = await client.get(`/research/${current.id}`)
    const idx = tasks.value.findIndex((t) => t.id === current.id)
    if (idx >= 0) tasks.value.splice(idx, 1, data)
    else tasks.value.unshift(data)
  } catch { /* ignore polling errors */ }
}

async function selectTask(id: number) {
  selectedId.value = id
  await refreshSelected()
}

async function startResearch() {
  const text = query.value.trim()
  if (!text || starting.value) return
  starting.value = true
  try {
    const { data } = await client.post('/research', {
      query: text,
      depth: depth.value,
      save_note: saveNote.value,
    })
    tasks.value.unshift(data)
    selectedId.value = data.id
    query.value = ''
    ElMessage.success('已开始研究')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '启动研究失败')
  } finally {
    starting.value = false
  }
}

async function cancelTask(task: any) {
  try {
    const { data } = await client.post(`/research/${task.id}/cancel`)
    const idx = tasks.value.findIndex((t) => t.id === task.id)
    if (idx >= 0) tasks.value.splice(idx, 1, data)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '取消失败')
  }
}

async function deleteTask(task: any) {
  try {
    await client.delete(`/research/${task.id}`)
    tasks.value = tasks.value.filter((t) => t.id !== task.id)
    if (selectedId.value === task.id) selectedId.value = tasks.value[0]?.id ?? null
    ElMessage.success('已删除')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '删除失败')
  }
}

function openNote() {
  router.push('/notes')
}

async function copyReport() {
  if (!selectedTask.value?.report) return
  try {
    await navigator.clipboard.writeText(selectedTask.value.report)
    ElMessage.success('报告已复制')
  } catch {
    ElMessage.error('复制失败')
  }
}

onMounted(async () => {
  await loadTasks()
  timer = setInterval(async () => {
    if (tasks.value.some((t) => activeStatus(t.status))) {
      await loadTasks(true)
      await refreshSelected()
    }
  }, 2500)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.research-page { max-width: 1280px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
.research-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.research-composer { padding: 18px 20px; display: flex; flex-direction: column; gap: 12px; }
.composer-main { display: flex; flex-direction: column; gap: 10px; }
.composer-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.composer-options { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.save-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: #6b7280; }
.composer-hint { font-size: 11px; color: #a8b0be; }
.composer-examples { display: flex; gap: 8px; flex-wrap: wrap; }
.composer-examples button { border: 1px solid #e6eaf2; background: #f8fafc; color: #64748b; font-size: 11.5px; padding: 5px 10px; border-radius: 999px; cursor: pointer; transition: all .15s ease; }
.composer-examples button:hover { border-color: #c7d2fe; color: #4f46e5; background: #eef2ff; }
.research-layout { display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 16px; align-items: start; }
.research-history { padding: 14px; display: flex; flex-direction: column; gap: 10px; max-height: calc(100vh - 320px); min-height: 240px; overflow: auto; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.panel-head h3 { margin: 0; font-size: 13.5px; font-weight: 650; color: #1f2937; }
.panel-head .muted { font-size: 11px; color: #9aa3b2; }
.task-list { display: flex; flex-direction: column; gap: 6px; }
.task-item { text-align: left; border: 1px solid transparent; background: transparent; padding: 9px 10px; border-radius: 10px; cursor: pointer; transition: all .15s ease; }
.task-item:hover { background: #f8fafc; }
.task-item.active { background: #eef2ff; border-color: #c7d2fe; }
.task-query { font-size: 12.5px; font-weight: 550; color: #1f2937; line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.task-meta { margin-top: 4px; display: flex; align-items: center; gap: 4px; flex-wrap: wrap; font-size: 10.5px; color: #9aa3b2; }
.status-dot { width: 6px; height: 6px; border-radius: 50%; background: #cbd5e1; }
.status-dot.running { background: #6366f1; animation: pulse 1.2s infinite; }
.status-dot.done { background: #10b981; }
.status-dot.failed { background: #ef4444; }
.status-dot.queued { background: #f59e0b; }
@keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: .35; } }
.research-detail { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.page-card { padding: 16px 18px; }
.empty-detail { padding: 48px 20px; display: flex; flex-direction: column; align-items: center; gap: 8px; color: #94a3b8; }
.empty-detail h3 { margin: 4px 0 0; font-size: 15px; color: #374151; }
.empty-detail p { margin: 0; font-size: 12px; }
.task-head-card { display: flex; flex-direction: column; gap: 12px; }
.task-head-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
.task-head-main { min-width: 0; flex: 1; }
.task-title-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.task-title-row h3 { margin: 0; font-size: 16px; line-height: 1.45; color: #111827; }
.status-chip { font-size: 10.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: #f1f5f9; color: #64748b; }
.status-chip.running, .status-chip.queued { background: #eef2ff; color: #4f46e5; }
.status-chip.done { background: #ecfdf5; color: #059669; }
.status-chip.failed { background: #fef2f2; color: #dc2626; }
.task-head-meta { margin-top: 5px; font-size: 11.5px; color: #9aa3b2; display: flex; gap: 4px; flex-wrap: wrap; }
.note-link { color: #4f46e5; cursor: pointer; }
.note-link:hover { text-decoration: underline; }
.task-head-actions { display: flex; gap: 6px; flex-shrink: 0; }
.task-progress { display: flex; align-items: center; gap: 12px; }
.task-progress :deep(.el-progress) { flex: 1; }
.progress-stage { font-size: 11.5px; color: #6b7280; white-space: nowrap; }
.task-error { font-size: 12px; color: #dc2626; background: #fef2f2; border-radius: 8px; padding: 8px 10px; }
.plan-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
.plan-item { display: flex; align-items: flex-start; gap: 8px; font-size: 12.5px; line-height: 1.6; color: #4b5563; }
.plan-index { flex-shrink: 0; width: 18px; height: 18px; border-radius: 6px; background: #eef2ff; color: #4f46e5; font-size: 10px; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; margin-top: 1px; }
.source-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; margin-top: 10px; }
.source-item { display: flex; flex-direction: column; gap: 5px; padding: 10px 12px; border: 1px solid #e9edf5; border-radius: 10px; background: #fafbfd; text-decoration: none; color: inherit; transition: all .15s ease; min-width: 0; }
.source-item:hover { border-color: #c7d2fe; background: #f5f7ff; }
.source-item.note { background: #f8f9ff; }
.source-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 10px; color: #9aa3b2; }
.source-index { font-weight: 700; color: #4f46e5; }
.source-tag { background: #eef2ff; color: #4f46e5; border-radius: 5px; padding: 1px 5px; }
.source-title { font-size: 12px; font-weight: 600; color: #1f2937; line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.source-snippet { font-size: 11px; line-height: 1.55; color: #6b7280; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.source-url { font-size: 10px; color: #9aa3b2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.report-card { padding: 18px 22px; }
.report-toolbar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid #eef1f6; }
.report-toolbar h3 { margin: 0; font-size: 14px; font-weight: 650; color: #1f2937; }
.report-body { font-size: 13.5px; line-height: 1.8; color: #374151; }
.report-body :deep(h1) { font-size: 19px; margin: 4px 0 14px; color: #111827; }
.report-body :deep(h2) { font-size: 15.5px; margin: 20px 0 8px; color: #1f2937; }
.report-body :deep(h3) { font-size: 14px; margin: 16px 0 6px; color: #374151; }
.report-body :deep(p) { margin: 8px 0; }
.report-body :deep(ul), .report-body :deep(ol) { padding-left: 20px; }
.report-body :deep(li) { margin: 4px 0; }
.report-body :deep(a) { color: #4f46e5; word-break: break-all; }
.report-body :deep(code) { background: #eef2ff; color: #4338ca; padding: 1px 5px; border-radius: 4px; font-size: 12px; }
.report-body :deep(pre) { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 10px; overflow: auto; }
.report-body :deep(blockquote) { margin: 10px 0; padding: 8px 12px; border-left: 3px solid #c7d2fe; background: #f8f9ff; color: #4b5563; border-radius: 0 8px 8px 0; }
.report-loading { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 40px 20px; color: #6b7280; }
.report-loading p { margin: 0; font-size: 13px; }
.report-loading .muted { font-size: 11.5px; color: #9aa3b2; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 900px) {
  .research-layout { grid-template-columns: 1fr; }
  .research-history { max-height: 260px; }
  .task-head-top { flex-direction: column; }
  .task-head-actions { align-self: flex-start; }
  .report-card { padding: 14px; }
}
</style>
