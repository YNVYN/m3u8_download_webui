<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import Icon from '../components/Icon.vue'
import { api } from '../api'
import { state, toast } from '../store'
import { setTheme, themeMode } from '../theme'

const form = reactive({
  proxyEnabled: false,
  proxyUrl: '',
  maxConcurrent: 2,
  threadCount: 16,
  retryCount: 3,
  muxFormat: 'mp4',
  autoSelect: true,
  binaryMerge: false,
  userAgent: '',
  token: '',
  tokenSet: false,
})

const saving = ref(false)
const testing = ref(false)
const testResult = ref<{ ok: boolean; ip?: string; latency_ms: number; error?: string; proxy: string } | null>(null)
const showToken = ref(false)

const proxySchemes = [
  { label: 'HTTP', value: 'http://' },
  { label: 'SOCKS5', value: 'socks5://' },
]

onMounted(() => {
  if (state.config) hydrate(state.config)
})

function hydrate(cfg: any) {
  form.proxyEnabled = cfg.proxy.enabled
  form.proxyUrl = cfg.proxy.url
  form.maxConcurrent = cfg.max_concurrent
  form.threadCount = cfg.defaults.thread_count
  form.retryCount = cfg.defaults.retry_count
  form.muxFormat = cfg.defaults.mux_format
  form.autoSelect = cfg.defaults.auto_select
  form.binaryMerge = cfg.defaults.binary_merge
  form.userAgent = cfg.user_agent || ''
  form.tokenSet = !!cfg.token_set
  form.token = cfg.token_set ? '******' : ''
}

if (!state.config) {
  setTimeout(() => state.config && hydrate(state.config), 400)
}

const maskedProxy = computed(() =>
  form.proxyUrl.replace(/\/\/([^:@/]+):([^@/]+)@/, '//$1:••••@')
)

const rangeFill = computed(() => {
  const pct = ((form.maxConcurrent - 1) / 7) * 100
  return `linear-gradient(90deg, var(--accent) 0%, var(--accent-2) ${pct}%, rgba(255,255,255,0.09) ${pct}%, rgba(255,255,255,0.09) 100%)`
})

const engineSource = computed(() => {
  switch (state.engine?.source) {
    case 'env':
      return '环境变量指定'
    case 'mounted':
      return '挂载目录 /data/bin'
    case 'bundled':
      return '镜像内置'
    default:
      return '未找到'
  }
})

function applyScheme(prefix: string) {
  const rest = form.proxyUrl.replace(/^[a-z0-9]+:\/\//i, '')
  form.proxyUrl = prefix + rest
}

async function save() {
  saving.value = true
  try {
    const cfg = await api.saveConfig({
      proxy: { enabled: form.proxyEnabled, url: form.proxyUrl.trim() },
      max_concurrent: form.maxConcurrent,
      defaults: {
        thread_count: form.threadCount,
        retry_count: form.retryCount,
        mux_format: form.muxFormat,
        auto_select: form.autoSelect,
        binary_merge: form.binaryMerge,
      },
      user_agent: form.userAgent,
      token: form.token,
    })
    state.config = cfg
    form.tokenSet = !!cfg.token_set
    if (cfg.token_set) form.token = '******'
    toast('设置已保存', 'ok')
  } catch (err: any) {
    toast(err?.message || '保存失败', 'danger')
  } finally {
    saving.value = false
  }
}

async function testProxy() {
  testing.value = true
  testResult.value = null
  try {
    const url = form.proxyEnabled ? form.proxyUrl : ''
    testResult.value = await api.testProxy(url)
  } catch (err: any) {
    testResult.value = { ok: false, latency_ms: 0, error: err?.message || '测试失败', proxy: '' }
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div>
        <h1>设置</h1>
        <p class="page-sub">代理、并发与引擎参数，保存后对后续任务生效</p>
      </div>
      <button class="btn btn-primary" :disabled="saving" @click="save">
        <Icon name="check" :size="16" /> {{ saving ? '保存中…' : '保存设置' }}
      </button>
    </header>

    <div class="grid">
      <section class="card sect">
        <div class="sect-head">
          <div class="sect-icon"><Icon name="sun" :size="17" /></div>
          <div>
            <h2>外观</h2>
            <p>明亮与深色两套配色，可跟随系统自动切换</p>
          </div>
        </div>

        <div class="field">
          <span class="field-label">主题</span>
          <div class="segmented theme-seg">
            <button :class="{ active: themeMode === 'system' }" @click="setTheme('system')">跟随系统</button>
            <button :class="{ active: themeMode === 'light' }" @click="setTheme('light')">浅色</button>
            <button :class="{ active: themeMode === 'dark' }" @click="setTheme('dark')">深色</button>
          </div>
          <span class="field-hint">
            也可以点左下角状态卡旁边的按钮快速切换；选择保存在本机浏览器，不影响其他设备。
          </span>
        </div>

        <div class="theme-swatch">
          <span class="sw sw-light"><i />浅色</span>
          <span class="sw sw-dark"><i />深色</span>
          <span class="sw-note">主色为青绿 → 天蓝</span>
        </div>
      </section>

      <section class="card sect">
        <div class="sect-head">
          <div class="sect-icon"><Icon name="shield" :size="17" /></div>
          <div>
            <h2>网络代理</h2>
            <p>抓取解析与引擎下载都会走这个代理，支持 HTTP / HTTPS / SOCKS5（含账号密码）</p>
          </div>
        </div>

        <label class="check-row">
          <button class="switch" :class="{ on: form.proxyEnabled }" @click.prevent="form.proxyEnabled = !form.proxyEnabled" />
          <div>
            <b>启用代理</b>
            <span class="faint">关闭时所有请求直连</span>
          </div>
        </label>

        <div class="field">
          <span class="field-label">代理地址</span>
          <div class="proxy-input">
            <input
              v-model="form.proxyUrl"
              class="input mono"
              placeholder="socks5://user:pass@127.0.0.1:1080"
              :disabled="!form.proxyEnabled"
            />
            <div class="scheme-row">
              <button
                v-for="s in proxySchemes"
                :key="s.value"
                class="btn btn-quiet btn-sm"
                :disabled="!form.proxyEnabled"
                @click="applyScheme(s.value)"
              >
                {{ s.label }}
              </button>
              <button class="btn btn-ghost btn-sm" :disabled="testing" @click="testProxy">
                <Icon name="wifi" :size="14" :class="{ spin: testing }" /> 测试连通性
              </button>
            </div>
          </div>
          <span class="field-hint">
            当前：<code class="mono">{{ form.proxyEnabled ? maskedProxy || '未填写' : '直连' }}</code>
            · SOCKS5 会由内置桥接层转成引擎可用的 HTTP 代理
          </span>
        </div>

        <transition name="fade">
          <div v-if="testResult" class="test-result" :class="testResult.ok ? 'ok' : 'bad'">
            <Icon :name="testResult.ok ? 'check' : 'alert'" :size="15" />
            <span v-if="testResult.ok">
              连通正常 · 出口 IP <b class="mono">{{ testResult.ip || '未知' }}</b> · {{ testResult.latency_ms }} ms
              <em v-if="testResult.proxy">（{{ testResult.proxy }}）</em>
            </span>
            <span v-else>连接失败：{{ testResult.error }}</span>
          </div>
        </transition>
      </section>

      <section class="card sect">
        <div class="sect-head">
          <div class="sect-icon"><Icon name="bolt" :size="17" /></div>
          <div>
            <h2>下载与性能</h2>
            <p>并发任务数、分片线程数与封装方式</p>
          </div>
        </div>

        <div class="field">
          <span class="field-label">同时下载任务数 <b class="val mono">{{ form.maxConcurrent }}</b></span>
          <input v-model.number="form.maxConcurrent" type="range" min="1" max="8" step="1" class="range" :style="{ background: rangeFill }" />
          <div class="range-marks"><span>1</span><span>4</span><span>8</span></div>
        </div>

        <div class="two">
          <label class="field">
            <span class="field-label">分片线程数</span>
            <input v-model.number="form.threadCount" type="number" min="1" max="64" class="input" />
          </label>
          <label class="field">
            <span class="field-label">重试次数</span>
            <input v-model.number="form.retryCount" type="number" min="0" max="30" class="input" />
          </label>
        </div>

        <div class="field">
          <span class="field-label">默认封装格式</span>
          <div class="segmented">
            <button v-for="f in ['mp4', 'mkv', 'ts', 'none']" :key="f" :class="{ active: form.muxFormat === f }" @click="form.muxFormat = f">
              {{ f === 'none' ? '不合并' : f.toUpperCase() }}
            </button>
          </div>
        </div>

        <label class="check-row">
          <button class="switch" :class="{ on: form.binaryMerge }" @click.prevent="form.binaryMerge = !form.binaryMerge" />
          <div>
            <b>二进制合并</b>
            <span class="faint">速度更快，但部分播放器兼容性略差</span>
          </div>
        </label>
      </section>

      <section class="card sect">
        <div class="sect-head">
          <div class="sect-icon"><Icon name="link" :size="17" /></div>
          <div>
            <h2>请求与安全</h2>
            <p>默认 User-Agent 与访问令牌</p>
          </div>
        </div>

        <label class="field">
          <span class="field-label">默认 User-Agent</span>
          <textarea v-model="form.userAgent" class="textarea" rows="2" placeholder="Mozilla/5.0 ..." />
        </label>

        <label class="field">
          <span class="field-label">
            访问令牌
            <span v-if="form.tokenSet" class="chip chip-ok">已启用</span>
          </span>
          <div class="token-row">
            <input v-model="form.token" :type="showToken ? 'text' : 'password'" class="input mono" placeholder="留空则不需要登录" />
            <button class="btn btn-ghost btn-sm" @click="showToken = !showToken">
              {{ showToken ? '隐藏' : '显示' }}
            </button>
          </div>
          <span class="field-hint">设置后 API 需要携带该令牌；插件中也要填同样的值。留空表示局域网内免密。</span>
        </label>
      </section>

      <section class="card sect">
        <div class="sect-head">
          <div class="sect-icon"><Icon name="server" :size="17" /></div>
          <div>
            <h2>引擎信息</h2>
            <p>只读，由容器镜像提供</p>
          </div>
        </div>

        <div class="info-rows">
          <div class="info-row">
            <span>N_m3u8DL-RE</span>
            <b class="mono">{{ state.engine?.version || '未检测到' }}</b>
          </div>
          <div class="info-row">
            <span>可执行文件</span>
            <b class="mono ellipsis" :title="state.engine?.resolved || state.engine?.path">
              {{ state.engine?.resolved || state.engine?.path || '—' }}
            </b>
          </div>
          <div class="info-row">
            <span>二进制来源</span>
            <b>{{ engineSource }}</b>
          </div>
          <div class="info-row">
            <span>ffmpeg</span>
            <b class="mono ellipsis" :title="state.engine?.ffmpeg">{{ state.engine?.ffmpeg || '未检测到' }}</b>
          </div>
          <div class="info-row">
            <span>下载目录</span>
            <b class="mono">{{ state.config?.download_dir || '/downloads' }}</b>
          </div>
          <div class="info-row">
            <span>服务版本</span>
            <b class="mono">{{ state.config ? 'v1.0.0' : '—' }}</b>
          </div>
        </div>

        <div class="tip">
          <Icon name="spark" :size="14" />
          <span>下载目录由 docker-compose 的 volumes 映射，改宿主机路径即可，无需在此修改。</span>
        </div>
        <div class="tip">
          <Icon name="spark" :size="14" />
          <span>
            想用自己的二进制？放进 <code class="mono">./bin</code>（容器内 /data/bin），会优先于镜像内置版本，文件名固定为
            <code class="mono">N_m3u8DL-RE</code> 与 <code class="mono">ffmpeg</code>。
          </span>
        </div>
      </section>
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

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
  gap: 14px;
  align-items: start;
}
.sect {
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 15px;
}
.sect-head {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}
.sect-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  color: var(--accent-text);
  background: var(--accent-soft);
  border: 1px solid var(--accent-line);
  flex: none;
}
.sect-head h2 {
  font-size: 14.5px;
  margin-bottom: 3px;
}
.sect-head p {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.55;
}

.check-row {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  cursor: pointer;
}
.check-row b {
  display: block;
  font-size: 12.5px;
  font-weight: 550;
}
.check-row span {
  font-size: 11.5px;
}

.proxy-input {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.scheme-row {
  display: flex;
  gap: 6px;
}

.test-result {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  padding: 9px 12px;
  border-radius: 10px;
}
.test-result.ok {
  color: var(--ok);
  background: var(--ok-soft);
  border: 1px solid color-mix(in srgb, var(--ok) 26%, transparent);
}
.test-result.bad {
  color: var(--danger);
  background: var(--danger-soft);
  border: 1px solid color-mix(in srgb, var(--danger) 26%, transparent);
  word-break: break-word;
}
.test-result em {
  font-style: normal;
  opacity: 0.7;
}

.val {
  color: var(--accent-text);
  font-size: 12.5px;
}
.range {
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 5px;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--accent) 0%, var(--accent-2) 100%);
  outline: none;
  cursor: pointer;
}
.range::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #fff;
  border: 3px solid var(--accent);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.45);
}
.range-marks {
  display: flex;
  justify-content: space-between;
  font-size: 10.5px;
  color: var(--faint);
}

.two {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.token-row {
  display: flex;
  gap: 8px;
}

.theme-seg {
  align-self: flex-start;
}
.theme-swatch {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 11px;
  background: var(--surface);
  border: 1px solid var(--line);
  font-size: 11.5px;
  color: var(--muted);
}
.sw {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.sw i {
  width: 22px;
  height: 14px;
  border-radius: 5px;
  display: inline-block;
  border: 1px solid var(--line-strong);
}
.sw-light i {
  background: linear-gradient(135deg, #ffffff 40%, #dbe7ee);
}
.sw-dark i {
  background: linear-gradient(135deg, #1b242c 40%, #0a1016);
}
.sw-note {
  margin-left: auto;
  color: var(--faint);
  font-size: 11px;
}

.info-rows {
  display: flex;
  flex-direction: column;
  gap: 1px;
  background: var(--line);
  border: 1px solid var(--line);
  border-radius: 11px;
  overflow: hidden;
}
.info-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 9px 12px;
  background: var(--surface);
  font-size: 12px;
  color: var(--muted);
}
.info-row b {
  font-size: 11.5px;
  color: var(--text);
  font-weight: 520;
  max-width: 68%;
  text-align: right;
}

.tip {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  font-size: 11.5px;
  color: var(--faint);
  line-height: 1.6;
}
.tip svg {
  flex: none;
  margin-top: 1px;
}
.tip code {
  font-size: 11px;
  color: var(--accent-text);
}

@media (max-width: 760px) {
  .page-head {
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
    margin-bottom: 16px;
  }
  .grid {
    grid-template-columns: 1fr;
    gap: 12px;
  }
  .sect {
    padding: 16px;
    gap: 13px;
  }
  .two {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .token-row {
    flex-wrap: wrap;
  }
  .token-row .btn {
    flex: none;
  }
  .theme-swatch {
    flex-wrap: wrap;
    gap: 6px 10px;
  }
  .sw-note {
    margin-left: 0;
    flex-basis: 100%;
  }
  .info-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
  }
  .info-row b {
    max-width: 100%;
    text-align: left;
    word-break: break-all;
  }
}

</style>
