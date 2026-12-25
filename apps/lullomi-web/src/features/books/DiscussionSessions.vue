<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { MessageSquarePlus, RefreshCw, Search, Trash2 } from '@lucide/vue'
import { list, message, taskLabels, type S } from '../../shared/http'

const props = defineProps<{
  current: string
  status?: string
  busy: boolean
  unsent: string[]
  removed: string[]
  queueVersion?: number
}>()
const emit = defineEmits<{ select: [id: string]; remove: [row: S['ConversationSummary']] }>()
const rows = ref<S['ConversationSummary'][]>([])
const term = ref('')
const error = ref('')
const loading = ref(true)
const time = new Intl.DateTimeFormat('zh-CN', {
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})
const matches = computed(() => {
  const needle = term.value.trim().toLocaleLowerCase()
  return rows.value.filter((row) =>
    [row.title, row.question].some((text) => text?.toLocaleLowerCase().includes(needle)),
  )
})
let version = 0
let timer = 0
async function refresh() {
  const token = ++version
  clearTimeout(timer)
  loading.value = true
  try {
    const result = await list<S['ConversationSummary']>('/me/book-discussions')
    if (token !== version) return
    rows.value = result
    error.value = ''
  } catch (e) {
    if (token === version) error.value = message(e)
  } finally {
    if (token === version) {
      loading.value = false
      if (
        rows.value.some(
          (row) => row.id !== props.current && ['running', 'queued'].includes(row.status),
        )
      )
        timer = window.setTimeout(refresh, 6000)
    }
  }
}
function select(id: string) {
  term.value = ''
  emit('select', id)
}
watch(
  () => [props.current, props.status, props.queueVersion, props.removed],
  () => {
    rows.value = rows.value.filter((row) => !props.removed.includes(row.id))
    void refresh()
  },
)
onMounted(() => {
  void refresh()
  window.addEventListener('focus', refresh)
})
onBeforeUnmount(() => {
  version++
  clearTimeout(timer)
  window.removeEventListener('focus', refresh)
})
</script>
<template>
  <nav class="sessions stack" aria-label="策划对话列表">
    <button class="outline new" :disabled="busy" @click="select('')">
      <MessageSquarePlus />另开对话
    </button>
    <label class="filter"
      ><Search /><input v-model="term" type="search" aria-label="搜索对话" placeholder="搜索对话"
    /></label>
    <div class="row between">
      <strong>最近对话</strong>
      <button aria-label="刷新对话列表" title="刷新对话列表" :disabled="loading" @click="refresh">
        <RefreshCw />
      </button>
    </div>
    <small v-if="error" role="alert" class="error">对话列表读取失败，{{ error }}</small>
    <small v-else-if="!matches.length">{{
      loading ? '正在读取…' : term ? '没有匹配的对话' : '发送后可在这里继续对话。'
    }}</small>
    <div class="sessions-body">
      <div v-for="row in matches" :key="row.id" class="thread">
        <button
          class="open"
          :disabled="busy"
          :aria-current="row.id === current ? 'page' : undefined"
          :aria-label="row.title || row.question"
          :title="row.title || row.question"
          @click="select(row.id)"
        >
          <span class="cut">{{ row.title || row.question }}</span>
          <small class="row between">
            <span v-if="unsent.includes(row.id)">有草稿</span>
            <span v-else-if="row.status === 'completed'">可继续</span>
            <span v-else>{{ row.status === 'cancelled' ? '已停止' : taskLabels[row.status] }}</span>
            <time v-if="row.created_at" :datetime="row.created_at">{{
              time.format(new Date(row.created_at))
            }}</time>
          </small>
        </button>
        <button
          class="remove"
          title="删除对话"
          :aria-label="'删除对话 ' + (row.title || row.question)"
          :disabled="busy"
          @click="emit('remove', row)"
        >
          <Trash2 />
        </button>
      </div>
    </div>
  </nav>
</template>
<style scoped>
.sessions {
  gap: 12px;
  height: 100%;
  min-height: 0;
}
.sessions-body {
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
}
.new {
  background: var(--paper);
}
.filter {
  position: relative;
}
.filter svg {
  position: absolute;
  left: 12px;
  top: 11px;
  color: var(--muted);
}
.filter input {
  padding: 7px 10px 7px 35px;
  min-height: 38px;
  background: transparent;
}
.sessions strong {
  font-size: 13px;
  color: var(--muted);
  padding-left: 10px;
}
.sessions .row button {
  padding: 5px 10px;
}
.sessions .row svg {
  width: 14px;
}
.thread {
  position: relative;
  border-radius: 16px;
}
.open {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  width: 100%;
  padding: 12px 10px;
  border-radius: 16px;
  gap: 4px;
  color: inherit;
  text-align: left;
}
.thread:hover {
  background: var(--soft);
}
.open[aria-current] {
  background: #d2e1ce;
  color: var(--ink);
  font-weight: 600;
}
.open .cut {
  padding-right: 27px;
}
.remove {
  position: absolute;
  right: 3px;
  top: 4px;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  color: var(--muted);
}
.remove svg {
  width: 15px;
}
.remove:hover,
.remove:focus-visible {
  color: #973d29;
  background: #f6e5dc;
}
@media (pointer: coarse) {
  .remove {
    top: 1px;
    width: 42px;
    height: 42px;
  }
  .open .cut {
    padding-right: 36px;
  }
}
.thread small {
  font-size: 12px;
  gap: 6px;
  font-weight: 400;
}
.thread time {
  flex: none;
}
dialog .sessions {
  height: min(62dvh, 520px);
}
</style>
