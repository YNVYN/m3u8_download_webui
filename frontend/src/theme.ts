import { ref } from 'vue'

export type ThemeMode = 'system' | 'light' | 'dark'
export type ResolvedTheme = 'light' | 'dark'

const KEY = 'm3u8_theme'
const META_COLOR: Record<ResolvedTheme, string> = { dark: '#07090c', light: '#f3f6f8' }

export const themeMode = ref<ThemeMode>('system')
export const themeResolved = ref<ResolvedTheme>('dark')

let media: MediaQueryList | null = null

function systemTheme(): ResolvedTheme {
  return window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
}

function apply(mode: ThemeMode) {
  const resolved: ResolvedTheme = mode === 'system' ? systemTheme() : mode
  themeMode.value = mode
  themeResolved.value = resolved
  document.documentElement.dataset.theme = resolved
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', META_COLOR[resolved])
}

export function setTheme(mode: ThemeMode) {
  try {
    localStorage.setItem(KEY, mode)
  } catch {
    /* 隐私模式下忽略 */
  }
  apply(mode)
}

/** 快速切换：在当前实际外观的反面 */
export function toggleTheme() {
  setTheme(themeResolved.value === 'dark' ? 'light' : 'dark')
}

export function initTheme() {
  let stored: string | null = null
  try {
    stored = localStorage.getItem(KEY)
  } catch {
    stored = null
  }
  const mode: ThemeMode = stored === 'light' || stored === 'dark' || stored === 'system' ? stored : 'system'
  apply(mode)

  if (!media) {
    media = window.matchMedia('(prefers-color-scheme: light)')
    media.addEventListener('change', () => {
      if (themeMode.value === 'system') apply('system')
    })
  }
}
