<template>
  <node-view-wrapper class="canvas-board" :class="{ selected }" contenteditable="false">
    <div class="canvas-board-head">
      <span class="canvas-board-title">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2">
          <rect x="3" y="3" width="7" height="7" rx="1.5" />
          <rect x="14" y="14" width="7" height="7" rx="1.5" />
          <path d="M10 6.5h4a3.5 3.5 0 0 1 3.5 3.5v4" />
          <path d="M6.5 10v4A3.5 3.5 0 0 0 10 17.5h4" />
        </svg>
        画布
      </span>
      <span class="canvas-board-hint">流程图 · 脑图 · 手写</span>
      <span class="canvas-board-actions">
        <button type="button" class="cb-btn" :disabled="!boardReady" :title="boardReady ? '' : '画布加载中'" @click="generateMindMap">脑图</button>
        <button type="button" class="cb-btn" :disabled="!boardReady" :title="boardReady ? '' : '画布加载中'" @click="clearBoard">清空</button>
        <button type="button" class="cb-btn danger" @click="removeBoard">删除</button>
      </span>
    </div>
    <div class="canvas-board-body">
      <component
        v-if="!loadError"
        :is="ExcalidrawBoard"
        :key="boardKey"
        ref="boardRef"
        :model-value="data"
        @update:model-value="onUpdate"
        @ready="boardReady = true"
      />
      <div v-else class="canvas-board-error">
        <div class="canvas-board-error-title">画布加载失败</div>
        <div class="canvas-board-error-text">{{ loadError }}</div>
        <button type="button" class="cb-btn" @click="retryLoad">重试</button>
      </div>
    </div>
  </node-view-wrapper>
</template>

<script setup lang="ts">
import { defineAsyncComponent, onErrorCaptured, ref, watch } from 'vue'
import { NodeViewWrapper, nodeViewProps } from '@tiptap/vue-3'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps(nodeViewProps)

const CanvasLoading = {
  template: '<div class="canvas-board-loading"><span class="canvas-board-spinner"></span>正在加载画布（首次约 3MB）…</div>',
}

const loadError = ref('')
const boardKey = ref(0)
const boardReady = ref(false)

const ExcalidrawBoard = defineAsyncComponent({
  loader: () => import('./ExcalidrawBoard.vue'),
  loadingComponent: CanvasLoading,
  delay: 0,
  timeout: 15000,
  onError(error, _retry, fail) {
    loadError.value = String((error as any)?.message || error || '未知错误')
    fail()
  },
})

onErrorCaptured((error) => {
  loadError.value = String((error as any)?.message || error || '未知错误')
  return false
})

function retryLoad(): void {
  loadError.value = ''
  boardReady.value = false
  boardKey.value += 1
}

const data = ref(String(props.node?.attrs?.data || '{"elements":[]}'))
const boardRef = ref<any>(null)

watch(() => props.node?.attrs?.data, (value) => {
  const next = String(value || '')
  if (next && next !== data.value) data.value = next
})

function onUpdate(value: string): void {
  if (!value) return
  data.value = value
  props.updateAttributes({ data: value })
}

function removeBoard(): void {
  props.deleteNode()
}

function clearBoard(): void {
  if ((boardRef.value?.elementCount?.() || 0) === 0) return
  ElMessageBox.confirm('清空当前画布上的所有内容？', '清空画布', {
    type: 'warning',
    confirmButtonText: '清空',
    cancelButtonText: '取消',
  }).then(() => {
    boardRef.value?.clearBoard?.()
    ElMessage.success('已清空画布')
  }).catch(() => { /* cancelled */ })
}

function generateMindMap(): void {
  const hasContent = (boardRef.value?.elementCount?.() || 0) > 0
  const run = (text: string) => {
    const ok = boardRef.value?.addMindMap?.(text)
    if (ok) ElMessage.success('已生成脑图')
    else ElMessage.error('生成失败，请检查大纲格式')
  }
  ElMessageBox.prompt(
    '每行一个主题，用缩进（2 个空格）或 # 标题表示层级。第一行是中心主题。',
    '从大纲生成脑图',
    {
      inputType: 'textarea',
      inputValue: '中心主题\n  分支 A\n    要点 1\n    要点 2\n  分支 B\n    要点 3',
      inputPlaceholder: '中心主题\n  分支 A\n    子主题',
      confirmButtonText: '生成',
      cancelButtonText: '取消',
    },
  ).then(({ value }) => {
    if (!String(value || '').trim()) {
      ElMessage.warning('请先输入大纲')
      return
    }
    if (hasContent) {
      ElMessageBox.confirm('画布上已有内容，生成脑图会替换当前内容，继续？', '替换画布', {
        type: 'warning',
        confirmButtonText: '替换',
        cancelButtonText: '取消',
      }).then(() => run(String(value))).catch(() => { /* cancelled */ })
    } else {
      run(String(value))
    }
  }).catch(() => { /* cancelled */ })
}
</script>

<style scoped>
.canvas-board {
  margin: 16px 0;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  overflow: hidden;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .04);
}
.canvas-board.selected {
  border-color: #a5b4fc;
  box-shadow: 0 0 0 3px rgba(99, 102, 241, .12);
}
.canvas-board-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-bottom: 1px solid #eef2f7;
  background: #f8fafc;
}
.canvas-board-title {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 650;
  color: #334155;
}
.canvas-board-hint {
  font-size: 11px;
  color: #94a3b8;
}
.canvas-board-actions {
  display: flex;
  gap: 4px;
  margin-left: auto;
}
.cb-btn {
  border: 1px solid #e2e8f0;
  background: #fff;
  color: #475569;
  border-radius: 6px;
  padding: 3px 9px;
  font-size: 11.5px;
  cursor: pointer;
}
.cb-btn:hover { border-color: #c7d2fe; color: #4338ca; background: #eef2ff; }
.cb-btn.danger:hover { border-color: #fecaca; color: #dc2626; background: #fef2f2; }
.canvas-board-body {
  height: 520px;
  position: relative;
}
.canvas-board-loading {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
  font-size: 13px;
}
.cb-btn:disabled { opacity: .45; cursor: not-allowed; }
.canvas-board-spinner {
  width: 14px; height: 14px; margin-right: 8px;
  border: 2px solid #c7d2fe; border-top-color: #6366f1;
  border-radius: 50%; display: inline-block;
  animation: cb-spin .8s linear infinite;
}
@keyframes cb-spin { to { transform: rotate(360deg); } }
.canvas-board-error {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 20px;
  color: #b91c1c;
  background: #fef2f2;
}
.canvas-board-error-title { font-size: 13px; font-weight: 600; }
.canvas-board-error-text { font-size: 12px; color: #7f1d1d; word-break: break-all; text-align: center; max-width: 520px; }
@media (max-width: 768px) {
  .canvas-board-body { height: 62vh; }
  .canvas-board-hint { display: none; }
}
</style>
