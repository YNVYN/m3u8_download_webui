<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Icon from '../components/Icon.vue'
import { api, type LibraryItem } from '../api'
import { toast } from '../store'
import { formatBytes, relativeTime } from '../utils'

const path = ref('')
const items = ref<LibraryItem[]>([])
const crumbs = ref<{ name: string; path: string }[]>([])
const loading = ref(false)
const confirming = ref('')
const playing = ref<LibraryItem | null>(null)

const PLAYABLE = ['mp4', 'mkv', 'webm', 'ts', 'mov', 'm4a', 'mp3', 'aac', 'flac', 'wav']

const files = computed(() => items.value.filter((i) => !i.is_dir))
const totalSize = computed(() => files.value.reduce((acc, f) => acc + f.size, 0))

onMounted(() => load(''))

async function load(target: string) {
  loading.value = true
  try {
    const res = await api.library(target)
    items.value = res.items
    crumbs.value = res.crumbs
    path.value = res.path
  } catch (err: any) {
    toast(err?.message || '读取目录失败', 'danger')
  } finally {
    loading.value = false
  }
}

function open(item: LibraryItem) {
  if (item.is_dir) load(item.path)
  else if (PLAYABLE.includes(item.ext)) playing.value = item
}

async function remove(item: LibraryItem) {
  if (confirming.value !== item.path) {
    confirming.value = item.path
    setTimeout(() => {
      if (confirming.value === item.path) confirming.value = ''
    }, 3500)
    return
  }
  try {
    await api.deleteFile(item.path)
    items.value = items.value.filter((i) => i.path !== item.path)
    confirming.value = ''
    toast('已删除', 'ok')
  } catch (err: any) {
    toast(err?.message || '删除失败', 'danger')
  }
}

function fileIcon(item: LibraryItem): string {
  if (item.is_dir) return 'folder'
  if (['mp4', 'mkv', 'webm', 'ts', 'mov', 'flv'].includes(item.ext)) return 'film'
  if (['m4a', 'mp3', 'aac', 'flac', 'wav'].includes(item.ext)) return 'audio'
  if (['srt', 'ass', 'vtt'].includes(item.ext)) return 'subtitle'
  return 'file'
}

function sizeOf(n: number) {
  return n ? formatBytes(n) : '—'
}
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div>
        <h1>资源库</h1>
        <p class="page-sub">所有已完成的成品都在这里，可直接在线播放或下载到本地</p>
      </div>
      <div class="head-chips">
        <span class="chip">{{ files.length }} 个文件</span>
        <span class="chip">{{ formatBytes(totalSize) }}</span>
        <button class="btn btn-ghost btn-sm" @click="load(path)">
          <Icon name="refresh" :size="14" :class="{ spin: loading }" /> 刷新
        </button>
      </div>
    </header>

    <div class="crumb-bar card">
      <button class="crumb" :class="{ current: !crumbs.length }" @click="load('')">
        <Icon name="folder" :size="14" /> 根目录
      </button>
      <template v-for="c in crumbs" :key="c.path">
        <Icon name="chevron" :size="12" class="crumb-sep" />
        <button class="crumb" :class="{ current: c.path === path }" @click="load(c.path)">{{ c.name }}</button>
      </template>
    </div>

    <div v-if="!items.length && !loading" class="empty card">
      <div class="empty-icon"><Icon name="library" :size="24" /></div>
      <h2>这里还空着</h2>
      <p>下载完成的任务会自动出现在这个目录。</p>
      <router-link to="/" class="btn btn-primary btn-sm"><Icon name="plus" :size="15" /> 新建下载</router-link>
    </div>

    <div v-else class="list card">
      <div class="list-head">
        <span>名称</span>
        <span class="col-size">大小</span>
        <span class="col-time">更新时间</span>
        <span class="col-act" />
      </div>
      <div
        v-for="item in items"
        :key="item.path"
        class="row"
        :class="{ clickable: item.is_dir || PLAYABLE.includes(item.ext) }"
        @dblclick="open(item)"
      >
        <button class="row-name" @click="open(item)">
          <span class="file-icon" :class="{ dir: item.is_dir }"><Icon :name="fileIcon(item)" :size="16" /></span>
          <span class="name-text ellipsis">{{ item.name }}</span>
          <span v-if="item.ext" class="ext faint">{{ item.ext.toUpperCase() }}</span>
        </button>
        <span class="col-size mono">{{ item.is_dir ? '—' : sizeOf(item.size) }}</span>
        <span class="col-time faint">{{ relativeTime(item.mtime) }}</span>
        <span class="col-act">
          <a v-if="!item.is_dir" class="btn-icon" :href="item.url" :download="item.name" title="下载">
            <Icon name="download" :size="15" />
          </a>
          <button v-if="!item.is_dir" class="btn-icon" title="播放" @click.stop="playing = item">
            <Icon name="play" :size="15" />
          </button>
          <button
            class="btn-icon"
            :class="{ 'danger-hint': confirming === item.path }"
            :title="confirming === item.path ? '再次点击确认删除' : '删除'"
            @click.stop="remove(item)"
          >
            <Icon name="trash" :size="15" />
          </button>
        </span>
      </div>
    </div>

    <transition name="fade">
      <div v-if="playing" class="player-mask" @click.self="playing = null">
        <div class="player">
          <div class="player-head">
            <div class="ellipsis">{{ playing.name }}</div>
            <button class="btn-icon" @click="playing = null"><Icon name="close" :size="17" /></button>
          </div>
          <video :src="playing.url" controls autoplay class="player-video" />
          <div class="player-foot">
            <span class="faint mono">{{ formatBytes(playing.size) }}</span>
            <a class="btn btn-ghost btn-sm" :href="playing.url" :download="playing.name">
              <Icon name="download" :size="14" /> 下载到本地
            </a>
          </div>
        </div>
      </div>
    </transition>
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
  align-items: center;
  gap: 8px;
}

.crumb-bar {
  display: flex;
  align-items: center;
  gap: 3px;
  padding: 9px 12px;
  margin-bottom: 12px;
  overflow-x: auto;
}
.crumb {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 27px;
  padding: 0 9px;
  border-radius: 8px;
  font-size: 12.5px;
  color: var(--muted);
  white-space: nowrap;
}
.crumb:hover {
  background: var(--hover);
  color: var(--text);
}
.crumb.current {
  color: var(--text);
  background: var(--hover);
}
.crumb-sep {
  color: var(--faint);
  flex: none;
}

.list {
  overflow: hidden;
}
.list-head {
  display: grid;
  grid-template-columns: 1fr 110px 110px 108px;
  gap: 8px;
  padding: 10px 18px;
  font-size: 11px;
  color: var(--faint);
  border-bottom: 1px solid var(--line);
  letter-spacing: 0.03em;
}
.row {
  display: grid;
  grid-template-columns: 1fr 110px 110px 108px;
  gap: 8px;
  align-items: center;
  padding: 8px 18px;
  border-bottom: 1px solid var(--line);
  transition: background 0.14s;
}
.row:last-child {
  border-bottom: none;
}
.row:hover {
  background: var(--hover);
}
.row.clickable:hover .name-text {
  color: var(--accent);
}
.row-name {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  text-align: left;
  height: 38px;
}
.file-icon {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  color: var(--accent-text);
  background: var(--accent-soft);
  border: 1px solid var(--accent-line);
  flex: none;
}
.file-icon.dir {
  color: var(--warn);
  background: var(--warn-soft);
  border-color: color-mix(in srgb, var(--warn) 24%, transparent);
}
.name-text {
  font-size: 13px;
  min-width: 0;
}
.ext {
  font-size: 10px;
  letter-spacing: 0.04em;
}
.col-size,
.col-time {
  font-size: 12px;
  color: var(--muted);
}
.col-act {
  display: flex;
  justify-content: flex-end;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
}
.row:hover .col-act {
  opacity: 1;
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
  margin-bottom: 4px;
}

.player-mask {
  position: fixed;
  inset: 0;
  background: var(--mask);
  backdrop-filter: blur(10px);
  display: grid;
  place-items: center;
  z-index: 80;
  padding: 30px;
}
.player {
  width: min(1000px, 92vw);
  border-radius: 18px;
  border: 1px solid var(--line-strong);
  background: var(--panel-solid);
  box-shadow: var(--shadow);
  overflow: hidden;
}
.player-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px 12px 18px;
  font-size: 13px;
  border-bottom: 1px solid var(--line);
}
.player-video {
  width: 100%;
  max-height: 72vh;
  background: #000;
  display: block;
}
.player-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px;
  border-top: 1px solid var(--line);
}

@media (max-width: 760px) {
  .page-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 10px;
    margin-bottom: 16px;
  }
  .head-chips {
    flex-wrap: wrap;
  }
  .crumb-bar {
    padding: 7px 10px;
  }
  .list-head {
    display: none;
  }
  .row {
    grid-template-columns: 1fr auto;
    padding: 8px 12px;
    gap: 8px;
  }
  .col-size,
  .col-time {
    display: none;
  }
  .col-act {
    opacity: 1;
    gap: 0;
  }
  .row-name {
    height: 44px;
  }
  .name-text {
    font-size: 12.5px;
  }
  .ext {
    display: none;
  }
  .file-icon {
    width: 28px;
    height: 28px;
  }
  .player-mask {
    padding: 10px;
  }
  .player-video {
    max-height: 58vh;
  }
  .player-foot {
    flex-wrap: wrap;
    gap: 8px;
  }
}

</style>
