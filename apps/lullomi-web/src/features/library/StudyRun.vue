<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { BookOpen, RefreshCw, ChevronLeft, ChevronRight } from '@lucide/vue'
import { api, list, taskLabels, useAction, message, type S } from '../../shared/http'
import { useRoute } from 'vue-router'
import { follow } from '../../shared/events'
import { chapterProgress, labels } from './study'
import StudyReport from './StudyReport.vue'

const props = defineProps<{ base: string; detail: S['StudyDetail']; entry: S['StudyRunInfo'] }>()
const route = useRoute()
const emit = defineEmits<{ updated: [rows: S['StudyRunInfo'][]] }>()
const reader = ref<InstanceType<typeof StudyReport>>()
function allowLeave() {
  return reader.value?.allowLeave() ?? true
}
defineExpose({ allowLeave })
function reload() {
  if (allowLeave()) run(monitor)
}
const path = props.base + '/runs/' + props.entry.id
const state = shallowRef<S['StudyProgress']>(),
  report = shallowRef<S['StudyResults']>()
const { busy, error, run } = useAction()
const chapters = computed(() =>
  chapterProgress(state.value?.chapters ?? [], state.value?.items ?? []),
)
const names = computed(() => new Map(chapters.value.map((c) => [c.chapter_key, c.title])))
const parts = computed(() => state.value?.items.filter((i) => i.status === 'completed').length || 0)
const running = computed(() => ['running', 'queued'].includes(state.value?.status || ''))
const actions: Record<string, string> = {
  pause: '暂停任务',
  resume: '继续拆书',
  retry_node: '重试未完成片段',
  cancel: '取消任务',
}
let close: (() => void) | undefined,
  seq = 0
const sample = shallowRef<S['ReadingProgress']>(),
  offset = ref(0),
  reading = ref(false),
  sampleError = ref('')
const size = 4
let sampleSeq = 0
function clearSample() {
  sampleSeq++
  sample.value = undefined
  sampleError.value = ''
  reading.value = false
  offset.value = 0
}
async function readSample(cursor: number) {
  const id = ++sampleSeq
  reading.value = true
  sampleError.value = ''
  try {
    const result = await api<S['ReadingProgress']>(
      path + '/progress?limit=' + size + '&cursor=' + cursor,
    )
    if (id !== sampleSeq) return
    if (result.generation !== state.value?.generation) {
      clearSample()
      sampleError.value = '任务进度已更新，请刷新。'
      return
    }
    sample.value = result
    offset.value = cursor
  } catch (e) {
    if (id === sampleSeq) sampleError.value = message(e)
  } finally {
    if (id === sampleSeq) reading.value = false
  }
}
async function refresh(id: number) {
  try {
    const snapshot = await api<S['StudyProgress']>(path)
    if (seq !== id) return false
    if (
      snapshot.generation !== state.value?.generation ||
      !['running', 'queued'].includes(snapshot.status)
    )
      clearSample()
    if (
      snapshot.generation !== state.value?.generation ||
      ['running', 'queued'].includes(snapshot.status)
    )
      report.value = undefined
    state.value = snapshot
    error.value = ''
    if (running.value) return true
    const rows = await list<S['StudyRunInfo']>(props.base + '/runs')
    if (seq !== id) return false
    emit('updated', rows)
    const latest = rows.find((row) => row.id === props.entry.id)?.report_generation
    const requested = Number(route.query.generation || 0)
    const generation = requested > 0 ? requested : latest
    if (generation != null) {
      const result = await api<S['StudyResults']>(path + '/report?generation=' + generation)
      if (seq === id) report.value = result
    }
    return false
  } catch (e) {
    if (seq !== id) return false
    error.value = message(e)
    return e instanceof TypeError
  }
}
async function monitor() {
  close?.()
  const id = ++seq
  if ((await refresh(id)) && id === seq) close = follow(path, () => refresh(id))
}
function previous(g: number) {
  run(async () => {
    const id = seq
    const result = await api<S['StudyResults']>(path + '/report?generation=' + g)
    if (id === seq) report.value = result
  })
}
function act(action: string) {
  if (!allowLeave()) return
  if (action === 'cancel' && !confirm('停止本次拆书？已经发出的请求无法撤回，已完成的片段会保留。'))
    return
  run(async () => {
    const id = ++seq
    close?.()
    clearSample()
    try {
      await api(path + '/actions', 'POST', { action, expected_generation: state.value!.generation })
    } catch (e) {
      if (seq === id) await monitor()
      throw e
    }
    if (seq === id) {
      report.value = undefined
      await monitor()
    }
  })
}
onMounted(() => run(monitor))
onBeforeUnmount(() => {
  seq++
  close?.()
  clearSample()
})
</script>
<template>
  <p v-if="error" class="error" role="alert">
    {{ error }} <button :disabled="busy" @click="reload">重新读取</button>
  </p>
  <template v-if="state">
    <section v-if="state.status !== 'completed' || !report" class="grid two task">
      <div class="card stack">
        <header class="row between wrap">
          <h2>逐章分析</h2>
          <span class="badge">已完成 {{ parts }} / {{ state.items.length }} 个片段</span>
        </header>
        <progress aria-label="已完成片段" :value="parts" :max="state.items.length || 1" />
        <div class="scroll">
          <div class="row rule" v-for="ch in chapters" :key="ch.chapter_key">
            <small>{{ String(ch.ordinal).padStart(2, '0') }}</small><strong>{{ ch.title }}</strong
            ><span class="right">{{ ch.done }} / {{ ch.total }}</span
            ><small :class="{ error: ['failed', 'uncertain'].includes(ch.status) }">{{
              ch.status === 'running' && !running ? '已中断' : taskLabels[ch.status] || '待核实'
            }}</small>
          </div>
        </div>
        <div class="row wrap">
          <button
            v-for="action in state.allowed_actions.filter((a) => a in actions)"
            :key="action"
            class="outline"
            :disabled="busy"
            @click="act(action)"
          >
            {{ actions[action] }}</button><button :disabled="busy" @click="reload">
            <RefreshCw />刷新进度
          </button>
        </div>
      </div>
      <aside class="card stack">
        <header class="row between wrap">
          <h2>本次任务</h2>
          <span class="badge">{{ taskLabels[state.status] }}</span>
        </header>
        <div class="rule">
          原书第 {{ entry.source_version }} 版 · {{ entry.scope === 'all' ? '全书' : '手动选章' }}
          {{ entry.selected_count }} 章
        </div>
        <p>{{ Object.keys(entry.dimensions).join('、') }}</p>
        <p v-if="state.status === 'uncertain'">请先核对服务方的调用记录，系统不会自动重发。</p>
        <p v-else-if="running">可以离开页面，稍后从「历次报告」继续查看。已发出的请求无法撤回。</p>
        <p v-else-if="state.status === 'failed'">已完成的片段会保留，重试时只补未完成的部分。</p>
        <p v-else-if="state.status === 'paused'">
          暂停期间可以查看已完成的部分。已发出的请求可能仍在处理。
        </p>
        <button
          v-if="parts && running && entry.source_available"
          :disabled="reading"
          class="primary"
          @click="readSample(offset)"
        >
          <BookOpen />{{ sample ? '刷新已读片段' : '先读已完成片段' }}
        </button>
        <p v-if="sampleError" class="error" role="alert">{{ sampleError }}</p>
      </aside>
    </section>
    <section v-if="sample && running" class="card stack" aria-label="阶段结果">
      <header class="row between wrap">
        <h2>已完成片段</h2>
        <button @click="clearSample">收起</button>
      </header>
      <p>这里只展示已完成片段。报告生成后可以对读原文、保存笔记。</p>
      <div v-for="item in sample.items" :key="item.chapter_key + item.part_no" class="stack">
        <h3>{{ names.get(item.chapter_key) }} · 第 {{ item.part_no }} 片</h3>
        <div class="grid">
          <article class="panel" v-for="(f, i) in item.findings" :key="i">
            <strong>{{ f.dimension }} · {{ labels[f.kind] }}</strong>
            <p>{{ f.claim }}</p>
            <p v-if="f.quote" class="prose">{{ f.quote }}</p>
            <small v-if="f.exercise">练习　{{ f.exercise }}</small>
          </article>
        </div>
      </div>
      <div class="row wrap">
        <button :disabled="reading || !offset" @click="readSample(offset - size)">
          <ChevronLeft />上一页</button
        ><span>第 {{ offset / size + 1 }} 页</span
        ><button
          :disabled="reading || sample.next_cursor == null"
          @click="readSample(sample.next_cursor!)"
        >
          下一页<ChevronRight />
        </button>
      </div>
    </section>
    <StudyReport
      ref="reader"
      v-if="report"
      :key="report.id"
      :path="path"
      :detail="detail"
      :entry="entry"
      :chapters="state.chapters"
      :report="report"
      :busy="busy"
      @previous="previous"
    />
  </template>
  <p v-else-if="!error" role="status">正在读取分析记录…</p>
</template>
<style scoped>
progress {
  accent-color: var(--primary);
  width: 100%;
  height: 9px;
}
.task .rule strong {
  min-width: 0;
}
.rule .right,
.rule small {
  flex: none;
}
.rule small {
  max-width: 35%;
}
.task .rule {
  padding: 17px 0;
}
.task aside {
  align-self: start;
}
</style>
