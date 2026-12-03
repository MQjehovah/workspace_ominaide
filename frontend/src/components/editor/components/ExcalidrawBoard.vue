<template>
  <div ref="host" class="exc-board"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { createRoot, type Root } from 'react-dom/client'
import { createElement } from 'react'
import { Excalidraw, convertToExcalidrawElements } from '@excalidraw/excalidraw'
import '@excalidraw/excalidraw/index.css'

const props = defineProps<{ modelValue: string; readonly?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string]; ready: [] }>()

const host = ref<HTMLElement | null>(null)
let root: Root | null = null
let api: any = null
let saveTimer: ReturnType<typeof setTimeout> | null = null
let lastEmitted = ''
let applyingExternal = false
let ready = false

function parseScene(value: string): { elements: any[]; appState: Record<string, any> } {
  try {
    const data = JSON.parse(value || '{}')
    return {
      elements: Array.isArray(data?.elements) ? data.elements : [],
      appState: data?.appState && typeof data.appState === 'object' ? data.appState : {},
    }
  } catch {
    return { elements: [], appState: {} }
  }
}

function sceneAppState(appState: any): Record<string, any> {
  return {
    viewBackgroundColor: appState?.viewBackgroundColor || '#ffffff',
    gridSize: appState?.gridSize ?? null,
    scrollX: appState?.scrollX ?? 0,
    scrollY: appState?.scrollY ?? 0,
    zoom: appState?.zoom ? { value: appState.zoom.value } : { value: 1 },
  }
}

function serialize(elements: any[], appState: any): string {
  return JSON.stringify({ elements, appState: sceneAppState(appState) })
}

function emitChange(elements: any[], appState: any): void {
  if (applyingExternal || !ready || props.readonly) return
  const json = serialize(elements, appState)
  if (json === lastEmitted) return
  lastEmitted = json
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(() => emit('update:modelValue', json), 500)
}

onMounted(() => {
  if (!host.value) return
  const scene = parseScene(props.modelValue)
  lastEmitted = serialize(scene.elements, scene.appState)
  root = createRoot(host.value)
  root.render(createElement(Excalidraw as any, {
    initialData: {
      elements: scene.elements,
      appState: {
        ...scene.appState,
        showWelcomeScreen: false,
        viewBackgroundColor: scene.appState.viewBackgroundColor || '#ffffff',
      },
      scrollToContent: scene.elements.length > 0,
    },
    langCode: 'zh-CN',
    viewModeEnabled: !!props.readonly,
    excalidrawAPI: (instance: any) => {
      api = instance
      ready = true
      emit('ready')
    },
    onChange: (elements: any[], appState: any) => emitChange(elements, appState),
    UIOptions: props.readonly ? {} : {
      canvasActions: {
        loadScene: false,
        saveToActiveFile: false,
        saveAsImage: false,
        export: false,
        toggleTheme: false,
      },
    },
  }))
})

onBeforeUnmount(() => {
  if (saveTimer) clearTimeout(saveTimer)
  root?.unmount()
  root = null
  api = null
})

// Keep the canvas in sync when the document changes outside the canvas (undo,
// version restore, or another client).
watch(() => props.modelValue, (value) => {
  if (!api || !value) return
  if (value === lastEmitted) return
  const scene = parseScene(value)
  applyingExternal = true
  try {
    api.updateScene({ elements: scene.elements })
  } finally {
    setTimeout(() => { applyingExternal = false }, 30)
  }
})

interface OutlineNode {
  text: string
  level: number
  children: OutlineNode[]
  __id?: string
  __x?: number
  __y?: number
}

function parseOutline(text: string): OutlineNode[] {
  const lines = String(text || '').split('\n').filter(line => line.trim())
  const items: OutlineNode[] = lines.map((line) => {
    const heading = line.match(/^(#{1,6})\s+(.*)$/)
    if (heading) {
      return { text: heading[2].trim(), level: heading[1].length - 1, children: [] }
    }
    const bullet = line.match(/^(\s*)[-*+]\s+(.*)$/)
    const indent = (bullet ? bullet[1] : line.match(/^\s*/)?.[0] || '').replace(/\t/g, '  ').length
    const body = (bullet ? bullet[2] : line).trim()
    return { text: body, level: Math.floor(indent / 2), children: [] }
  })
  if (!items.length) return []

  const roots: OutlineNode[] = []
  const stack: OutlineNode[] = []
  for (const item of items) {
    while (stack.length && stack[stack.length - 1].level >= item.level) stack.pop()
    const parent = stack[stack.length - 1]
    if (parent) parent.children.push(item)
    else roots.push(item)
    stack.push(item)
  }

  // The first top-level line is the central topic; other top-level lines become
  // its branches (like pressing Enter in a mind-map tool).
  if (roots.length > 1) {
    const root: OutlineNode = { text: roots[0].text, level: 0, children: [] }
    root.children.push(...roots[0].children)
    for (const item of roots.slice(1)) root.children.push(item)
    return [root]
  }
  return roots
}

/** Generate an Excalidraw mind map from an outline and replace the scene. */
function addMindMap(text: string): boolean {
  if (!api) return false
  const roots = parseOutline(text)
  if (!roots.length) return false

  const nodeWidth = 190
  const nodeHeight = 54
  const xGap = 300
  const leafGap = 92
  const palette = [
    { bg: '#4f46e5', stroke: '#4338ca', text: '#ffffff' },
    { bg: '#eef2ff', stroke: '#818cf8', text: '#1e293b' },
    { bg: '#f8fafc', stroke: '#cbd5e1', text: '#334155' },
    { bg: '#ffffff', stroke: '#cbd5e1', text: '#334155' },
  ]
  const skeleton: any[] = []
  let seq = 0
  let cursorY = 0

  function layout(node: OutlineNode, depth: number): { y: number } {
    seq += 1
    node.__id = `mm-${seq}`
    node.__x = depth * xGap
    if (!node.children.length) {
      node.__y = cursorY
      cursorY += leafGap
      return { y: node.__y }
    }
    const children = node.children.map(child => layout(child, depth + 1))
    node.__y = (children[0].y + children[children.length - 1].y) / 2
    return { y: node.__y }
  }

  function collect(node: OutlineNode, depth: number): void {
    const style = palette[Math.min(depth, palette.length - 1)]
    skeleton.push({
      type: 'rectangle',
      id: node.__id,
      x: node.__x,
      y: node.__y,
      width: nodeWidth,
      height: nodeHeight,
      strokeColor: style.stroke,
      backgroundColor: style.bg,
      fillStyle: 'solid',
      strokeWidth: 1.5,
      roundness: { type: 3 },
      label: {
        text: node.text,
        fontSize: depth === 0 ? 17 : 15,
        strokeColor: style.text,
      },
    })
    for (const child of node.children) {
      const sx = (node.__x || 0) + nodeWidth
      const sy = (node.__y || 0) + nodeHeight / 2
      const ex = child.__x || 0
      const ey = (child.__y || 0) + nodeHeight / 2
      skeleton.push({
        type: 'arrow',
        id: `${child.__id}-arrow`,
        x: sx,
        y: sy,
        points: [[0, 0], [ex - sx, ey - sy]],
        strokeColor: '#94a3b8',
        strokeWidth: 1.5,
        endArrowhead: 'arrow',
        start: { id: node.__id },
        end: { id: child.__id },
      })
    }
    for (const child of node.children) collect(child, depth + 1)
  }

  layout(roots[0], 0)
  collect(roots[0], 0)

  try {
    const elements = convertToExcalidrawElements(skeleton, { regenerateIds: false })
    api.updateScene({ elements })
    setTimeout(() => {
      try { api.scrollToContent(elements) } catch { /* ignore */ }
    }, 50)
    return true
  } catch (e) {
    console.error('[canvas] mind map generation failed', e)
    return false
  }
}

function clearBoard(): void {
  if (!api) return
  api.updateScene({ elements: [] })
}

function elementCount(): number {
  try { return api?.getSceneElements?.().length || 0 } catch { return 0 }
}

defineExpose({ addMindMap, clearBoard, getApi: () => api, elementCount })
</script>

<style scoped>
.exc-board {
  width: 100%;
  height: 100%;
  position: relative;
}
.exc-board :deep(.excalidraw) {
  --color-primary: #4f46e5;
  --color-primary-darker: #4338ca;
}
</style>
