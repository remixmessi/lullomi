<script setup lang="ts">
import { computed, ref, defineAsyncComponent, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ListChecks,
  Bell,
  Library,
  Trash2,
  Files,
  BookOpen,
  ChartNoAxesColumn,
  Coins,
} from '@lucide/vue'
import { session } from '../shared/session'
import Logo from '../shared/Logo.vue'
import HeaderSearch from '../features/library/HeaderSearch.vue'
import Auth from '../features/account/Auth.vue'
import { message } from '../shared/http'
import PrimaryNav from './PrimaryNav.vue'
import LayoutChoice from './LayoutChoice.vue'
import { currentSection, useNavigation } from './navigation'

const OfflineDesk = defineAsyncComponent(() => import('../features/writing/OfflineDesk.vue'))
const user = session()
const route = useRoute()
const router = useRouter()
const navigation = useNavigation()
const section = computed(() => currentSection(route))
const rail = ref<HTMLElement>()
const menu = ref(false)
const account = ref<HTMLElement>()
const error = ref('')
const study = computed(() => section.value === 'resources' && route.params.panel !== 'library')
const tasks = computed(() => route.params.panel === 'tasks')
const notice = computed(() => route.query.notice === '1')
const taskQuery = computed(() => (tasks.value ? route.query.book : undefined))

user.init().catch((e) => (error.value = message(e)))
router.afterEach(() => {
  menu.value = false
  error.value = ''
})
// 窄屏只横向移动栏目，避免 scrollIntoView 同时滚动稿件或报告。
function revealSelection() {
  if (!rail.value) return
  for (const nav of rail.value.querySelectorAll('nav')) {
    if (nav.scrollWidth <= nav.clientWidth) continue
    const item = nav.querySelector<HTMLElement>('[aria-current], .chosen')
    if (!item) continue
    const bounds = nav.getBoundingClientRect()
    const selected = item.getBoundingClientRect()
    if (selected.left < bounds.left || selected.right > bounds.right) {
      nav.scrollLeft += selected.left - bounds.left - (bounds.width - selected.width) / 2
    }
  }
}
watch(rail, (element, _, cleanup) => {
  if (!element) return
  const resize = new ResizeObserver(revealSelection)
  resize.observe(element)
  // Teleport defer 可能晚于路由回调挂载，等高栏目互换也要定位。
  const target = element.querySelector('#section-nav')
  const mount = new MutationObserver(revealSelection)
  if (target) mount.observe(target, { childList: true })
  cleanup(() => {
    resize.disconnect()
    mount.disconnect()
  })
})
watch(router.currentRoute, revealSelection, { flush: 'post' })

watch(menu, (open, _, cleanup) => {
  if (!open) return
  function dismiss(event: Event) {
    if (!account.value?.contains(event.target as Node)) menu.value = false
  }
  document.addEventListener('pointerdown', dismiss)
  cleanup(() => document.removeEventListener('pointerdown', dismiss))
})
function clearWarning() {
  error.value = ''
  user.lockWarning = ''
}

async function leave() {
  try {
    await user.logout()
    await router.replace('/')
  } catch (e) {
    error.value = message(e)
  }
}
</script>

<template>
  <div
    v-if="error || user.lockWarning"
    class="alert error"
    role="alert"
    @click="clearWarning"
  >
    {{ error || user.lockWarning }}
  </div>
  <div v-if="!user.ready" class="loading">正在打开书架…</div>
  <!-- 离线副本可能比写作路由先就绪。等章节参数可用再定位本机稿件。 -->
  <div v-else-if="user.offline && !route.matched.length" class="loading">正在打开本机稿件…</div>
  <OfflineDesk v-else-if="user.offline" :cache="user.offline" />
  <Auth v-else-if="!user.me" />
  <RouterView
    v-else-if="route.name === 'write'"
    :key="user.me.id + route.path + String(route.query.copy ?? '')"
  />
  <template v-else>
    <header class="top page row">
      <Logo />
      <PrimaryNav v-if="navigation.mode === 'mixed'" />
      <div class="row right">
        <HeaderSearch :key="user.me.id" @open="menu = false" />
        <RouterLink
          :to="{ path: '/tasks', query: { book: taskQuery } }"
          aria-label="任务"
          :aria-current="tasks && !notice ? 'page' : undefined"
        >
          <ListChecks /><span>任务</span>
        </RouterLink>
        <RouterLink
          :to="{ path: '/tasks', query: { notice: '1', book: taskQuery } }"
          aria-label="通知"
          :aria-current="tasks && notice ? 'page' : undefined"
        >
          <Bell />
        </RouterLink>
        <div ref="account" @keydown.esc="menu = false">
          <button
            class="avatar"
            :class="String(user.me.preferences.avatar || 'initial')"
            aria-label="账号菜单"
            :aria-expanded="menu"
            @click="menu = !menu"
          >
            {{
              !user.me.preferences.avatar || user.me.preferences.avatar === 'initial'
                ? Array.from(user.me.display_name)[0]
                : ''
            }}
          </button>
          <div class="popover stack" v-if="menu">
            <strong>{{ user.me.display_name }}</strong>
            <RouterLink to="/profile">账号资料</RouterLink>
            <RouterLink to="/preferences">写作偏好</RouterLink>
            <RouterLink to="/account">个人空间与数据</RouterLink>
            <RouterLink to="/devices">账号与设备</RouterLink>
            <RouterLink to="/restore">恢复作品包</RouterLink>
            <RouterLink v-if="user.me.is_staff" to="/admin">站点管理</RouterLink>
            <LayoutChoice @change="menu = false" />
            <button @click="leave">退出登录</button>
          </div>
        </div>
      </div>
    </header>
    <div class="app-body">
      <aside ref="rail" class="rail">
        <div class="rail-content">
          <PrimaryNav v-if="navigation.mode === 'side'" vertical />
          <nav v-if="section === 'resources'" aria-label="创作资源栏目">
            <RouterLink class="item" to="/library"><Files />个人素材</RouterLink>
            <RouterLink
              class="item"
              to="/study"
              :aria-current="study ? 'location' : undefined"
              :class="{ chosen: study }"
            >
              <BookOpen />拆书
            </RouterLink>
          </nav>
          <nav v-if="section === 'statistics'" aria-label="创作数据栏目">
            <RouterLink class="item" to="/stats"><ChartNoAxesColumn />字数与目标</RouterLink>
            <RouterLink class="item" to="/usage"><Coins />用量与费用</RouterLink>
          </nav>
          <nav v-if="section === 'books' && !route.params.id" aria-label="书架栏目">
            <RouterLink class="item" to="/"><Library />我的作品</RouterLink>
            <RouterLink class="item" to="/trash"><Trash2 />回收站</RouterLink>
          </nav>
          <!-- 作品、AI 和管理页保留各自的操作与离开保护，共用侧栏位置。 -->
          <div id="section-nav"></div>
        </div>
      </aside>
      <div class="view">
        <RouterView :key="user.me.id + route.path" />
      </div>
    </div>
  </template>
</template>
