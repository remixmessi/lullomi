import { ref, watch } from 'vue'
import { defineStore } from 'pinia'
import { BookOpen, Library, ChartNoAxesColumn, Blocks } from '@lucide/vue'
import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { session } from '../shared/session'

export const sections = [
  { key: 'books', label: '作品书架', to: '/', icon: BookOpen },
  { key: 'resources', label: '创作资源', to: '/library', icon: Library },
  { key: 'statistics', label: '创作数据', to: '/stats', icon: ChartNoAxesColumn },
  { key: 'ai', label: 'AI 工具', to: '/models', icon: Blocks },
] as const

export function currentSection(route: RouteLocationNormalizedLoaded) {
  const path = route.path.replace(/\/$/, '') || '/'
  if (['/', '/new', '/import', '/trash'].includes(path) || path.startsWith('/book/')) return 'books'
  if (path === '/library' || path === '/study' || path.startsWith('/study/')) return 'resources'
  if (path === '/stats' || path === '/usage') return 'statistics'
  if (path === '/models') return 'ai'
}

export const useNavigation = defineStore('navigation', () => {
  const user = session()
  const mode = ref<'side' | 'mixed'>('side')
  const storage = () => (user.shared ? sessionStorage : localStorage)
  const key = () => 'lullomi.navigation.' + user.me?.id
  watch(
    [() => user.me?.id, () => user.shared],
    ([owner]) => {
      mode.value = 'side'
      if (!owner) return
      try {
        if (storage().getItem(key()) === 'mixed') mode.value = 'mixed'
      } catch {
        /* 浏览器禁用存储时使用默认布局。 */
      }
    },
    { immediate: true, flush: 'sync' },
  )

  function select(value: string) {
    mode.value = value === 'mixed' ? 'mixed' : 'side'
    if (!user.me) return
    try {
      storage().setItem(key(), mode.value)
    } catch {
      /* 存储不可用时，当前页面仍可切换。 */
    }
  }
  return { mode, select }
})
