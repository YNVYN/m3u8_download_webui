<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import { api, type Capture } from '../api'
import { refreshCaptures, state, toast } from '../store'
import { formatBytes, formatDuration, kindLabel, relativeTime, resolutionLabel } from '../utils'

const router = useRouter()
const serverOrigin = computed(() => window.location.origin)
const confirming = ref<string>('')

onMounted(refreshCaptures)

async function copy(text: string, label = '已复制') {
  try {
    await navigator.clipboard.writeText(text)
    toast(label, 'ok', 1600)
  } catch {
    toast('复制失败，请手动选择', 'warn')
  }
}

function download(c: Capture) {
  router.push({
    path: '/',
    query: {
      url: c.url,
      title: c.title || c.page_title || '',
      name: c.save_name || c.title || c.page_title || '',
      capture: c.id,
    },
  })
}

async function remove(c: Capture) {
  if (confirming.value !== c.id) {
    confirming.value = c.id
    setTimeout(() => (confirming.value = ''), 3000)
    return
  }
  await api.deleteCapture(c.id)
  state.captures = state.captures.filter((x) => x.id !== c.id)
  confirming.value = ''
}

async function clearAll() {
  await api.clearCaptures()
  state.captures = []
  toast('已清空捕获记录', 'ok')
}

function topVariants(c: Capture) {
  const list = [...(c.variants || [])].sort((a, b) => (b.height || 0) - (a.height || 0))
  const seen = new Set<string>()
  return list.filter((v) => {
    const key = v.resolution || v.name || String(v.bandwidth)
    if (seen.has(key)) return false
    seen.add(key)
    return true
  }).slice(0, 3)
}
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div>
        <h1>捕获中心</h1>
        <p class="page-sub">浏览器插件嗅探到的媒体资源会实时推送到这里，并自动解析清晰度与时长</p>
      </div>
      <button v-if="state.captures.length" class="btn btn-ghost btn-sm" @click="clearAll">清空记录</button>
    </header>

    <section class="setup card">
      <div class="setup-main">
        <div class="setup-icon"><Icon name="capture" :size="20" /></div>
        <div>
          <h2>把浏览器里播放的视频抓过来</h2>
          <p>装上 <b>M3U8 Studio Catcher</b> 扩展，在网页上播放视频时点击图标，即可看到每一档清晰度、码率和时长，一键推送到本服务。</p>
        </div>
      </div>
      <div class="setup-actions">
        <div class="addr">
          <span class="addr-label">服务器地址</span>
          <code class="mono">{{ serverOrigin }}</code>
        </div>
        <button class="btn btn-ghost btn-sm" @click="copy(serverOrigin, '服务器地址已复制')">
          <Icon name="copy" :size="14" /> 复制
        </button>
        <a class="btn btn-quiet btn-sm" href="/api/extension.zip" download>
          <Icon name="download" :size="14" /> 下载扩展
        </a>
      </div>
    </section>

    <div v-if="!state.captures.length" class="empty card">
      <div class="empty-icon"><Icon name="wifi" :size="24" /></div>
      <h2>还没有收到捕获</h2>
      <p>安装扩展后，在任意视频页面点一下扩展图标即可；也可以在「新建下载」里直接粘贴地址。</p>
      <router-link to="/" class="btn btn-primary btn-sm"><Icon name="plus" :size="15" /> 直接粘贴链接</router-link>
    </div>

    <div v-else class="cap-grid">
      <article v-for="c in state.captures" :key="c.id" class="cap card">
        <div class="cap-top">
          <span class="chip chip-accent">{{ kindLabel(c.kind) }}</span>
          <span v-if="c.is_live" class="chip chip-warn">直播</span>
          <span v-if="c.status === 'analyzing'" class="chip">解析中…</span>
          <span v-if="c.status === 'error'" class="chip chip-danger">解析失败</span>
          <span class="spacer" />
          <span class="faint time">{{ relativeTime(c.created_at) }}</span>
        </div>

        <h3
          class="cap-title ellipsis"
          :title="c.title && c.save_name && c.title !== c.save_name ? `${c.save_name}（原标题：${c.title}）` : c.save_name || c.title || c.page_title"
        >
          {{ c.save_name || c.title || c.page_title || '未命名资源' }}
        </h3>
        <div class="cap-page ellipsis faint" :title="c.page_url">{{ c.page_title || c.page_url || c.url }}</div>

        <div class="cap-stats">
          <div class="cap-stat">
            <span class="cap-label">时长</span>
            <b class="mono">{{ formatDuration(c.duration) }}</b>
          </div>
          <div class="cap-stat">
            <span class="cap-label">清晰度</span>
            <b>{{ topVariants(c)[0] ? resolutionLabel(topVariants(c)[0]) : '—' }}</b>
          </div>
          <div class="cap-stat">
            <span class="cap-label">最高体积</span>
            <b class="mono">{{ formatBytes(topVariants(c)[0]?.size_estimate) }}</b>
          </div>
        </div>

        <div class="cap-variants">
          <span v-for="v in topVariants(c)" :key="v.resolution || v.name" class="v-pill">
            {{ resolutionLabel(v) }}
            <em v-if="v.frame_rate">{{ Math.round(v.frame_rate) }}fps</em>
          </span>
          <span v-if="c.status === 'error'" class="cap-error ellipsis">{{ c.error }}</span>
        </div>

        <div class="cap-actions">
          <button class="btn btn-primary btn-sm" @click="download(c)">
            <Icon name="download" :size="14" /> 去下载
          </button>
          <button class="btn btn-ghost btn-sm" @click="copy(c.url, '流地址已复制')">复制地址</button>
          <span class="spacer" />
          <button class="btn-icon" :class="{ 'danger-hint': confirming === c.id }" @click="remove(c)">
            <Icon name="trash" :size="15" />
          </button>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.page {
  max-width: 1080px;
  margin: 0 auto;
}
.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}
.page-sub {
  color: var(--muted);
  font-size: 13px;
  margin-top: 6px;
}

.setup {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 13px;
  padding: 18px 20px;
  margin-bottom: 18px;
  background: radial-gradient(500px 180px at 0% 0%, var(--accent-soft), transparent 70%), var(--panel);
}
.setup-main {
  display: flex;
  gap: 13px;
  align-items: flex-start;
}
.setup-icon {
  width: 38px;
  height: 38px;
  border-radius: 11px;
  display: grid;
  place-items: center;
  color: var(--accent-text);
  background: var(--accent-soft);
  border: 1px solid var(--accent-line);
  flex: none;
}
.setup h2 {
  font-size: 14.5px;
  margin-bottom: 4px;
}
.setup p {
  font-size: 12.5px;
  color: var(--muted);
  line-height: 1.6;
}
.setup-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 13px;
  border-top: 1px solid var(--line);
}
.addr {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 6px 11px;
  border-radius: 9px;
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid var(--line);
  margin-right: 4px;
}
.addr-label {
  font-size: 10px;
  color: var(--faint);
}
.addr code {
  font-size: 12px;
  color: var(--accent-text);
}

.cap-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
  gap: 12px;
}
.cap {
  padding: 15px 16px;
  display: flex;
  flex-direction: column;
  gap: 9px;
  transition: border-color 0.16s, transform 0.16s var(--ease);
}
.cap:hover {
  border-color: var(--line-strong);
  transform: translateY(-1px);
}
.cap-top {
  display: flex;
  align-items: center;
  gap: 6px;
}
.time {
  font-size: 11px;
}
.cap-title {
  font-size: 13.5px;
  font-weight: 570;
}
.cap-page {
  font-size: 11.5px;
  margin-top: -4px;
}
.cap-stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1px;
  background: var(--line);
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
  margin-top: 2px;
}
.cap-stat {
  background: var(--surface);
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.cap-label {
  font-size: 10.5px;
  color: var(--faint);
}
.cap-stat b {
  font-size: 13px;
  font-weight: 600;
}
.cap-variants {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
}
.v-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 7px;
  font-size: 11px;
  font-weight: 560;
  color: var(--accent-text);
  background: var(--accent-soft);
  border: 1px solid var(--accent-line);
}
.v-pill em {
  font-style: normal;
  color: var(--faint);
  font-size: 10px;
}
.cap-error {
  font-size: 11px;
  color: var(--danger);
}
.cap-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 3px;
}
.danger-hint {
  color: var(--danger);
  background: var(--danger-soft);
}

.empty {
  padding: 56px 24px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 9px;
}
.empty-icon {
  width: 50px;
  height: 50px;
  border-radius: 15px;
  display: grid;
  place-items: center;
  color: var(--accent-text);
  background: var(--accent-soft);
  border: 1px solid var(--accent-line);
  margin-bottom: 3px;
}
.empty p {
  color: var(--muted);
  font-size: 12.5px;
  max-width: 460px;
  margin-bottom: 4px;
}

@media (max-width: 760px) {
  .page-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 10px;
    margin-bottom: 16px;
  }
  .setup {
    padding: 14px;
    gap: 11px;
  }
  .setup h2 {
    font-size: 14px;
  }
  .setup-actions {
    gap: 6px;
  }
  .addr {
    width: 100%;
    margin-right: 0;
  }
  .cap-grid {
    grid-template-columns: 1fr;
  }
  .cap {
    padding: 13px 14px;
  }
  .cap-stats {
    grid-template-columns: repeat(3, 1fr);
  }
  .cap-stat {
    padding: 7px 8px;
  }
  .cap-stat b {
    font-size: 12.5px;
  }
  .empty {
    padding: 40px 18px;
  }
}

</style>
