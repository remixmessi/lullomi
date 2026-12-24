<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Search } from '@lucide/vue'
import { START_LOCATION, useRoute, useRouter } from 'vue-router'
import { session } from '../../shared/session'
import SearchBox from './SearchBox.vue'
import { pendingQuery } from '../writing/search'

const emit = defineEmits<{ open: [] }>()
const route = useRoute()
const router = useRouter()
const user = session()
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const box = ref<InstanceType<typeof SearchBox>>()
const open = ref(false)
const word = ref('')
const submitting = ref(false)
const scope = computed(() => {
  if (route.path.startsWith('/book/')) return route.params.id
  if (route.query.notice === '1' || route.path === '/') return
  return typeof route.query.book === 'string' ? route.query.book : undefined
})

async function expand() {
  emit('open')
  open.value = true
  await nextTick()
  box.value?.focus()
}
function close(restoreFocus = false) {
  open.value = false
  word.value = ''
  if (restoreFocus) nextTick(() => trigger.value?.focus())
}
function dismiss(event: Event) {
  if (!root.value?.contains(event.target as Node)) close()
}
watch(open, (visible, _, cleanup) => {
  if (!visible) return
  document.addEventListener('pointerdown', dismiss)
  document.addEventListener('focusin', dismiss)
  cleanup(() => {
    document.removeEventListener('pointerdown', dismiss)
    document.removeEventListener('focusin', dismiss)
  })
})
// 首屏路由可能迟于账号信息就绪。初次解析完成时保留作者已展开的输入框。
watch(router.currentRoute, (_, previous) => {
  if (previous !== START_LOCATION) close()
})
async function submit(keyword: string) {
  const owner = user.me?.id
  if (!owner || submitting.value) return
  submitting.value = true
  try {
    await router.isReady()
    if (user.me?.id !== owner) return
    if (route.params.panel !== 'search') {
      const book = scope.value
      const failure = await router.push({
        path: '/search',
        query: typeof book === 'string' ? { book } : {},
      })
      if (failure) return
    }
    if (user.me?.id === owner && route.params.panel === 'search') {
      pendingQuery.value = { owner, keyword }
      close()
    }
  } finally {
    submitting.value = false
  }
}
</script>
<template>
  <div ref="root" class="header-search" @keydown.esc="!$event.isComposing && close(true)">
    <button
      ref="trigger"
      type="button"
      title="搜索"
      :aria-label="open ? '收起搜索' : route.params.panel === 'search' ? '展开搜索' : '搜索'"
      :aria-expanded="open"
      @click="open ? close(true) : expand()"
    >
      <Search /><span>搜索</span>
    </button>
    <SearchBox
      v-if="open"
      ref="box"
      v-model="word"
      compact
      :placeholder="scope ? '搜索当前作品' : '搜索全部作品'"
      :disabled="submitting"
      @search="submit"
      @close="close(true)"
    />
  </div>
</template>
<style scoped>
.header-search {
  position: relative;
  display: flex;
  justify-content: flex-end;
  min-width: 0;
}
.header-search > button {
  min-height: 40px;
  min-width: 28px;
  color: #445848;
}
.header-search > button:hover {
  color: var(--primary);
}
button[aria-expanded='true'] {
  position: absolute;
  visibility: hidden;
}
@media (min-width: 821px) {
  :global(.top:has(.header-search form) > .right) {
    flex: 1;
    min-width: 0;
    justify-content: flex-end;
    white-space: nowrap;
  }
  .header-search:has(form) {
    flex: 0 1 304px;
  }
  form {
    width: 100%;
    flex: none;
    min-width: 156px;
  }
}
@media (min-width: 1081px) {
  form {
    min-width: 202px;
  }
}
@media (max-width: 1080px) {
  span {
    display: none;
  }
}
@media (min-width: 821px) and (max-width: 920px) {
  /* 为展开预留一行输入空间，开合时两侧导航保持原位。 */
  :global(.top:has(.header-search)) {
    gap: 20px;
  }
  :global(.top:has(.header-search) > nav) {
    gap: 16px;
  }
}
@media (max-width: 820px) {
  :global(.top:has(.header-search form) > .logo) {
    visibility: hidden;
  }
  :global(.top:has(.header-search form) .right > :not(.header-search)) {
    visibility: hidden;
  }
  .header-search {
    position: static;
  }
  form {
    position: absolute;
    top: 13px;
    right: var(--page-gutter);
    width: calc(100% - 2 * var(--page-gutter));
  }
}
</style>
