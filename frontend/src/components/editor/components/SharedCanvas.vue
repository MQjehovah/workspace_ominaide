<template>
  <div class="shared-canvas">
    <component :is="Board" :model-value="data" readonly />
  </div>
</template>

<script setup lang="ts">
import { defineAsyncComponent } from 'vue'

defineProps<{ data: string }>()
const Board = defineAsyncComponent(() => import('@/components/editor/components/ExcalidrawBoard.vue'))
</script>

<style scoped>
.shared-canvas {
  height: 460px;
  border: 1px solid #e5eaf1;
  border-radius: 12px;
  overflow: hidden;
  margin: 14px 0;
  background: #fff;
}
@media (max-width: 768px) {
  .shared-canvas { height: 60vh; }
}
</style>
