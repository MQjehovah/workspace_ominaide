<template>
  <div class="proposal-reply">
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
    <div class="reply-input-row">
      <el-input
        v-model="text"
        type="textarea"
        :autosize="{ minRows: 1, maxRows: 4 }"
        resize="none"
        placeholder="回复提案，让助手直接处理…"
        @keydown.ctrl.enter.prevent="send"
        @keydown.meta.enter.prevent="send"
      />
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
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import client from '@/api/client'

const props = defineProps<{ proposal: any }>()
const emit = defineEmits<{ (e: 'updated', proposal: any): void }>()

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
.proposal-reply {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed #e6e8ef;
  width: 100%;
}
.reply-thread {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-bottom: 7px;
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
  background: #f1f5f9;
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
.reply-input-row {
  display: flex;
  align-items: flex-end;
  gap: 6px;
}
.reply-input-row :deep(.el-textarea) {
  flex: 1;
}
.reply-input-row :deep(.el-textarea__inner) {
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.5;
  padding: 6px 9px;
}
</style>
