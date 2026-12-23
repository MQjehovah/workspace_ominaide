<template>
  <el-popover
    v-model:visible="visible"
    placement="bottom-end"
    :width="340"
    trigger="click"
    popper-class="proposal-reply-popover"
    :show-arrow="false"
  >
    <template #reference>
      <el-button link type="primary" size="small" :icon="ChatDotRound">
        回复<span v-if="thread.length"> ({{ thread.length }})</span>
      </el-button>
    </template>

    <div class="reply-pop">
      <div class="reply-pop-hd">
        <span class="reply-pop-title">回复提案</span>
        <span class="reply-pop-sub">助手会结合提案内容直接处理</span>
      </div>

      <div v-if="thread.length" class="reply-thread">
        <div
          v-for="(item, index) in thread"
          :key="index"
          class="reply-msg"
          :class="item.role === 'user' ? 'user' : 'assistant'"
        >
          <span class="reply-role">{{ item.role === 'user' ? '我' : '助手' }}</span>
          <div class="reply-content">{{ item.content }}</div>
        </div>
      </div>
      <div v-else class="reply-empty">告诉助手你想怎么处理这条提案</div>

      <el-input
        v-model="text"
        type="textarea"
        :autosize="{ minRows: 2, maxRows: 4 }"
        resize="none"
        placeholder="例如：改成明天下午 3 点提醒我"
        @keydown.ctrl.enter.prevent="send"
        @keydown.meta.enter.prevent="send"
      />
      <div class="reply-pop-actions">
        <span class="reply-hint">Ctrl / ⌘ + Enter 发送</span>
        <el-button
          type="primary"
          size="small"
          :loading="sending"
          :disabled="!text.trim()"
          @click="send"
        >
          发送
        </el-button>
      </div>
    </div>
  </el-popover>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChatDotRound } from '@element-plus/icons-vue'
import { ElMessage, ElNotification } from 'element-plus'
import client from '@/api/client'

const props = defineProps<{ proposal: any }>()
const emit = defineEmits<{ (e: 'updated', proposal: any): void }>()

const visible = ref(false)
const text = ref('')
const sending = ref(false)

const thread = computed<any[]>(() => {
  const list = props.proposal?.thread || props.proposal?.feedback?.thread || []
  return Array.isArray(list) ? list : []
})

async function send() {
  const message = text.value.trim()
  if (!message || sending.value) return
  sending.value = true
  try {
    const { data } = await client.post(`/proposals/${props.proposal.id}/reply`, { message })
    text.value = ''
    const reply =
      data?.reply ||
      data?.proposal?.thread?.[data.proposal.thread.length - 1]?.content ||
      ''
    if (reply) {
      ElNotification({
        title: '助手已处理提案',
        message: reply,
        type: 'success',
        duration: 7000,
      })
    }
    if (data?.proposal) {
      emit('updated', data.proposal)
    } else if (data?.thread) {
      emit('updated', { ...props.proposal, thread: data.thread })
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '发送失败')
  } finally {
    sending.value = false
  }
}
</script>

<style scoped>
.reply-pop {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.reply-pop-hd {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.reply-pop-title {
  font-size: 13px;
  font-weight: 700;
  color: #2c3550;
}
.reply-pop-sub {
  font-size: 11px;
  color: #909399;
}
.reply-thread {
  max-height: 220px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 8px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #eef0f4;
}
.reply-msg {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12px;
  line-height: 1.55;
}
.reply-role {
  flex-shrink: 0;
  border-radius: 5px;
  padding: 1px 5px;
  font-size: 10px;
  font-weight: 700;
  background: #eef2ff;
  color: #4f46e5;
}
.reply-msg.assistant .reply-role {
  background: #eef2f7;
  color: #64748b;
}
.reply-content {
  min-width: 0;
  white-space: pre-wrap;
  word-break: break-word;
  color: #4b5563;
}
.reply-msg.user .reply-content {
  color: #2c3550;
  font-weight: 500;
}
.reply-empty {
  padding: 10px 8px;
  border-radius: 8px;
  background: #f8fafc;
  color: #909399;
  font-size: 12px;
  text-align: center;
}
.reply-pop :deep(.el-textarea__inner) {
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.55;
  padding: 7px 9px;
}
.reply-pop-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.reply-hint {
  font-size: 10.5px;
  color: #b0b5bd;
}
</style>

<style>
.proposal-reply-popover.el-popover {
  border-radius: 12px;
  padding: 12px;
  max-width: calc(100vw - 24px);
  box-shadow: 0 14px 40px -12px rgba(30, 41, 59, .28);
}
</style>
