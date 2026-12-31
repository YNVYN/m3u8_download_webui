export interface Variant {
  kind: string
  resolution?: string
  width?: number | null
  height?: number | null
  bandwidth?: number | null
  frame_rate?: number | null
  codecs?: string
  language?: string
  name?: string
  uri?: string
  segments?: number | null
  duration?: number | null
  size_estimate?: number | null
  is_live?: boolean
  hdr?: string
  audio_group?: string
  subtitle_group?: string
  group_id?: string
  default?: boolean
  forced?: boolean
  channels?: string
  id?: string
  type?: string
  error?: string
}

export interface AnalyzeResult {
  kind: 'hls' | 'hls_media' | 'dash' | 'direct' | string
  url: string
  origin_url: string
  title: string
  duration?: number | null
  is_live?: boolean
  variants: Variant[]
  audios: Variant[]
  subtitles: Variant[]
  proxy_used?: string
  warnings?: string[]
  cached?: boolean
}

export interface Task {
  id: string
  url: string
  title: string
  save_name: string
  status: 'queued' | 'running' | 'paused' | 'completed' | 'failed' | 'canceled'
  progress: number
  stage: string
  speed: number
  speed_human?: string
  eta?: number | null
  segments_done?: number | null
  segments_total?: number | null
  downloaded: number
  total: number
  downloaded_human?: string
  total_human?: string
  output_path?: string | null
  error?: string | null
  variant?: Variant | null
  resolution?: string
  duration?: number | null
  kind?: string
  proxy_display?: string | null
  created_at: number
  finished_at?: number | null
  elapsed?: number
  options?: Record<string, any>
}

export interface Defaults {
  thread_count: number
  retry_count: number
  mux_format: string
  binary_merge: boolean
  no_date_info: boolean
  auto_select: boolean
}

export interface AppConfig {
  proxy: { enabled: boolean; url: string }
  download_dir: string
  max_concurrent: number
  defaults: Defaults
  token: string
  token_set: boolean
  user_agent: string
  keep_analyze_cache_minutes: number
  paths: { download_dir: string; data_dir: string }
  engine: {
    path: string
    found: boolean
    version: string
    ffmpeg: string
    resolved?: string
    source?: string
    bin_dir?: string
  }
}

export interface Capture {
  id: string
  url: string
  title: string
  save_name?: string
  page_url: string
  page_title: string
  headers: Record<string, string>
  kind: string
  duration?: number | null
  is_live?: boolean
  variants: Variant[]
  audios?: Variant[]
  subtitles?: Variant[]
  status: 'pending' | 'analyzing' | 'ready' | 'error'
  error?: string
  created_at: number
  source?: string
}

export interface LibraryItem {
  name: string
  path: string
  is_dir: boolean
  size: number
  mtime: number
  url: string
  ext: string
}

const TOKEN_KEY = 'm3u8_studio_token'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}
export function setToken(token: string) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string> | undefined),
  }
  if (init.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json'
  const token = getToken()
  if (token) headers['X-Auth-Token'] = token
  const resp = await fetch(path, { ...init, headers })
  const text = await resp.text()
  let data: any = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!resp.ok) {
    const detail = (data && (data.detail || data.message)) || `请求失败 (${resp.status})`
    throw new ApiError(typeof detail === 'string' ? detail : JSON.stringify(detail), resp.status)
  }
  return data as T
}

export const api = {
  health: () => request<{ ok: boolean; version: string; engine: any; stats: any }>('/api/health'),
  getConfig: () => request<AppConfig>('/api/config'),
  saveConfig: (patch: Record<string, any>) =>
    request<AppConfig>('/api/config', { method: 'PUT', body: JSON.stringify(patch) }),
  testProxy: (url?: string | null) =>
    request<{ ok: boolean; ip?: string; latency_ms: number; error?: string; proxy: string }>(
      '/api/proxy/test',
      { method: 'POST', body: JSON.stringify({ url }) }
    ),
  analyze: (payload: { url: string; headers?: Record<string, string>; proxy?: string | null }) =>
    request<AnalyzeResult>('/api/analyze', { method: 'POST', body: JSON.stringify(payload) }),
  createTask: (payload: Record<string, any>) =>
    request<Task>('/api/tasks', { method: 'POST', body: JSON.stringify(payload) }),
  tasks: () => request<{ tasks: Task[]; stats: any }>('/api/tasks'),
  taskLog: (id: string, limit = 400) =>
    request<{ lines: string[] }>(`/api/tasks/${id}/log?limit=${limit}`),
  taskAction: (id: string, action: string) =>
    request<Task>(`/api/tasks/${id}/action`, { method: 'POST', body: JSON.stringify({ action }) }),
  deleteTask: (id: string, deleteFiles = false) =>
    request<{ ok: boolean }>(`/api/tasks/${id}?delete_files=${deleteFiles}`, { method: 'DELETE' }),
  library: (path = '') => request<{ path: string; crumbs: any[]; items: LibraryItem[] }>(
    `/api/library?path=${encodeURIComponent(path)}`
  ),
  deleteFile: (path: string) =>
    request<{ ok: boolean }>(`/api/library?path=${encodeURIComponent(path)}`, { method: 'DELETE' }),
  captures: () => request<{ captures: Capture[] }>('/api/captures'),
  deleteCapture: (id: string) => request<{ ok: boolean }>(`/api/captures/${id}`, { method: 'DELETE' }),
  clearCaptures: () => request<{ ok: boolean }>('/api/captures', { method: 'DELETE' }),
}
