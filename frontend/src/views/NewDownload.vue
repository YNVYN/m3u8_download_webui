<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import { api, type AnalyzeResult, type Variant } from '../api'
import { state, toast } from '../store'
import {
  codecLabel,
  formatBitrate,
  formatBytes,
  formatDuration,
  formatDurationText,
  kindLabel,
  resolutionLabel,
} from '../utils'

const route = useRoute()
const router = useRouter()

const url = ref('')
const analyzing = ref(false)
const result = ref<AnalyzeResult | null>(null)
const errorMsg = ref('')
const selectedIndex = ref(0)
const saveName = ref('')
const nameTouched = ref(false)
const submitting = ref(false)
const showAdvanced = ref(false)
const headersText = ref('')
const proxyMode = ref<'global' | 'direct' | 'custom'>('global')
const proxyCustom = ref('')

const options = ref({
  threadCount: 16,
  retryCount: 3,
  muxFormat: 'mp4',
  audioOnly: false,
  subOnly: false,
  autoSelect: true,
  binaryMerge: false,
})

const selectedAudio = ref('')
const selectedSubtitle = ref('all')

onMounted(() => {
  if (state.config) {
    options.value.threadCount = state.config.defaults.thread_count
    options.value.retryCount = state.config.defaults.retry_count
    options.value.muxFormat = state.config.defaults.mux_format
    options.value.autoSelect = state.config.defaults.auto_select
    options.value.binaryMerge = state.config.defaults.binary_merge
  }
  if (route.query.url) {
    url.value = String(route.query.url)
    const name = route.query.name || route.query.title
    if (name) {
      saveName.value = String(name)
      nameTouched.value = true
    }
    doAnalyze()
  }
})

const proxyHint = computed(() => {
  const p = state.config?.proxy
  if (!p?.enabled) return '直连（未启用代理）'
  return p.url.replace(/\/\/([^:@/]+):([^@/]+)@/, '//$1:***@')
})

const variants = computed(() => {
  const list = result.value?.variants || []
  return [...list].sort((a, b) => (b.height || 0) - (a.height || 0) || (b.bandwidth || 0) - (a.bandwidth || 0))
})

const current = computed<Variant | null>(() => variants.value[selectedIndex.value] || null)

const totalSize = computed(() => {
  const v = current.value
  if (!v) return 0
  if (v.size_estimate) return v.size_estimate
  if (v.bandwidth && (v.duration || result.value?.duration)) {
    return (v.bandwidth / 8) * (v.duration || result.value!.duration!)
  }
  return 0
})

const audioOptions = computed(() => {
  const audios = result.value?.audios || []
  return audios.filter((a) => a.uri || a.group_id)
})

function pickDefault() {
  selectedIndex.value = 0
  const audio = audioOptions.value.find((a) => a.default) || audioOptions.value[0]
  selectedAudio.value = audio?.language ? `lang=${audio.language}` : audio ? 'best' : ''
  selectedSubtitle.value = (result.value?.subtitles?.length || 0) > 0 ? 'all' : 'none'
}

watch(
  () => result.value,
  () => {
    if (result.value) {
      pickDefault()
      if (!nameTouched.value) saveName.value = result.value.title || ''
    }
  }
)

watch(selectedIndex, () => {
  if (!nameTouched.value && result.value) saveName.value = result.value.title || ''
})

async function pasteFromClipboard() {
  try {
    const text = await navigator.clipboard.readText()
    if (text) {
      url.value = text.trim()
      toast('已粘贴剪贴板内容', 'ok', 1600)
    }
  } catch {
    toast('浏览器未授予剪贴板权限，请手动粘贴', 'warn')
  }
}

async function doAnalyze() {
  const target = url.value.trim()
  if (!target) {
    toast('请先填写资源地址', 'warn')
    return
  }
  if (!/^https?:\/\//i.test(target)) {
    toast('地址需以 http:// 或 https:// 开头', 'warn')
    return
  }
  analyzing.value = true
  errorMsg.value = ''
  result.value = null
  try {
    const payload: { url: string; headers?: Record<string, string>; proxy?: string | null } = {
      url: target,
      headers: parseHeaders(headersText.value),
    }
    if (proxyMode.value === 'direct') payload.proxy = ''
    else if (proxyMode.value === 'custom') payload.proxy = proxyCustom.value
    const res = await api.analyze(payload)
    result.value = res
    if (!res.variants?.length) toast('没有解析到可下载的清晰度', 'warn')
  } catch (err: any) {
    errorMsg.value = err?.message || '解析失败'
  } finally {
    analyzing.value = false
  }
}

function parseHeaders(text: string): Record<string, string> {
  const out: Record<string, string> = {}
  for (const line of (text || '').split('\n')) {
    const idx = line.indexOf(':')
    if (idx > 0) {
      const key = line.slice(0, idx).trim()
      const value = line.slice(idx + 1).trim()
      if (key && value) out[key] = value
    }
  }
  return out
}

async function startDownload() {
  if (!result.value) return
  submitting.value = true
  try {
    const v = current.value
    const payload: Record<string, any> = {
      url: result.value.url || url.value.trim(),
      title: result.value.title,
      save_name: saveName.value || result.value.title,
      headers: parseHeaders(headersText.value),
      kind: result.value.kind,
      duration: result.value.duration,
      variant: v
        ? {
            resolution: v.resolution || '',
            codecs: v.codecs || '',
            bandwidth: v.bandwidth,
            height: v.height,
            audio_group: v.audio_group || '',
          }
        : null,
      thread_count: options.value.threadCount,
      retry_count: options.value.retryCount,
      mux_format: options.value.muxFormat,
      audio_only: options.value.audioOnly,
      sub_only: options.value.subOnly,
      auto_select: options.value.autoSelect,
      binary_merge: options.value.binaryMerge,
      select_audio: selectedAudio.value,
      select_subtitle: selectedSubtitle.value,
      source: route.query.capture ? 'extension' : 'web',
    }
    if (proxyMode.value === 'direct') payload.proxy = ''
    else if (proxyMode.value === 'custom') payload.proxy = proxyCustom.value
    await api.createTask(payload)
    toast('已加入下载队列', 'ok')
    router.push('/tasks')
  } catch (err: any) {
    toast(err?.message || '创建任务失败', 'danger')
  } finally {
    submitting.value = false
  }
}

function fillFromCapture(capture: { url: string; title: string }) {
  url.value = capture.url
  saveName.value = capture.title
  nameTouched.value = true
  doAnalyze()
}

const emptyCaptures = computed(() => state.captures.filter((c) => c.status === 'ready').slice(0, 4))
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div>
        <h1>新建下载</h1>
        <p class="page-sub">粘贴 HLS / DASH 地址，自动识别清晰度、码率与播放时长</p>
      </div>
      <router-link to="/captures" class="btn btn-ghost btn-sm">
        <Icon name="capture" :size="15" /> 从浏览器捕获
      </router-link>
    </header>

    <section class="url-card card">
      <div class="url-row">
        <span class="url-icon"><Icon name="link" :size="17" /></span>
        <input
          v-model="url"
          class="url-input mono"
          placeholder="https://example.com/video/master.m3u8"
          spellcheck="false"
          @keyup.enter="doAnalyze"
        />
        <button class="btn btn-quiet btn-sm" @click="pasteFromClipboard">粘贴</button>
        <button class="btn btn-primary" :disabled="analyzing" @click="doAnalyze">
          <Icon name="refresh" :size="16" :class="{ spin: analyzing }" />
          {{ analyzing ? '解析中' : '解析资源' }}
        </button>
      </div>
      <div class="url-foot">
        <span>支持 <b>.m3u8</b> · <b>.mpd</b> · 直链文件</span>
        <span class="sep" />
        <span>当前代理：{{ proxyHint }}</span>
      </div>
    </section>

    <transition name="fade">
      <div v-if="errorMsg" class="error-box">
        <Icon name="alert" :size="17" />
        <div class="error-body">
          <strong>解析失败</strong>
          <p>{{ errorMsg }}</p>
          <div class="error-tips">
            可尝试：在「高级选项」里补充 Referer / Cookie，或在设置中切换代理（部分站点限制海外 IP）。
          </div>
          <button class="btn btn-quiet btn-sm" @click="showAdvanced = true">补充请求头</button>
        </div>
      </div>
    </transition>

    <div v-if="analyzing" class="skeleton-wrap">
      <div class="card sk-card">
        <div class="skeleton" style="width: 40%; height: 18px" />
        <div class="skeleton" style="width: 70%; height: 13px; margin-top: 12px" />
        <div class="skeleton" style="width: 100%; height: 62px; margin-top: 22px; border-radius: 12px" />
        <div class="skeleton" style="width: 100%; height: 62px; margin-top: 10px; border-radius: 12px" />
        <div class="skeleton" style="width: 100%; height: 62px; margin-top: 10px; border-radius: 12px" />
      </div>
    </div>

    <div v-else-if="result" class="result-grid">
      <div class="col-left">
        <section class="card media-card">
          <div class="media-head">
            <div class="media-title-row">
              <span class="chip chip-accent">{{ kindLabel(result.kind) }}</span>
              <span v-if="result.is_live" class="chip chip-live"><span class="live-dot" />直播</span>
              <span v-if="result.cached" class="chip">缓存</span>
              <h2 class="media-title ellipsis">{{ result.title }}</h2>
            </div>
            <div class="media-url mono ellipsis" :title="result.url">{{ result.url }}</div>
          </div>

          <div class="stat-row">
            <div class="stat">
              <span class="stat-label">时长</span>
              <strong class="mono">{{ formatDuration(result.duration) }}</strong>
              <span class="stat-sub">{{ formatDurationText(result.duration) }}</span>
            </div>
            <div class="stat">
              <span class="stat-label">清晰度</span>
              <strong>{{ variants.length }} 档</strong>
              <span class="stat-sub">{{ variants[0] ? resolutionLabel(variants[0]) : '—' }} 最高</span>
            </div>
            <div class="stat">
              <span class="stat-label">预计体积</span>
              <strong class="mono">{{ formatBytes(totalSize) }}</strong>
              <span class="stat-sub">{{ current?.bandwidth ? formatBitrate(current.bandwidth) : '未知码率' }}</span>
            </div>
            <div class="stat">
              <span class="stat-label">出口</span>
              <strong class="small">{{ result.proxy_used || '直连' }}</strong>
              <span class="stat-sub">解析通道</span>
            </div>
          </div>

          <div v-if="result.warnings?.length" class="warn-line">
            <Icon name="alert" :size="14" /> {{ result.warnings.join('；') }}
          </div>

          <div class="block-title">
            <h3>选择清晰度</h3>
            <span class="faint">已选 {{ resolutionLabel(current) }}</span>
          </div>

          <div class="variant-list">
            <button
              v-for="(v, i) in variants"
              :key="(v.uri || '') + i"
              class="v-row"
              :class="{ selected: selectedIndex === i }"
              @click="selectedIndex = i"
            >
              <span class="v-radio"><span /></span>
              <span class="v-badge">{{ resolutionLabel(v) }}</span>
              <span class="v-main">
                <span class="v-line">
                  <span v-if="v.resolution" class="mono v-dim">{{ v.resolution }}</span>
                  <span v-if="v.frame_rate" class="chip">{{ Math.round(v.frame_rate) }} fps</span>
                  <span v-if="v.codecs" class="chip">{{ codecLabel(v.codecs) }}</span>
                  <span v-if="v.hdr" class="chip chip-ok">{{ v.hdr }}</span>
                  <span v-if="v.is_live" class="chip chip-warn">直播</span>
                </span>
                <span class="v-sub">
                  <template v-if="v.segments">{{ v.segments }} 个分片 · </template>
                  {{ formatBitrate(v.bandwidth) }}
                  <template v-if="v.duration"> · {{ formatDuration(v.duration) }}</template>
                </span>
              </span>
              <span class="v-size mono">≈ {{ formatBytes(v.size_estimate) }}</span>
            </button>
          </div>

          <div v-if="audioOptions.length || result.subtitles.length" class="track-row">
            <label v-if="audioOptions.length" class="field track-field">
              <span class="field-label"><Icon name="audio" :size="14" /> 音轨</span>
              <select v-model="selectedAudio" class="select">
                <option value="">自动（最佳）</option>
                <option value="all">全部音轨</option>
                <option v-for="a in audioOptions" :key="a.uri || a.name" :value="a.language ? `lang=${a.language}` : 'best'">
                  {{ a.name || a.language || '音轨' }}{{ a.language ? ` (${a.language})` : '' }}
                </option>
              </select>
            </label>
            <label v-if="result.subtitles.length" class="field track-field">
              <span class="field-label"><Icon name="subtitle" :size="14" /> 字幕</span>
              <select v-model="selectedSubtitle" class="select">
                <option value="none">不下载</option>
                <option value="all">全部</option>
                <option v-for="s in result.subtitles" :key="s.uri || s.name" :value="s.language ? `lang=${s.language}` : 'all'">
                  {{ s.name || s.language }}
                </option>
              </select>
            </label>
          </div>
        </section>
      </div>

      <aside class="col-right">
        <section class="card side-card">
          <h3 class="side-title">下载设置</h3>

          <label class="field">
            <span class="field-label">文件名</span>
            <input v-model="saveName" class="input" placeholder="留空则自动命名" @input="nameTouched = true" />
          </label>

          <label class="field">
            <span class="field-label">代理</span>
            <select v-model="proxyMode" class="select">
              <option value="global">跟随全局 · {{ proxyHint }}</option>
              <option value="direct">直连（不使用代理）</option>
              <option value="custom">自定义代理</option>
            </select>
          </label>
          <input
            v-if="proxyMode === 'custom'"
            v-model="proxyCustom"
            class="input mono"
            placeholder="socks5://user:pass@127.0.0.1:1080"
          />

          <div class="summary">
            <div class="summary-row"><span>清晰度</span><b>{{ resolutionLabel(current) }}</b></div>
            <div class="summary-row"><span>封装格式</span><b>{{ options.muxFormat.toUpperCase() }}</b></div>
            <div class="summary-row"><span>预计体积</span><b class="mono">{{ formatBytes(totalSize) }}</b></div>
          </div>

          <button class="btn btn-primary btn-block" :disabled="submitting" @click="startDownload">
            <Icon name="download" :size="17" />
            {{ submitting ? '正在创建…' : '开始下载' }}
          </button>
          <p class="side-hint ellipsis" :title="`任务将保存到 ${state.config?.download_dir || '/downloads'}`">
            任务将保存到 {{ state.config?.download_dir || '/downloads' }}
          </p>

          <button class="adv-toggle" @click="showAdvanced = !showAdvanced">
            <Icon :name="showAdvanced ? 'chevron-down' : 'chevron'" :size="14" />
            高级选项
          </button>

          <div v-if="showAdvanced" class="adv-body">
            <div class="adv-grid">
              <label class="field">
                <span class="field-label">线程数</span>
                <input v-model.number="options.threadCount" type="number" min="1" max="64" class="input" />
              </label>
              <label class="field">
                <span class="field-label">重试次数</span>
                <input v-model.number="options.retryCount" type="number" min="0" max="30" class="input" />
              </label>
            </div>

            <div class="field">
              <span class="field-label">封装格式</span>
              <div class="segmented">
                <button
                  v-for="f in ['mp4', 'mkv', 'ts', 'none']"
                  :key="f"
                  :class="{ active: options.muxFormat === f }"
                  @click="options.muxFormat = f"
                >
                  {{ f === 'none' ? '不合并' : f.toUpperCase() }}
                </button>
              </div>
            </div>

            <label class="check-row">
              <button class="switch" :class="{ on: options.audioOnly }" @click.prevent="options.audioOnly = !options.audioOnly" />
              <span>仅下载音频</span>
            </label>
            <label class="check-row">
              <button class="switch" :class="{ on: options.subOnly }" @click.prevent="options.subOnly = !options.subOnly" />
              <span>仅下载字幕</span>
            </label>
            <label class="check-row">
              <button class="switch" :class="{ on: options.binaryMerge }" @click.prevent="options.binaryMerge = !options.binaryMerge" />
              <span>二进制合并（更快，不转封装）</span>
            </label>

            <label class="field">
              <span class="field-label">请求头（每行一个，Key: Value）</span>
              <textarea
                v-model="headersText"
                class="textarea"
                rows="4"
                placeholder="Referer: https://example.com/&#10;Cookie: uid=123; token=abc"
              />
              <span class="field-hint">用于需要防盗链 / 登录态的站点</span>
            </label>
          </div>
        </section>
      </aside>
    </div>

    <div v-else class="empty-wrap">
      <div class="empty-card card">
        <div class="empty-icon"><Icon name="film" :size="26" /></div>
        <h2>先粘贴一个流媒体地址</h2>
        <p>解析后会列出所有清晰度、码率、帧率与时长，再选一档下载。</p>
        <div class="empty-steps">
          <div class="step"><span>1</span>粘贴 .m3u8 / .mpd 链接</div>
          <div class="step"><span>2</span>选清晰度与音轨</div>
          <div class="step"><span>3</span>排队下载并自动混流</div>
        </div>

        <div class="cap-chips">
          <span>HLS · AES-128</span>
          <span>DASH</span>
          <span>4K HDR</span>
          <span>HTTP / SOCKS5 代理</span>
          <span>自动混流 MP4</span>
        </div>
      </div>

      <div v-if="emptyCaptures.length" class="recent">
        <div class="block-title">
          <h3>浏览器刚捕获到</h3>
          <router-link to="/captures" class="btn btn-quiet btn-sm">查看全部</router-link>
        </div>
        <div class="recent-grid">
          <button v-for="c in emptyCaptures" :key="c.id" class="recent-card" @click="fillFromCapture(c)">
            <div class="recent-top">
              <span class="chip chip-accent">{{ kindLabel(c.kind) }}</span>
              <span class="chip">{{ c.variants?.[0] ? resolutionLabel(c.variants[0]) : '未知' }}</span>
            </div>
            <div class="recent-title ellipsis">{{ c.title || c.page_title || c.url }}</div>
            <div class="recent-meta">
              <span class="mono">{{ formatDuration(c.duration) }}</span>
              <span class="faint">点击解析</span>
            </div>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.page {
  max-width: 1180px;
  margin: 0 auto;
  min-height: calc(100vh - 100px);
  display: flex;
  flex-direction: column;
}
.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 22px;
}
.page-sub {
  color: var(--muted);
  font-size: 13px;
  margin-top: 6px;
}

.url-card {
  padding: 14px 16px 12px;
}
.url-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.url-icon {
  color: var(--faint);
  display: grid;
  place-items: center;
  padding-left: 2px;
}
.url-input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  outline: none;
  height: 38px;
  font-size: 13.5px;
}
.url-input::placeholder {
  color: var(--faint);
}
.url-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 9px;
  padding-left: 2px;
  font-size: 11.5px;
  color: var(--faint);
}
.url-foot b {
  color: var(--muted);
  font-weight: 550;
}
.sep {
  width: 1px;
  height: 9px;
  background: var(--line-strong);
}

.error-box {
  margin-top: 16px;
  display: flex;
  gap: 12px;
  padding: 15px 16px;
  border-radius: var(--radius);
  background: var(--danger-soft);
  border: 1px solid color-mix(in srgb, var(--danger) 24%, transparent);
  color: var(--danger);
}
.error-body strong {
  font-size: 13.5px;
}
.error-body p {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--danger);
  opacity: 0.85;
  word-break: break-word;
}
.error-tips {
  margin: 8px 0 8px;
  font-size: 12px;
  color: var(--muted);
}

.skeleton-wrap {
  margin-top: 18px;
}
.sk-card {
  padding: 22px;
}

.result-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 18px;
  margin-top: 18px;
  align-items: start;
}

.media-card {
  padding: 20px;
}
.media-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.media-title {
  font-size: 16px;
  font-weight: 620;
  margin-left: 2px;
  min-width: 0;
}
.media-url {
  margin-top: 7px;
  font-size: 11.5px;
  color: var(--faint);
}

.stat-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 1px;
  margin: 18px 0;
  background: var(--line);
  border: 1px solid var(--line);
  border-radius: 13px;
  overflow: hidden;
}
.stat {
  background: var(--surface);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.stat-label {
  font-size: 11px;
  color: var(--faint);
}
.stat strong {
  font-size: 17px;
  font-weight: 620;
  letter-spacing: -0.01em;
}
.stat strong.small {
  font-size: 13px;
  padding-top: 3px;
}
.stat-sub {
  font-size: 11px;
  color: var(--muted);
}

.warn-line {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  color: var(--warn);
  margin-bottom: 12px;
}

.block-title {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin: 20px 0 11px;
}
.block-title h3 {
  font-size: 13px;
  letter-spacing: 0.01em;
}
.block-title .faint {
  font-size: 11.5px;
}

.variant-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.v-row {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  text-align: left;
  padding: 11px 13px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: var(--surface);
  transition: border-color 0.16s, background 0.16s, transform 0.16s var(--ease);
}
.v-row:hover {
  border-color: var(--line-strong);
  background: var(--hover);
}
.v-row.selected {
  border-color: var(--accent-line);
  background: linear-gradient(90deg, var(--accent-soft), transparent 75%);
  box-shadow: inset 0 0 0 1px var(--accent-soft);
}
.v-radio {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1.5px solid var(--line-strong);
  display: grid;
  place-items: center;
  flex: none;
  transition: border-color 0.16s;
}
.v-row.selected .v-radio {
  border-color: var(--accent);
}
.v-radio span {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
  transform: scale(0);
  transition: transform 0.18s var(--ease);
}
.v-row.selected .v-radio span {
  transform: scale(1);
}
.v-badge {
  flex: none;
  min-width: 56px;
  padding: 4px 8px;
  text-align: center;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 640;
  letter-spacing: 0.01em;
  color: var(--accent-text);
  background: var(--accent-soft);
}
.v-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.v-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.v-dim {
  font-size: 12px;
  color: var(--muted);
}
.v-sub {
  font-size: 11.5px;
  color: var(--faint);
}
.v-size {
  flex: none;
  font-size: 12.5px;
  color: var(--muted);
}

.track-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
}

.side-card {
  padding: 18px;
  position: sticky;
  top: 8px;
  display: flex;
  flex-direction: column;
  gap: 13px;
}
.side-title {
  font-size: 13.5px;
  margin-bottom: 2px;
}
.summary {
  padding: 11px 13px;
  border-radius: 11px;
  background: var(--surface);
  border: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.summary-row {
  display: flex;
  justify-content: space-between;
  font-size: 12.5px;
  color: var(--muted);
}
.summary-row b {
  color: var(--text);
  font-weight: 560;
}
.btn-block {
  width: 100%;
  height: 42px;
  font-size: 14px;
}
.side-hint {
  font-size: 11px;
  color: var(--faint);
  text-align: center;
  margin-top: -4px;
}

.adv-toggle {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  color: var(--muted);
  padding: 4px 0;
  border-top: 1px solid var(--line);
  padding-top: 12px;
}
.adv-toggle:hover {
  color: var(--text);
}
.adv-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  animation: pageIn 0.25s var(--ease);
}
.adv-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.check-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12.5px;
  color: var(--muted);
  cursor: pointer;
}

.empty-wrap {
  margin-top: 18px;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 26px;
}
.empty-card {
  flex: 1;
  min-height: 360px;
  padding: 46px 30px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  background: radial-gradient(620px 260px at 50% 0%, var(--accent-soft), transparent 70%), var(--panel);
}
.empty-icon {
  width: 54px;
  height: 54px;
  border-radius: 16px;
  display: grid;
  place-items: center;
  color: var(--accent-text);
  background: var(--accent-soft);
  border: 1px solid var(--accent-line);
  margin-bottom: 4px;
}
.empty-card h2 {
  font-size: 17px;
}
.empty-card p {
  color: var(--muted);
  font-size: 13px;
  max-width: 420px;
}
.empty-steps {
  display: flex;
  gap: 10px;
  margin-top: 14px;
  flex-wrap: wrap;
  justify-content: center;
}
.step {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  color: var(--muted);
  padding: 7px 12px;
  border-radius: 9px;
  background: var(--surface);
  border: 1px solid var(--line);
}
.step span {
  width: 17px;
  height: 17px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 10.5px;
  font-weight: 700;
  color: var(--accent-text);
  background: var(--accent-soft);
}

.cap-chips {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  justify-content: center;
  margin-top: 22px;
}
.cap-chips span {
  font-size: 11px;
  color: var(--faint);
  padding: 4px 9px;
  border-radius: 7px;
  background: var(--surface);
  border: 1px solid var(--line);
}

.recent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.recent-card {
  text-align: left;
  padding: 13px 14px;
  border-radius: 13px;
  border: 1px solid var(--line);
  background: var(--surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.16s, transform 0.16s var(--ease), background 0.16s;
}
.recent-card:hover {
  border-color: var(--accent-line);
  background: var(--accent-soft);
  transform: translateY(-1px);
}
.recent-top {
  display: flex;
  gap: 6px;
}
.recent-title {
  font-size: 12.5px;
  color: var(--text);
}
.recent-meta {
  display: flex;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--muted);
}

.live-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--warn);
  display: inline-block;
}

@media (max-width: 1180px) {
  .result-grid {
    grid-template-columns: 1fr;
  }
  .side-card {
    position: static;
  }
}
@media (max-width: 760px) {
  .page {
    min-height: 0;
  }
  .page-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 10px;
    margin-bottom: 16px;
  }
  .page-sub {
    font-size: 12.5px;
  }
  .url-card {
    padding: 12px;
  }
  .url-row {
    flex-wrap: wrap;
    gap: 8px;
  }
  .url-icon {
    display: none;
  }
  .url-input {
    flex: 1 1 100%;
    height: 34px;
    font-size: 12.5px;
  }
  .url-row .btn-primary {
    flex: 1;
  }
  .url-row .btn-quiet {
    flex: 0 0 auto;
    border: 1px solid var(--line);
    background: var(--surface);
    height: 40px;
  }
  .url-foot {
    flex-wrap: wrap;
    gap: 4px 8px;
    font-size: 11px;
  }
  .stat-row {
    grid-template-columns: 1fr 1fr;
    margin: 14px 0;
  }
  .stat {
    padding: 10px 12px;
  }
  .stat strong {
    font-size: 15px;
  }
  .media-card {
    padding: 15px;
  }
  .media-title {
    font-size: 15px;
    width: 100%;
    margin-left: 0;
  }
  .v-row {
    padding: 10px;
    gap: 9px;
  }
  .v-badge {
    min-width: 46px;
    font-size: 11.5px;
    padding: 3px 6px;
  }
  .v-size {
    display: none;
  }
  .v-dim {
    display: none;
  }
  .v-sub {
    font-size: 11px;
  }
  .track-row {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .side-card {
    padding: 15px;
    top: 0;
  }
  .empty-card {
    min-height: 290px;
    padding: 30px 18px;
  }
  .empty-card h2 {
    font-size: 16px;
  }
  .empty-steps {
    flex-direction: column;
    align-items: stretch;
    width: 100%;
  }
  .step {
    justify-content: center;
  }
  .cap-chips {
    margin-top: 16px;
  }
  .recent-grid {
    grid-template-columns: 1fr;
  }
  .adv-grid {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
