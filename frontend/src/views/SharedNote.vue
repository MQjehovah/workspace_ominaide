<template>
  <div class="share-page">
    <div class="share-shell">
      <div v-if="loading" class="share-state">
        <span class="share-spinner"></span> 正在打开分享的笔记…
      </div>
      <div v-else-if="error" class="share-state error">
        <div class="share-error-icon">🔗</div>
        <div class="share-error-title">{{ error }}</div>
        <div class="share-error-desc">链接可能已过期、被取消分享，或笔记已被删除。</div>
      </div>
      <template v-else-if="note">
        <header class="share-head">
          <div class="share-brand">OmniAide · 笔记分享</div>
          <h1 class="share-title">{{ note.title }}</h1>
          <div class="share-meta">
            <span v-if="note.updated_at">更新于 {{ fmtDate(note.updated_at) }}</span>
            <span v-if="note.views">· {{ note.views }} 次浏览</span>
            <span v-if="note.expires_at">· {{ fmtDate(note.expires_at) }} 过期</span>
            <span class="share-readonly">只读</span>
          </div>
        </header>
        <article class="share-body">
          <template v-for="(seg, i) in segments" :key="i">
            <div v-if="seg.type === 'md'" class="share-md" v-html="renderMarkdown(seg.value)"></div>
            <SharedCanvas v-else :data="seg.value" />
          </template>
          <div v-if="!segments.length" class="share-empty">这篇笔记还没有内容。</div>
        </article>
        <footer class="share-foot">由 OmniAide 分享 · 内容归作者所有</footer>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { apiUrl } from '@/api/base'
import { renderMarkdown } from '@/utils/markdown'
import SharedCanvas from '@/components/editor/components/SharedCanvas.vue'

const route = useRoute()
const loading = ref(true)
const error = ref('')
const note = ref<any>(null)

interface Segment { type: 'md' | 'canvas'; value: string }

const segments = computed<Segment[]>(() => {
  const text = String(note.value?.content || '')
  const out: Segment[] = []
  const re = /```omniaide-canvas\s*\n([\s\S]*?)\n```/g
  let last = 0
  let match: RegExpExecArray | null
  while ((match = re.exec(text)) !== null) {
    if (match.index > last) out.push({ type: 'md', value: text.slice(last, match.index) })
    let raw = (match[1] || '').trim()
    if (raw.startsWith('uri:')) {
      try { raw = decodeURIComponent(raw.slice(4)) } catch { /* keep raw */ }
    }
    out.push({ type: 'canvas', value: raw })
    last = match.index + match[0].length
  }
  if (last < text.length) out.push({ type: 'md', value: text.slice(last) })
  return out.filter(seg => seg.type === 'canvas' || seg.value.trim())
})

function fmtDate(value?: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  if (isNaN(date.getTime())) return ''
  return date.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

async function load(): Promise<void> {
  const token = String(route.params.token || '')
  if (!token) {
    error.value = '分享链接无效'
    loading.value = false
    return
  }
  loading.value = true
  error.value = ''
  try {
    const res = await fetch(apiUrl(`/plugins/notes/shared/${encodeURIComponent(token)}`))
    if (res.status === 404) {
      error.value = '分享链接不存在或已失效'
      return
    }
    if (!res.ok) {
      error.value = `加载失败（${res.status}）`
      return
    }
    note.value = await res.json()
    document.title = `${note.value?.title || '笔记'} · OmniAide`
  } catch (e: any) {
    error.value = e?.message || '网络错误，请稍后再试'
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => route.params.token, load)
</script>

<style scoped>
.share-page {
  min-height: 100vh;
  background: #f4f6fa;
  padding: 28px 16px 48px;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', sans-serif;
  color: #1f2937;
}
.share-shell {
  max-width: 860px;
  margin: 0 auto;
  background: #fff;
  border: 1px solid #e6ebf2;
  border-radius: 16px;
  box-shadow: 0 10px 30px -20px rgba(15, 23, 42, .25);
  padding: 30px 34px 26px;
}
.share-head { border-bottom: 1px solid #eef2f7; padding-bottom: 16px; margin-bottom: 20px; }
.share-brand { font-size: 11.5px; color: #94a3b8; letter-spacing: .04em; text-transform: uppercase; }
.share-title { margin: 8px 0 6px; font-size: 28px; line-height: 1.3; color: #0f172a; }
.share-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; color: #94a3b8; }
.share-readonly { margin-left: 4px; padding: 1px 7px; border-radius: 999px; background: #eef2ff; color: #4338ca; font-size: 10.5px; }
.share-body { min-height: 80px; }
.share-empty { color: #94a3b8; font-size: 14px; padding: 30px 0; text-align: center; }
.share-foot { margin-top: 28px; padding-top: 14px; border-top: 1px solid #eef2f7; font-size: 11.5px; color: #a3adbb; text-align: center; }
.share-state { display: flex; align-items: center; justify-content: center; gap: 10px; padding: 80px 20px; color: #64748b; font-size: 14px; }
.share-state.error { flex-direction: column; text-align: center; }
.share-error-icon { font-size: 34px; }
.share-error-title { font-size: 18px; font-weight: 650; color: #1f2937; }
.share-error-desc { font-size: 13px; color: #94a3b8; }
.share-spinner {
  width: 16px; height: 16px; border-radius: 50%;
  border: 2px solid #dbe3f5; border-top-color: #4f46e5;
  animation: share-spin .7s linear infinite;
}
@keyframes share-spin { to { transform: rotate(360deg); } }

.share-md { font-size: 15px; line-height: 1.8; word-break: break-word; }
.share-md :deep(p) { margin: 0 0 12px; }
.share-md :deep(p:last-child) { margin-bottom: 0; }
.share-md :deep(h1), .share-md :deep(h2), .share-md :deep(h3), .share-md :deep(h4) {
  margin: 22px 0 10px; line-height: 1.35; font-weight: 650; color: #0f172a;
}
.share-md :deep(h1) { font-size: 24px; }
.share-md :deep(h2) { font-size: 20px; }
.share-md :deep(h3) { font-size: 17px; }
.share-md :deep(h4) { font-size: 15.5px; }
.share-md :deep(ul), .share-md :deep(ol) { margin: 8px 0 12px; padding-left: 24px; }
.share-md :deep(li) { margin: 3px 0; }
.share-md :deep(li::marker) { color: #818cf8; }
.share-md :deep(blockquote) {
  margin: 12px 0; padding: 8px 14px; border-left: 3px solid #c7d2fe;
  background: #f8fafc; border-radius: 0 8px 8px 0; color: #64748b;
}
.share-md :deep(code) {
  font-family: 'SFMono-Regular', Consolas, monospace; font-size: 12.5px;
  background: #eef2ff; color: #4338ca; padding: 1px 6px; border-radius: 5px;
}
.share-md :deep(pre) {
  margin: 12px 0; padding: 12px 14px; border-radius: 10px;
  background: #0f172a; color: #e2e8f0; overflow-x: auto; font-size: 12.5px; line-height: 1.6;
}
.share-md :deep(pre code) { background: transparent; color: inherit; padding: 0; }
.share-md :deep(table) { width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 13px; display: block; overflow-x: auto; }
.share-md :deep(th), .share-md :deep(td) { border: 1px solid #e5e7eb; padding: 7px 10px; text-align: left; }
.share-md :deep(th) { background: #f8fafc; font-weight: 600; }
.share-md :deep(img) { max-width: 100%; border-radius: 10px; }
.share-md :deep(a) { color: #4f46e5; text-decoration: underline; text-underline-offset: 2px; }
.share-md :deep(hr) { border: none; border-top: 1px solid #e5e7eb; margin: 18px 0; }
.share-md :deep(.md-math-block) { margin: 12px 0; overflow-x: auto; overflow-y: hidden; }

@media (max-width: 768px) {
  .share-page { padding: 12px 8px calc(24px + env(safe-area-inset-bottom)); }
  .share-shell { padding: 18px 14px 16px; border-radius: 14px; }
  .share-title { font-size: 21px; }
  .share-md { font-size: 15px; line-height: 1.75; }
  .share-md :deep(h1) { font-size: 21px; }
  .share-md :deep(h2) { font-size: 18px; }
  .share-md :deep(h3) { font-size: 16px; }
  .share-md :deep(ul), .share-md :deep(ol) { padding-left: 20px; }
}
</style>
