export function formatDuration(seconds?: number | null): string {
  if (seconds === null || seconds === undefined || !isFinite(seconds) || seconds <= 0) return '--:--'
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
  return `${m}:${String(sec).padStart(2, '0')}`
}

export function formatDurationText(seconds?: number | null): string {
  if (!seconds) return '未知时长'
  const h = Math.floor(seconds / 3600)
  const m = Math.round((seconds % 3600) / 60)
  if (h > 0) return `${h} 小时 ${m} 分`
  return `${m} 分 ${Math.round(seconds % 60)} 秒`
}

export function formatBytes(bytes?: number | null, digits = 1): string {
  if (!bytes || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let v = bytes
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(i === 0 ? 0 : digits)} ${units[i]}`
}

export function formatBitrate(bps?: number | null): string {
  if (!bps || bps <= 0) return '--'
  if (bps >= 1_000_000) return `${(bps / 1_000_000).toFixed(2)} Mbps`
  return `${Math.round(bps / 1000)} Kbps`
}

export function resolutionLabel(v?: { height?: number | null; resolution?: string } | null): string {
  if (!v) return '原始'
  let height = v.height
  if (!height && v.resolution && /x/i.test(v.resolution)) {
    const parts = v.resolution.toLowerCase().split('x')
    height = Number(parts[parts.length - 1]) || undefined
  }
  if (height) {
    const map: Record<number, string> = { 2160: '4K', 1440: '2K', 1080: '1080P', 720: '720P', 480: '480P', 360: '360P', 240: '240P' }
    return map[height] || `${height}P`
  }
  return v.resolution || '原始'
}

export function codecLabel(codecs?: string): string {
  if (!codecs) return ''
  const c = codecs.toLowerCase()
  if (c.includes('hvc1') || c.includes('hev1')) return 'HEVC'
  if (c.includes('av01')) return 'AV1'
  if (c.includes('vp09') || c.includes('vp9')) return 'VP9'
  if (c.includes('avc1') || c.includes('h264')) return 'H.264'
  if (c.includes('mp4a')) return 'AAC'
  if (c.includes('opus')) return 'Opus'
  if (c.includes('ec-3') || c.includes('ac-3')) return 'AC3'
  return codecs.split(',')[0].toUpperCase()
}

export function relativeTime(ts?: number | null): string {
  if (!ts) return ''
  const diff = Date.now() / 1000 - ts
  if (diff < 60) return '刚刚'
  if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`
  if (diff < 86400) return `${Math.floor(diff / 3600)} 小时前`
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)} 天前`
  return new Date(ts * 1000).toLocaleDateString('zh-CN')
}

export function timeString(ts?: number | null): string {
  if (!ts) return '--'
  const d = new Date(ts * 1000)
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(
    d.getHours()
  ).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

export function etaText(task: { progress: number; speed: number; total: number }): string {
  if (!task.speed || !task.total || task.progress >= 100) return ''
  const remain = task.total * (1 - task.progress / 100)
  const secs = remain / task.speed
  if (!isFinite(secs) || secs <= 0) return ''
  if (secs > 3600) return `约 ${Math.round(secs / 3600)} 小时`
  if (secs > 60) return `约 ${Math.round(secs / 60)} 分钟`
  return `约 ${Math.round(secs)} 秒`
}

export function kindLabel(kind?: string): string {
  switch ((kind || '').toLowerCase()) {
    case 'hls':
      return 'HLS'
    case 'hls_media':
      return 'HLS'
    case 'dash':
      return 'DASH'
    case 'direct':
      return '直链'
    default:
      return kind ? kind.toUpperCase() : '未知'
  }
}

export function statusMeta(status: string): { label: string; tone: string } {
  switch (status) {
    case 'running':
      return { label: '下载中', tone: 'accent' }
    case 'queued':
      return { label: '排队中', tone: 'muted' }
    case 'paused':
      return { label: '已暂停', tone: 'warn' }
    case 'completed':
      return { label: '已完成', tone: 'ok' }
    case 'failed':
      return { label: '失败', tone: 'danger' }
    case 'canceled':
      return { label: '已取消', tone: 'muted' }
    default:
      return { label: status, tone: 'muted' }
  }
}
