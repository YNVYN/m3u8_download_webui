<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import { api, type Task } from '../api'
import { loadLog, refreshTasks, runningTasks, state, toast, totalSpeed } from '../store'
import { etaText, formatBytes, formatBitrate, formatDuration, resolutionLabel, statusMeta, timeString } from '../utils'

const filter = ref<'all' | 'active' | 'done' | 'failed'>('all')
const expanded = ref<Record<string, boolean>>({})
const confirming = ref<Record<string, boolean>>({})
const logEls: Record<string, HTMLElement | null> = {}

const counts = computed(() => {
  const c = { all: state.tasks.length, active: 0, done: 0, failed: 0 }
  for (const t of state.tasks) {
    if (t.status === 'running' || t.status === 'queued' || t.status === 'paused') c.active++
    else if (t.status === 'completed') c.done++
    else if (t.status === 'failed' || t.status === 'canceled') c.failed++
  }
  return c
})

const filtered = computed(() => {
  const list = state.tasks
  if (filter.value === 'active') return list.filter((t) => ['running', 'queued', 'paused'].includes(t.status))
  if (filter.value === 'done') return list.filter((t) => t.status === 'completed')
  if (filter.value === 'failed') return list.filter((t) => ['failed', 'canceled'].includes(t.status))
  return list
})

const aggregate = computed(() => {
  const active = runningTasks.value
  if (!active.length) return 0
  const total = active.reduce((acc, t) => acc + (t.total || 0), 0)
  if (total > 0) {
    const done = active.reduce((acc, t) => acc + (t.downloaded || 0), 0)
    return Math.min(99.9, (done / total) * 100)
  }
  return active.reduce((acc, t) => acc + (t.progress || 0), 0) / active.length
})

onMounted(refreshTasks)

async function toggleLog(task: Task) {
  expanded.value[task.id] = !expanded.value[task.id]
  if (expanded.value[task.id]) {
    if (!state.logs[task.id]) await loadLog(task.id)
    await nextTick()
    scrollLog(task.id)
  }
}

function scrollLog(id: string) {
  const el = logEls[id]
  if (el) el.scrollTop = el.scrollHeight
}

watch(
  () => state.logs,
  () => {
    for (const id of Object.keys(expanded.value)) {
      if (expanded.value[id]) scrollLog(id)
    }
  },
  { deep: true }
)

async function act(task: Task, action: 'pause' | 'resume' | 'cancel') {
  try {
    await api.taskAction(task.id, action)
    toast(action === 'pause' ? '已暂停，可续传' : action === 'resume' ? '已重新排队' : '已取消', 'ok')
  } catch (err: any) {
    toast(err?.message || '操作失败', 'danger')
  }
}

async function remove(task: Task, withFiles = false) {
  if (!confirming.value[task.id] && !withFiles) {
    confirming.value[task.id] = true
    setTimeout(() => (confirming.value[task.id] = false), 3500)
    return
  }
  try {
    await api.deleteTask(task.id, withFiles)
    state.tasks = state.tasks.filter((t) => t.id !== task.id)
    toast(withFiles ? '任务与文件已删除' : '任务已移除', 'ok')
  } catch (err: any) {
    toast(err?.message || '删除失败', 'danger')
  }
}

function mediaUrl(task: Task) {
  if (!task.output_path) return ''
  return '/api/media?path=' + encodeURIComponent(task.output_path)
}

function sizeText(task: Task) {
  if (task.total) return `${formatBytes(task.downloaded)} / ${formatBytes(task.total)}`
  if (task.downloaded) return formatBytes(task.downloaded)
  return ''
}
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div>
        <h1>任务队列</h1>
        <p class="page-sub">实时进度、分片速度与引擎日志，进度可随时暂停续传</p>
      </div>
      <div class="head-chips">
        <span class="chip"><span class="dot" /> {{ runningTasks.length }} 进行中</span>
        <span class="chip">{{ formatBytes(totalSpeed) }}/s</span>
      </div>
    </header>

    <section v-if="state.tasks.length" class="overview card">
      <div class="ov-left">
        <div class="ov-label">总进度</div>
        <div class="ov-value mono" :class="{ idle: !counts.active }">
          <template v-if="counts.active">{{ aggregate.toFixed(0) }}<span>%</span></template>
          <template v-else>空闲</template>
        </div>
      </div>
      <div class="ov-bar">
        <div v-if="counts.active" class="bar">
          <div class="bar-fill" :style="{ width: `${aggregate}%` }" />
        </div>
        <div class="ov-meta">
          <span v-if="counts.active">{{ counts.active }} 个任务在队列</span>
          <span v-else>队列空闲</span>
          <span class="faint">已完成 {{ counts.done }}</span>
          <span v-if="counts.failed" class="fail-text">失败 {{ counts.failed }}</span>
        </div>
      </div>
      <div class="ov-stat">
        <div><b class="mono">{{ formatBytes(totalSpeed) }}</b><span>当前速度</span></div>
      </div>
    </section>

    <div class="toolbar">
      <div class="segmented">
        <button :class="{ active: filter === 'all' }" @click="filter = 'all'">全部 {{ counts.all }}</button>
        <button :class="{ active: filter === 'active' }" @click="filter = 'active'">进行中 {{ counts.active }}</button>
        <button :class="{ active: filter === 'done' }" @click="filter = 'done'">已完成 {{ counts.done }}</button>
        <button :class="{ active: filter === 'failed' }" @click="filter = 'failed'">失败 {{ counts.failed }}</button>
      </div>
      <button class="btn btn-quiet btn-sm" @click="refreshTasks">
        <Icon name="refresh" :size="14" /> 刷新
      </button>
    </div>

    <div v-if="!filtered.length" class="empty card">
      <div class="empty-icon"><Icon name="list" :size="24" /></div>
      <h2>{{ state.tasks.length ? '该分类下暂无任务' : '还没有下载任务' }}</h2>
      <p v-if="!state.tasks.length">去「新建下载」粘贴一个地址，或从浏览器插件一键推送。</p>
      <router-link v-if="!state.tasks.length" to="/" class="btn btn-primary btn-sm">
        <Icon name="plus" :size="15" /> 新建下载
      </router-link>
    </div>

    <div v-else class="task-list">
      <article v-for="t in filtered" :key="t.id" class="task card" :class="`st-${t.status}`">
        <div class="task-top">
          <div class="task-status" :class="statusMeta(t.status).tone">
            <span class="st-dot" />
          </div>
          <div class="task-main">
            <div
              class="task-title ellipsis"
              :title="t.title && t.title !== t.save_name ? `${t.save_name || t.title}（原标题：${t.title}）` : t.save_name || t.title"
            >
              {{ t.save_name || t.title }}
            </div>
            <div class="task-sub">
              <span class="chip" :class="{ 'chip-accent': t.status === 'running' }">{{ statusMeta(t.status).label }}</span>
              <span v-if="t.resolution" class="chip">{{ resolutionLabel({ resolution: t.resolution, height: t.variant?.height }) }}</span>
              <span v-if="t.variant?.bandwidth" class="chip">{{ formatBitrate(t.variant.bandwidth) }}</span>
              <span v-if="t.duration" class="chip"><Icon name="clock" :size="11" /> {{ formatDuration(t.duration) }}</span>
              <span v-if="t.proxy_display" class="chip">{{ t.proxy_display === '直连' ? '直连' : '代理' }}</span>
              <span class="faint mono">{{ timeString(t.created_at) }}</span>
            </div>
          </div>
          <div class="task-actions">
            <button v-if="t.status === 'running' || t.status === 'queued'" class="btn-icon" title="暂停" @click="act(t, 'pause')">
              <Icon name="pause" :size="15" />
            </button>
            <button
              v-if="['paused', 'failed', 'canceled'].includes(t.status)"
              class="btn-icon"
              title="续传"
              @click="act(t, 'resume')"
            >
              <Icon name="refresh" :size="15" />
            </button>
            <a v-if="t.output_path" class="btn-icon" :href="mediaUrl(t)" target="_blank" title="播放">
              <Icon name="play" :size="15" />
            </a>
            <button class="btn-icon" :title="expanded[t.id] ? '收起日志' : '查看日志'" @click="toggleLog(t)">
              <Icon name="list" :size="15" />
            </button>
            <button
              class="btn-icon"
              :class="{ 'danger-hint': confirming[t.id] }"
              :title="confirming[t.id] ? '再次点击确认移除' : '移除任务'"
              @click="remove(t)"
            >
              <Icon name="trash" :size="15" />
            </button>
          </div>
        </div>

        <div class="progress-row">
          <div class="bar">
            <div
              class="bar-fill"
              :class="{
                'is-done': t.status === 'completed',
                'is-failed': t.status === 'failed' || t.status === 'canceled',
                'is-paused': t.status === 'paused',
              }"
              :style="{ width: `${Math.max(t.status === 'queued' ? 2 : 0, t.progress || 0)}%` }"
            />
          </div>
          <span class="pct mono">{{ (t.progress || 0).toFixed(t.progress >= 100 ? 0 : 1) }}%</span>
        </div>

        <div class="task-foot">
          <span v-if="t.stage && t.stage !== statusMeta(t.status).label" class="stage">{{ t.stage }}</span>
          <span class="spacer" />
          <span v-if="sizeText(t)" class="mono">{{ sizeText(t) }}</span>
          <span v-if="t.status === 'running'" class="mono speed">{{ t.speed ? `${formatBytes(t.speed)}/s` : '—' }}</span>
          <span v-if="t.status === 'running' && (t.eta || etaText(t))" class="faint">
            {{ t.eta ? `剩余 ${formatDuration(t.eta)}` : etaText(t) }}
          </span>
          <span v-if="t.status === 'completed' && t.elapsed" class="faint">用时 {{ Math.round(t.elapsed) }}s</span>
        </div>

        <div v-if="t.error" class="err-line">
          <Icon name="alert" :size="13" /> {{ t.error }}
        </div>

        <transition name="fade">
          <div v-if="expanded[t.id]" class="log-wrap">
            <div class="log-head">
              <span class="mono">engine log</span>
              <button class="btn-quiet btn-sm" @click="loadLog(t.id)">重新载入</button>
            </div>
            <div :ref="(el) => (logEls[t.id] = el as HTMLElement)" class="log-body mono">
              <div v-for="(line, i) in state.logs[t.id] || []" :key="i" class="log-line">{{ line }}</div>
              <div v-if="!(state.logs[t.id] || []).length" class="faint">暂无日志</div>
            </div>
          </div>
        </transition>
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
.head-chips {
  display: flex;
  gap: 8px;
}

.overview {
  display: flex;
  align-items: center;
  gap: 24px;
  padding: 18px 22px;
}
.ov-left {
  flex: none;
}
.ov-label {
  font-size: 11px;
  color: var(--faint);
}
.ov-value {
  font-size: 27px;
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.1;
}
.ov-value span {
  font-size: 15px;
  color: var(--muted);
  margin-left: 1px;
}
.ov-value.idle {
  font-size: 19px;
  color: var(--muted);
  letter-spacing: 0;
}
.ov-bar {
  flex: 1;
  min-width: 0;
}
.ov-meta {
  display: flex;
  gap: 14px;
  font-size: 11.5px;
  color: var(--muted);
}
.bar + .ov-meta {
  margin-top: 8px;
}
.fail-text {
  color: var(--danger);
}
.ov-stat {
  flex: none;
  text-align: right;
  padding-left: 18px;
  border-left: 1px solid var(--line);
}
.ov-stat b {
  display: block;
  font-size: 15px;
}
.ov-stat span {
  font-size: 11px;
  color: var(--faint);
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 18px 0 12px;
}

.task-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.task {
  padding: 15px 17px 13px;
  transition: border-color 0.18s;
}
.task:hover {
  border-color: var(--line-strong);
}
.task.st-running {
  border-color: var(--accent-line);
  background: linear-gradient(180deg, var(--accent-soft), transparent 42%), var(--panel);
}
.task-top {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}
.task-status {
  flex: none;
  padding-top: 5px;
}
.st-dot {
  display: block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--faint);
}
.task-status.accent .st-dot {
  background: var(--accent);
  box-shadow: 0 0 0 4px var(--accent-soft);
  animation: pulse 2s infinite;
}
.task-status.ok .st-dot {
  background: var(--ok);
  box-shadow: 0 0 0 4px var(--ok-soft);
}
.task-status.warn .st-dot {
  background: var(--warn);
  box-shadow: 0 0 0 4px var(--warn-soft);
}
.task-status.danger .st-dot {
  background: var(--danger);
  box-shadow: 0 0 0 4px var(--danger-soft);
}

.task-main {
  flex: 1;
  min-width: 0;
}
.task-title {
  font-size: 14px;
  font-weight: 560;
  letter-spacing: -0.005em;
}
.task-sub {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  flex-wrap: wrap;
  font-size: 11.5px;
}
.task-actions {
  display: flex;
  gap: 2px;
  flex: none;
}
.danger-hint {
  color: var(--danger);
  background: var(--danger-soft);
}

.progress-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 13px 0 9px;
}
.progress-row .bar {
  flex: 1;
  height: 6px;
}
.pct {
  flex: none;
  width: 52px;
  text-align: right;
  font-size: 12px;
  color: var(--muted);
}

.task-foot {
  display: flex;
  align-items: center;
  gap: 14px;
  font-size: 11.5px;
  color: var(--faint);
}
.task-foot .stage {
  color: var(--muted);
}
.speed {
  color: var(--accent-2);
}

.err-line {
  margin-top: 10px;
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  color: var(--danger);
  background: var(--danger-soft);
  border: 1px solid color-mix(in srgb, var(--danger) 22%, transparent);
  padding: 8px 11px;
  border-radius: 9px;
  word-break: break-word;
}

.log-wrap {
  margin-top: 12px;
  border-radius: 11px;
  border: 1px solid var(--line);
  overflow: hidden;
  background: var(--log-bg);
}
.log-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px 6px 12px;
  border-bottom: 1px solid var(--line);
  font-size: 11px;
  color: var(--faint);
}
.log-body {
  max-height: 280px;
  overflow-y: auto;
  padding: 10px 12px;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--log-text);
}
.log-line {
  white-space: pre-wrap;
  word-break: break-all;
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
  margin-bottom: 4px;
}

@media (max-width: 760px) {
  .page-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 10px;
    margin-bottom: 16px;
  }
  .overview {
    flex-wrap: wrap;
    gap: 12px;
    padding: 14px 15px;
  }
  .ov-value {
    font-size: 23px;
  }
  .ov-bar {
    order: 3;
    flex-basis: 100%;
  }
  .ov-stat {
    margin-left: auto;
    border-left: none;
    padding-left: 0;
    text-align: right;
  }
  .toolbar {
    flex-wrap: wrap;
    gap: 8px;
  }
  .task {
    padding: 12px 13px;
  }
  .task-title {
    font-size: 13.5px;
  }
  .task-sub {
    gap: 5px;
  }
  .task-actions {
    gap: 0;
  }
  .progress-row {
    gap: 8px;
    margin: 10px 0 8px;
  }
  .pct {
    width: 46px;
    font-size: 11.5px;
  }
  .task-foot {
    flex-wrap: wrap;
    gap: 4px 10px;
    font-size: 11px;
  }
  .task-foot .spacer {
    display: none;
  }
  .log-body {
    max-height: 200px;
    font-size: 11px;
  }
  .empty {
    padding: 40px 18px;
  }
}

</style>
