<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import Icon from './components/Icon.vue'
import { bootstrap, runningTasks, state, toasts } from './store'
import { themeResolved, toggleTheme } from './theme'

const route = useRoute()

const nav = [
  { to: '/', label: '新建下载', short: '下载', icon: 'plus', exact: true },
  { to: '/tasks', label: '任务队列', short: '任务', icon: 'list' },
  { to: '/library', label: '资源库', short: '资源', icon: 'library' },
  { to: '/captures', label: '捕获中心', short: '捕获', icon: 'capture' },
  { to: '/settings', label: '设置', short: '设置', icon: 'settings' },
]

const activeCount = computed(() => runningTasks.value.length)
const proxyLabel = computed(() => {
  const p = state.config?.proxy
  if (!p?.enabled) return '直连'
  try {
    const u = new URL(p.url)
    return u.protocol.replace(':', '').toUpperCase()
  } catch {
    return '代理'
  }
})

onMounted(bootstrap)
</script>

<template>
  <div class="shell">
    <header class="m-top">
      <div class="m-brand">
        <span class="m-mark"><Icon name="play" :size="13" :stroke="2" /></span>
        <b>M3U8 Studio</b>
      </div>
      <div class="m-actions">
        <span class="m-status" :class="{ off: !state.connected }">
          <span class="dot" :class="{ off: !state.connected }" />
          {{ state.connected ? proxyLabel : '离线' }}
        </span>
        <button class="theme-btn m" :title="themeResolved === 'dark' ? '切换到明亮主题' : '切换到深色主题'" @click="toggleTheme">
          <Icon :name="themeResolved === 'dark' ? 'sun' : 'moon'" :size="16" />
        </button>
      </div>
    </header>

    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark"><Icon name="play" :size="17" :stroke="2" /></div>
        <div class="brand-text">
          <strong>M3U8 Studio</strong>
          <span>N_m3u8DL-RE Web</span>
        </div>
      </div>

      <nav class="nav">
        <router-link
          v-for="item in nav"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          :class="{ active: item.exact ? route.path === '/' : route.path.startsWith(item.to) }"
        >
          <Icon :name="item.icon" :size="17" />
          <span class="nav-label"><span class="nav-full">{{ item.label }}</span><span class="nav-short">{{ item.short }}</span></span>
          <span v-if="item.to === '/tasks' && activeCount" class="nav-badge">{{ activeCount }}</span>
          <span v-if="item.to === '/captures' && state.captures.length" class="nav-badge subtle">{{
            state.captures.length
          }}</span>
        </router-link>
      </nav>

      <div class="spacer" />

      <div class="side-foot">
        <router-link to="/settings" class="status-card">
          <div class="status-row">
            <span class="dot" :class="{ off: !state.connected }" />
            <span class="status-title">{{ state.connected ? '服务已连接' : '连接中断' }}</span>
          </div>
          <div class="status-meta">
            <span class="mono truncate">{{
              state.engine?.version ? 'RE ' + state.engine.version.split('+')[0] : '引擎检测中'
            }}</span>
            <span class="status-sep" />
            <span>{{ proxyLabel }}</span>
          </div>
        </router-link>
        <button
          class="theme-btn"
          :title="themeResolved === 'dark' ? '切换到明亮主题' : '切换到深色主题'"
          @click="toggleTheme"
        >
          <Icon :name="themeResolved === 'dark' ? 'sun' : 'moon'" :size="17" />
        </button>
      </div>
    </aside>

    <main class="main">
      <router-view v-slot="{ Component }">
        <transition name="page" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>

    <div class="toast-stack">
      <transition-group name="toast">
        <div v-for="t in toasts" :key="t.id" class="toast" :class="`tone-${t.tone}`">
          <Icon :name="t.tone === 'ok' ? 'check' : t.tone === 'danger' ? 'alert' : 'spark'" :size="15" />
          <span>{{ t.message }}</span>
        </div>
      </transition-group>
    </div>
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  height: 100%;
  position: relative;
  z-index: 1;
}

.sidebar {
  width: var(--sidebar-w);
  flex: none;
  display: flex;
  flex-direction: column;
  gap: 22px;
  padding: 22px 14px 16px;
  border-right: 1px solid var(--line);
  background: var(--sidebar-bg);
  backdrop-filter: blur(24px);
  transition: background 0.25s var(--ease), border-color 0.25s var(--ease);
}

.brand {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 0 8px;
}
.brand-mark {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  color: #fff;
  background: linear-gradient(140deg, var(--btn-from), var(--accent-2));
  box-shadow: 0 8px 20px -10px rgba(3, 105, 161, 0.8), inset 0 1px 0 rgba(255, 255, 255, 0.24);
}
.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}
.brand-text strong {
  font-size: 14.5px;
  letter-spacing: -0.01em;
  font-weight: 650;
}
.brand-text span {
  font-size: 10.5px;
  color: var(--faint);
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.nav {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 11px;
  height: 40px;
  padding: 0 12px;
  border-radius: 11px;
  color: var(--muted);
  font-size: 13.5px;
  font-weight: 520;
  position: relative;
  transition: background 0.16s var(--ease), color 0.16s;
}
.nav-item:hover {
  background: var(--hover);
  color: var(--text);
}
.nav-item.active {
  background: linear-gradient(90deg, var(--accent-soft), transparent);
  color: var(--text);
}
.nav-item.active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 10px;
  bottom: 10px;
  width: 2.5px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--accent), var(--accent-2));
}
.nav-label {
  flex: 1;
}
.nav-short {
  display: none;
}
.nav-badge {
  min-width: 20px;
  height: 19px;
  padding: 0 6px;
  border-radius: 6px;
  background: var(--accent);
  color: #04211d;
  font-size: 11px;
  font-weight: 700;
  display: grid;
  place-items: center;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 3px 10px -4px rgba(13, 148, 136, 0.8);
}
.nav-badge.subtle {
  background: var(--surface-2);
  color: var(--muted);
  box-shadow: none;
  font-weight: 600;
}

.side-foot {
  display: flex;
  gap: 8px;
  align-items: stretch;
  margin: 0 4px;
}
.status-card {
  flex: 1;
  min-width: 0;
  padding: 11px 12px;
  border-radius: 13px;
  border: 1px solid var(--line);
  background: var(--surface);
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: border-color 0.16s, background 0.16s;
}
.status-card:hover {
  border-color: var(--line-strong);
  background: var(--hover);
}
.status-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.status-title {
  font-size: 12.5px;
  font-weight: 560;
}
.dot.off {
  background: var(--danger);
  animation: none;
  box-shadow: 0 0 0 3px var(--danger-soft);
}
.status-meta {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 11px;
  color: var(--faint);
  min-width: 0;
}
.truncate {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.status-sep {
  width: 1px;
  height: 9px;
  background: var(--line-strong);
  flex: none;
}

.theme-btn {
  width: 42px;
  flex: none;
  border-radius: 13px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--muted);
  display: grid;
  place-items: center;
  transition: background 0.16s, color 0.16s, border-color 0.16s, transform 0.2s var(--ease);
}
.theme-btn:hover {
  background: var(--hover);
  border-color: var(--line-strong);
  color: var(--accent);
  transform: rotate(-12deg);
}

/* ---------------- 手机端顶部栏（桌面隐藏） ---------------- */
.m-top {
  display: none;
}

.main {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 30px 34px 60px;
}

.toast-stack {
  position: fixed;
  right: 26px;
  bottom: 26px;
  display: flex;
  flex-direction: column;
  gap: 9px;
  z-index: 90;
}
.toast {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--toast-bg);
  border: 1px solid var(--line-strong);
  box-shadow: var(--shadow);
  font-size: 13px;
  max-width: 380px;
  backdrop-filter: blur(16px);
  color: var(--text);
}
.toast.tone-ok {
  border-color: color-mix(in srgb, var(--ok) 34%, transparent);
}
.toast.tone-ok svg {
  color: var(--ok);
}
.toast.tone-danger {
  border-color: color-mix(in srgb, var(--danger) 34%, transparent);
}
.toast.tone-danger svg {
  color: var(--danger);
}
.toast.tone-warn {
  border-color: color-mix(in srgb, var(--warn) 34%, transparent);
}
.toast.tone-warn svg {
  color: var(--warn);
}
.toast.tone-info svg {
  color: var(--accent);
}
.toast-enter-active,
.toast-leave-active {
  transition: all 0.24s var(--ease);
}
.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(10px) scale(0.97);
}

@media (max-width: 1080px) {
  .sidebar {
    width: 76px;
    align-items: center;
    padding: 20px 10px;
  }
  .brand-text,
  .nav-label,
  .nav-badge,
  .status-meta,
  .status-title {
    display: none;
  }
  .nav-item {
    justify-content: center;
    padding: 0;
    width: 40px;
  }
  .side-foot {
    flex-direction: column;
    align-items: center;
  }
  .status-card {
    padding: 10px;
    width: 42px;
    align-items: center;
  }
  .main {
    padding: 24px 20px 50px;
  }
}

/* ---------------- 手机：顶部栏 + 底部导航 ---------------- */
@media (max-width: 760px) {
  .shell {
    flex-direction: column;
  }

  .m-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex: none;
    padding: calc(10px + env(safe-area-inset-top)) 16px 10px;
    border-bottom: 1px solid var(--line);
    background: var(--sidebar-bg);
    backdrop-filter: blur(20px);
    z-index: 40;
  }
  .m-brand {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  .m-brand b {
    font-size: 14px;
    font-weight: 650;
    letter-spacing: -0.01em;
  }
  .m-mark {
    width: 24px;
    height: 24px;
    border-radius: 8px;
    display: grid;
    place-items: center;
    color: #fff;
    background: linear-gradient(140deg, var(--btn-from), var(--accent-2));
    flex: none;
  }
  .m-actions {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .m-status {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 11px;
    color: var(--muted);
    padding: 0 9px;
    height: 26px;
    border-radius: 8px;
    background: var(--surface);
    border: 1px solid var(--line);
    max-width: 130px;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
  .m-status.off {
    color: var(--danger);
  }
  .theme-btn.m {
    width: 34px;
    height: 34px;
    border-radius: 10px;
  }

  /* 侧边栏变成底部导航 */
  .sidebar {
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    width: 100%;
    height: auto;
    flex-direction: row;
    align-items: center;
    gap: 0;
    padding: 6px 6px calc(6px + env(safe-area-inset-bottom));
    border-right: none;
    border-top: 1px solid var(--line);
    background: var(--sidebar-bg);
    backdrop-filter: blur(22px);
    z-index: 50;
  }
  .sidebar .brand,
  .sidebar .side-foot {
    display: none;
  }
  .nav {
    flex: 1;
    flex-direction: row;
    justify-content: space-around;
    gap: 2px;
  }
  .nav-item {
    flex-direction: column;
    gap: 2px;
    width: auto;
    flex: 1;
    height: 48px;
    padding: 0;
    border-radius: 12px;
    justify-content: center;
    font-size: 10.5px;
  }
  .nav-item.active::before {
    left: 50%;
    top: 0;
    bottom: auto;
    width: 16px;
    height: 2px;
    transform: translateX(-50%);
    background: linear-gradient(90deg, var(--accent), var(--accent-2));
  }
  .nav-label {
    display: block;
    flex: none;
    font-size: 10.5px;
    white-space: nowrap;
  }
  .nav-full {
    display: none;
  }
  .nav-short {
    display: inline;
  }
  .nav-badge {
    position: absolute;
    top: 3px;
    right: 50%;
    transform: translateX(18px);
    min-width: 15px;
    height: 15px;
    padding: 0 4px;
    font-size: 9.5px;
    border-radius: 5px;
    box-shadow: none;
  }

  .main {
    flex: 1;
    min-height: 0;
    padding: 18px 14px calc(84px + env(safe-area-inset-bottom));
  }

  .toast-stack {
    left: 14px;
    right: 14px;
    bottom: calc(76px + env(safe-area-inset-bottom));
  }
  .toast {
    max-width: none;
    font-size: 12.5px;
  }
}
</style>
