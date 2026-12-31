import { computed, reactive } from 'vue'
import { api, getToken, type AppConfig, type Capture, type Task } from './api'

export interface Toast {
  id: number
  message: string
  tone: 'info' | 'ok' | 'warn' | 'danger'
}

export const state = reactive({
  ready: false,
  connected: false,
  tasks: [] as Task[],
  stats: { total: 0, counts: {} as Record<string, number> },
  captures: [] as Capture[],
  config: null as AppConfig | null,
  engine: null as any,
  logs: {} as Record<string, string[]>,
  logSubscriptions: {} as Record<string, number>,
  activeDownloads: 0,
})

export const toasts = reactive<Toast[]>([])

let toastSeed = 0
export function toast(message: string, tone: Toast['tone'] = 'info', timeout = 3200) {
  const id = ++toastSeed
  toasts.push({ id, message, tone })
  setTimeout(() => {
    const idx = toasts.findIndex((t) => t.id === id)
    if (idx >= 0) toasts.splice(idx, 1)
  }, timeout)
}

export const runningTasks = computed(() =>
  state.tasks.filter((t) => t.status === 'running' || t.status === 'queued')
)
export const totalSpeed = computed(() => runningTasks.value.reduce((acc, t) => acc + (t.speed || 0), 0))
export const pendingCaptures = computed(() => state.captures.length)

export function upsertTask(task: Task) {
  const idx = state.tasks.findIndex((t) => t.id === task.id)
  if (idx >= 0) {
    state.tasks[idx] = { ...state.tasks[idx], ...task }
  } else {
    state.tasks.unshift(task)
  }
}

function applySnapshot(tasks: Task[]) {
  state.tasks = tasks
}

export async function bootstrap() {
  try {
    const [cfg, health] = await Promise.all([api.getConfig(), api.health()])
    state.config = cfg
    state.engine = health.engine
    const t = await api.tasks()
    state.tasks = t.tasks
    state.stats = t.stats
    const c = await api.captures()
    state.captures = c.captures
    state.ready = true
    connectEvents()
  } catch (err: any) {
    state.ready = true
    toast(err?.message || '无法连接后端服务', 'danger', 6000)
  }
}

export async function refreshTasks() {
  try {
    const t = await api.tasks()
    state.tasks = t.tasks
    state.stats = t.stats
  } catch {
    /* ignore */
  }
}

export async function refreshCaptures() {
  try {
    const c = await api.captures()
    state.captures = c.captures
  } catch {
    /* ignore */
  }
}

let es: EventSource | null = null
let retryTimer: number | undefined

export function connectEvents() {
  if (es) es.close()
  const token = getToken()
  const url = `/api/events${token ? `?token=${encodeURIComponent(token)}` : ''}`
  es = new EventSource(url)
  es.onopen = () => {
    state.connected = true
  }
  es.onerror = () => {
    state.connected = false
    es?.close()
    window.clearTimeout(retryTimer)
    retryTimer = window.setTimeout(connectEvents, 4000)
  }
  es.onmessage = (ev) => {
    let data: any
    try {
      data = JSON.parse(ev.data)
    } catch {
      return
    }
    if (data.type === 'snapshot') {
      applySnapshot(data.tasks || [])
      state.stats = data.stats || state.stats
    } else if (data.type === 'task') {
      upsertTask(data.task)
      const counts: Record<string, number> = {}
      for (const t of state.tasks) counts[t.status] = (counts[t.status] || 0) + 1
      state.stats = { total: state.tasks.length, counts }
    } else if (data.type === 'removed') {
      state.tasks = state.tasks.filter((t) => t.id !== data.id)
    } else if (data.type === 'capture') {
      const idx = state.captures.findIndex((c) => c.id === data.capture.id)
      if (idx >= 0) state.captures[idx] = data.capture
      else state.captures.unshift(data.capture)
    } else if (data.type === 'log') {
      const buf = state.logs[data.id] || (state.logs[data.id] = [])
      buf.push(data.line)
      if (buf.length > 600) buf.splice(0, buf.length - 600)
    }
  }
}

export async function loadLog(taskId: string) {
  try {
    const res = await api.taskLog(taskId, 500)
    state.logs[taskId] = res.lines
  } catch {
    /* ignore */
  }
}
