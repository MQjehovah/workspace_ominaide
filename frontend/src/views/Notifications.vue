<template>
  <div class="page-wrapper notifications-page">
    <div class="page-header notif-header">
      <div>
        <h2>通知</h2>
        <p class="sub">{{ unreadCount }} 条未读 · 共 {{ notifications.length }} 条</p>
      </div>
      <div class="header-actions">
        <el-radio-group v-model="filter" size="small" @change="load">
          <el-radio-button label="all">全部</el-radio-button>
          <el-radio-button label="unread">未读</el-radio-button>
        </el-radio-group>
        <el-button :icon="Refresh" @click="load">刷新</el-button>
        <el-button type="primary" :disabled="unreadCount === 0" @click="markAllRead">全部已读</el-button>
      </div>
    </div>

    <div v-if="agentEvents.length" class="events-section">
      <div class="events-head">
        <div>
          <h3>需要你处理</h3>
          <span class="events-sub">审批、权限确认、表单选择和任务完成统一汇总</span>
        </div>
        <el-tag type="warning" effect="light" round>{{ agentEvents.length }} 项</el-tag>
      </div>
      <div class="event-list">
        <div v-for="ev in agentEvents" :key="ev.id" class="page-card event-card" :class="ev.event_type">
          <div class="event-head">
            <div class="event-title-wrap">
              <span class="event-type" :class="ev.event_type">{{ eventTypeLabel(ev.event_type) }}</span>
              <span class="event-title">{{ ev.title }}</span>
            </div>
            <span class="event-time">{{ formatTime(ev.created_at) }}</span>
          </div>
          <div v-if="ev.body" class="event-body">{{ ev.body }}</div>
          <div v-if="ev.event_type === 'approval' && ev.payload?.arguments" class="event-args">
            {{ formatPayload(ev.payload.arguments) }}
          </div>
          <div v-if="ev.event_type === 'permission' && ev.payload?.resources?.length" class="event-resources">
            <code v-for="(res, idx) in ev.payload.resources.slice(0, 4)" :key="idx">{{ res }}</code>
          </div>
          <template v-if="ev.event_type === 'form'">
            <div v-if="eventFields(ev).length" class="event-form">
              <div v-for="field in eventFields(ev)" :key="field.key" class="event-field">
                <label>{{ field.title || field.label || field.key }}<span v-if="field.required"> *</span></label>
                <el-select
                  v-if="field.type === 'select' || field.type === 'multiselect' || (field.options?.length && field.type !== 'boolean')"
                  v-model="formAnswers[ev.id][field.key]"
                  :multiple="field.type === 'multiselect'"
                  clearable
                  size="small"
                  style="width: 100%"
                >
                  <el-option
                    v-for="opt in fieldOptions(field)"
                    :key="String(opt.value)"
                    :label="opt.label"
                    :value="opt.value"
                  />
                </el-select>
                <el-switch v-else-if="field.type === 'boolean'" v-model="formAnswers[ev.id][field.key]" />
                <el-input
                  v-else
                  v-model="formAnswers[ev.id][field.key]"
                  size="small"
                  :type="field.type === 'number' || field.type === 'integer' ? 'number' : 'text'"
                  :placeholder="field.placeholder || ''"
                />
              </div>
            </div>
          </template>
          <div v-if="ev.event_type === 'task_completed' || ev.event_type === 'task_failed'" class="event-task-extra">
            <span v-if="ev.payload?.session_id">会话：{{ ev.payload.session_id }}</span>
            <span v-if="ev.payload?.machine_id">设备：{{ ev.payload.machine_id }}</span>
          </div>
          <div class="event-actions">
            <template v-if="ev.event_type === 'approval'">
              <el-button size="small" type="primary" :loading="actingEvent === ev.id" @click="actEvent(ev, 'approve')">允许</el-button>
              <el-button size="small" :loading="actingEvent === ev.id" @click="actEvent(ev, 'always')">总是允许</el-button>
              <el-button size="small" type="danger" plain :loading="actingEvent === ev.id" @click="actEvent(ev, 'reject')">拒绝</el-button>
            </template>
            <template v-else-if="ev.event_type === 'permission'">
              <el-button size="small" type="primary" :loading="actingEvent === ev.id" @click="actEvent(ev, 'once')">允许一次</el-button>
              <el-button size="small" :loading="actingEvent === ev.id" @click="actEvent(ev, 'always')">总是允许</el-button>
              <el-button size="small" type="danger" plain :loading="actingEvent === ev.id" @click="actEvent(ev, 'reject')">拒绝</el-button>
            </template>
            <template v-else-if="ev.event_type === 'form'">
              <el-button size="small" type="primary" :loading="actingEvent === ev.id" @click="actEvent(ev, 'submit', { answer: formAnswers[ev.id] || {} })">提交</el-button>
              <el-button size="small" :loading="actingEvent === ev.id" @click="actEvent(ev, 'cancel')">取消</el-button>
            </template>
            <template v-else>
              <el-button v-if="ev.payload?.link" size="small" type="primary" @click="openEventLink(ev)">查看</el-button>
              <el-button size="small" :loading="actingEvent === ev.id" @click="actEvent(ev, 'ack')">知道了</el-button>
            </template>
          </div>
        </div>
      </div>
    </div>

    <div v-loading="loading" class="page-card">
      <div v-if="notifications.length === 0" class="empty">
        <el-icon :size="30"><Bell /></el-icon>
        <p>暂无通知</p>
      </div>
      <div
        v-for="n in notifications"
        :key="n.id"
        class="notif-row"
        :class="{ unread: !n.read }"
        @click="openNotification(n)"
      >
        <span class="dot" v-if="!n.read"></span>
        <div class="notif-main">
          <div class="notif-title">{{ n.title }}</div>
          <div v-if="n.body" class="notif-body">{{ n.body }}</div>
          <div v-if="n.actions?.length" class="notif-actions" @click.stop>
            <el-button
              v-for="a in n.actions"
              :key="a.key"
              size="small"
              :type="a.kind === 'complete_todo' ? 'primary' : 'default'"
              @click="runAction(n, a)"
            >{{ a.label }}</el-button>
          </div>
          <div class="notif-meta">{{ formatTime(n.created_at) }}</div>
        </div>
        <el-tag v-if="!n.read" size="small" type="warning">未读</el-tag>
      </div>
    </div>

    <NotificationDetail
      v-model="detailVisible"
      :notification="selected"
      @open="openLink"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Bell, Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import client from '@/api/client'
import { formatBackendDate } from '@/utils/date'
import NotificationDetail from '@/core/layout/NotificationDetail.vue'

const router = useRouter()
const notifications = ref<any[]>([])
const unreadCount = ref(0)
const agentEvents = ref<any[]>([])
const formAnswers = reactive<Record<number, Record<string, any>>>({})
const actingEvent = ref<number | null>(null)
const filter = ref<'all' | 'unread'>('all')
const loading = ref(false)
const selected = ref<any>(null)
const detailVisible = ref(false)

function formatTime(value: string) {
  return value ? formatBackendDate(value) : ''
}

async function load() {
  loading.value = true
  try {
    const params: Record<string, any> = { limit: 100 }
    if (filter.value === 'unread') params.unread = true
    const [list, count, events] = await Promise.all([
      client.get('/notifications', { params }),
      client.get('/notifications/unread-count'),
      client.get('/agent-events', { params: { status: 'pending', limit: 50 } }),
    ])
    notifications.value = Array.isArray(list.data) ? list.data : []
    unreadCount.value = Number(count.data?.count || 0)
    agentEvents.value = Array.isArray(events.data?.items) ? events.data.items : []
    syncEventForms()
  } finally {
    loading.value = false
  }
}


function eventTypeLabel(type: string) {
  return {
    approval: '工具审批',
    permission: '权限确认',
    form: '表单选择',
    task_completed: '任务完成',
    task_failed: '任务失败',
  }[type] || 'Agent 事件'
}

function eventFields(ev: any) {
  const payload = ev?.payload || {}
  const fields = payload.fields || payload.form?.fields || []
  return Array.isArray(fields)
    ? fields.filter((f: any) => f && typeof f === 'object' && (f.key || f.name || f.id)).map((f: any) => ({ ...f, key: f.key || f.name || f.id }))
    : []
}

function fieldOptions(field: any) {
  const raw = Array.isArray(field?.options) ? field.options : []
  return raw.map((opt: any) => {
    if (opt && typeof opt === 'object') {
      const value = opt.value ?? opt.key ?? opt.label ?? opt.title ?? ''
      return { value, label: opt.label ?? opt.title ?? opt.value ?? String(value) }
    }
    return { value: opt, label: String(opt) }
  })
}

function syncEventForms() {
  for (const ev of agentEvents.value) {
    if (ev.event_type !== 'form' || formAnswers[ev.id]) continue
    const answer: Record<string, any> = {}
    for (const field of eventFields(ev)) {
      const type = String(field.type || 'string')
      const def = field.default
      if (type === 'multiselect') answer[field.key] = Array.isArray(def) ? [...def] : []
      else if (type === 'boolean') answer[field.key] = def === true
      else answer[field.key] = def ?? ''
    }
    formAnswers[ev.id] = answer
  }
}

function formatPayload(value: any) {
  try {
    const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
    return text.length > 420 ? `${text.slice(0, 420)}…` : text
  } catch { return '' }
}

async function actEvent(ev: any, action: string, data?: any) {
  if (actingEvent.value) return
  actingEvent.value = ev.id
  try {
    await client.post(`/agent-events/${ev.id}/act`, { action, data })
    agentEvents.value = agentEvents.value.filter((item) => item.id !== ev.id)
    ElMessage.success('已处理')
    window.dispatchEvent(new CustomEvent('omniaide:agent-event'))
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '处理失败')
    await load()
  } finally {
    actingEvent.value = null
  }
}

async function openEventLink(ev: any) {
  const link = ev.payload?.link
  if (!link) return
  try { await client.post(`/agent-events/${ev.id}/act`, { action: 'open' }) } catch { /* ignore */ }
  agentEvents.value = agentEvents.value.filter((item) => item.id !== ev.id)
  if (/^https?:\/\//.test(link)) window.open(link, '_blank')
  else router.push(link)
}

function onAgentEvent() { load() }

async function openNotification(n: any) {
  selected.value = n
  detailVisible.value = true
  if (!n.read) {
    try {
      await client.put(`/notifications/${n.id}/read`)
      n.read = true
      unreadCount.value = Math.max(0, unreadCount.value - 1)
      window.dispatchEvent(new CustomEvent('omniaide:notification'))
    } catch { /* ignore */ }
  }
}

function openLink() {
  const link = selected.value?.link
  if (!link) return
  if (/^https?:\/\//.test(link)) window.open(link, '_blank')
  else router.push(link)
}

async function runAction(n: any, action: any) {
  try {
    const { data } = await client.post(`/notifications/${n.id}/action`, { action: action.key })
    if (data?.proposal) {
      ElMessage.success('已处理提案')
      router.push('/cognition')
    } else if (data?.todo_id) ElMessage.success('已完成待办')
    else if (data?.scheduled_at) ElMessage.success('已稍后提醒')
    else if (data?.link) {
      if (/^https?:\/\//.test(data.link)) window.open(data.link, '_blank')
      else router.push(data.link)
    }
    window.dispatchEvent(new CustomEvent('omniaide:notification'))
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '操作失败')
  }
}

async function markAllRead() {
  await client.put('/notifications/read-all')
  unreadCount.value = 0
  window.dispatchEvent(new CustomEvent('omniaide:notification'))
  await load()
}

onMounted(() => { load(); window.addEventListener('omniaide:agent-event', onAgentEvent) })
onUnmounted(() => window.removeEventListener('omniaide:agent-event', onAgentEvent))
</script>

<style scoped>
.notifications-page { max-width: 900px; margin: 0 auto; }
.notif-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.notif-header .sub { margin: 4px 0 0; font-size: 12px; color: #909399; }
.header-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 60px 0; color: #b0b5bd; }
.empty p { margin: 0; font-size: 13px; }
.notif-row {
  display: flex; align-items: flex-start; gap: 10px; padding: 14px 18px;
  border-bottom: 1px solid #f0f2f5; cursor: pointer; transition: background .15s;
}
.notif-row:last-child { border-bottom: none; }
.notif-row:hover { background: #f7f9fc; }
.notif-row.unread { background: #f5f9ff; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #409eff; margin-top: 7px; flex-shrink: 0; }
.notif-main { flex: 1; min-width: 0; }
.notif-title { font-size: 14px; font-weight: 600; color: #2c3550; }
.notif-body { font-size: 13px; color: #606266; margin-top: 4px; word-break: break-word; }
.notif-actions { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
.notif-meta { font-size: 11px; color: #a0a4ad; margin-top: 6px; }
@media (max-width: 600px) {
  .notif-header { flex-direction: column; align-items: stretch; }
  .header-actions { justify-content: flex-start; }
  .notif-row { padding: 12px 14px; }
}

.events-section { display: flex; flex-direction: column; gap: 12px; margin-bottom: 18px; }
.events-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.events-head h3 { margin: 0; font-size: 16px; font-weight: 700; color: #1f2937; }
.events-sub { font-size: 12px; color: #909399; }
.event-list { display: flex; flex-direction: column; gap: 10px; }
.event-card { padding: 14px 16px; display: flex; flex-direction: column; gap: 8px; }
.event-card.permission, .event-card.form { border-color: #c7d2fe; }
.event-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.event-title-wrap { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
.event-type { font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 6px; background: #eef2ff; color: #4f46e5; flex-shrink: 0; }
.event-type.approval { background: #fff7ed; color: #ea580c; }
.event-type.task_completed { background: #ecfdf5; color: #059669; }
.event-type.task_failed { background: #fef2f2; color: #dc2626; }
.event-title { font-size: 13.5px; font-weight: 650; color: #1f2937; line-height: 1.45; }
.event-time { font-size: 11px; color: #a0a4ad; flex-shrink: 0; }
.event-body { font-size: 12.5px; line-height: 1.65; color: #606266; white-space: pre-wrap; word-break: break-word; }
.event-args { font-size: 11px; line-height: 1.55; font-family: monospace; color: #64748b; background: #f8fafc; border: 1px solid #eef1f6; border-radius: 8px; padding: 8px 10px; white-space: pre-wrap; word-break: break-word; max-height: 140px; overflow: auto; }
.event-resources { display: flex; flex-wrap: wrap; gap: 6px; }
.event-resources code { font-size: 11px; background: #f1f5f9; color: #475569; border-radius: 5px; padding: 2px 6px; }
.event-form { display: flex; flex-direction: column; gap: 9px; padding: 10px 12px; border: 1px solid #eef1f6; border-radius: 10px; background: #fafbfd; }
.event-field { display: flex; flex-direction: column; gap: 4px; }
.event-field label { font-size: 11.5px; font-weight: 600; color: #475569; }
.event-task-extra { display: flex; gap: 12px; flex-wrap: wrap; font-size: 11px; color: #9aa3b2; }
.event-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-top: 2px; }
.event-actions :deep(.el-button + .el-button) { margin-left: 0; }
</style>
