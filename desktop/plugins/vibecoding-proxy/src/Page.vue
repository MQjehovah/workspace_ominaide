<template>
  <div class="vibe-page">
    <header class="vibe-header">
      <div class="vibe-title">
        <h1>VibeCoding</h1>
        <p>按项目组织编程会话 · 本机与跨设备</p>
      </div>
    </header>

    <SessionsPanel :execute="execute" :projects="projects" />
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import SessionsPanel from './SessionsPanel.vue'

const { execute } = defineProps<{ data: any; execute: Function; close: Function }>()

const projects = ref<any[]>([])

async function loadProjects() {
  projects.value = (await execute('getProjects').catch(() => [])) || []
}

onMounted(loadProjects)
</script>

<style scoped>
.vibe-page {
  padding: 14px 16px;
  font-family: 'Segoe UI', sans-serif;
  color: #1e293b;
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.vibe-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
  flex-shrink: 0;
}
.vibe-title h1 {
  font-size: 20px;
  font-weight: 700;
  margin: 0 0 3px;
}
.vibe-title p {
  margin: 0;
  font-size: 11px;
  color: #94a3b8;
}
</style>
