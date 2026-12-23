<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { Sparkles, Layers, BookOpen } from '@lucide/vue'
import {
  api,
  branch,
  profiles,
  useAction,
  taskLabels,
  type Book,
  type Chapter,
  type S,
} from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import { useTask } from './useTask'
type Item = S['PlanningInfo']
type Fragment = { item: Item; label: string; start: number; end: number; locked: boolean }
type Part = { label: string; body: string; locked: boolean }
const props = defineProps<{
  book: Book
  items: Item[]
  chapters: Chapter[]
  outlines: S['OutlineNodeInfo'][]
  loading: boolean
}>()
const emit = defineEmits<{ changed: [] }>()
const base = branch(props.book),
  url = base + '/outline-proposals',
  route = useRoute()
const { run, busy, error } = useAction(),
  dialog = ref(''),
  title = ref(''),
  instruction = ref(''),
  mode = ref('free'),
  models = ref<Awaited<ReturnType<typeof profiles>>>([]),
  model = ref('')
const selected = ref<string[]>([]),
  source = ref(''),
  redo = ref<Item>(),
  parts = ref<Fragment[]>([]),
  skipped = ref(false),
  hint = ref('')
const { task, monitor, reset, failure } = useTask(base, async (t) => () => {
  if (t.status === 'completed' && t.kind === 'planning') emit('changed')
})
const running = computed(() => ['queued', 'running'].includes(task.value?.status || ''))
const origins = computed(() =>
  props.items.filter(
    (a) =>
      ['free', 'wizard', 'dialogue'].includes(a.mode) &&
      ['pending', 'accepted'].includes(a.status) &&
      String(a.proposal.body || '').trim(),
  ),
)
const pending = computed(() =>
  props.items.filter((a) => a.status === (skipped.value ? 'skipped' : 'pending')),
)
const names: Record<string, string> = {
  free: '手写提案',
  wizard: '引导策划',
  dialogue: 'AI 策划',
  rolling: '滚动细纲',
  composition: '组合提案',
}
const outline = (id: string) => props.outlines.find((o) => o.kind === 'chapter' && o.chapter_id === id)
const blocks = (a: Item) => (a.proposal.parts ?? []) as Part[]
const external = computed(() => ['dialogue', 'rolling', 'redo'].includes(mode.value))
const extract = (f: Fragment) =>
  Array.from(String(f.item.proposal.body))
    .slice(f.start - 1, f.end)
    .join('')
const limit = (f: Fragment) => Array.from(String(f.item.proposal.body)).length
function add() {
  const item = origins.value.find((a) => a.id === source.value)
  if (!item) return
  parts.value.push({
    item,
    label: '片段' + (parts.value.length + 1),
    start: 1,
    end: Array.from(String(item.proposal.body)).length,
    locked: item.locked,
  })
}
function open(kind: string, a?: Item) {
  mode.value = kind
  title.value = instruction.value = error.value = hint.value = ''
  parts.value = []
  source.value = origins.value[0]?.id || ''
  selected.value = []
  model.value = ''
  redo.value = a
  dialog.value =
    kind === 'composition'
      ? '组合提案'
      : kind === 'redo'
        ? '局部重拟'
        : kind === 'rolling'
          ? '滚动细纲'
          : '新建提案'
}
function decide(a: Item, action: string) {
  run(async () => {
    await api(url + '/' + a.id + '/decisions', 'POST', { action })
    emit('changed')
  })
}
function submit() {
  run(async () => {
    let job = ''
    if (mode.value === 'composition') {
      const labels = new Set(parts.value.map((p) => p.label.trim()))
      if (
        labels.size !== parts.value.length ||
        labels.has('') ||
        parts.value.some((p) => !extract(p).trim())
      )
        throw Error('片段名称不能重复，请检查每段选取范围。')
      await api(url + '/compose', 'POST', {
        title: title.value,
        parts: parts.value.map((p) => ({
          item_id: p.item.id,
          lock_version: p.item.lock_version,
          label: p.label,
          start: p.start - 1,
          end: p.end,
          locked: p.locked,
        })),
      })
    } else if (mode.value === 'rolling') {
      const result = await api<S['OutlineBatch']>(base + '/outline-batches', 'POST', {
        chapter_ids: props.chapters.filter((c) => selected.value.includes(c.id)).map((c) => c.id),
        instruction: instruction.value,
        model_profile_id: model.value,
      })
      hint.value =
        '选中 ' + result.selected.length + ' 章 · 保留 ' + result.preserved.length + ' 章锁定细纲'
      job = result.task_id
    } else if (mode.value === 'redo' && redo.value) {
      job = (
        await api<S['RegenerationTask']>(url + '/' + redo.value.id + '/regenerate', 'POST', {
          instruction: instruction.value,
          labels: selected.value,
          lock_version: redo.value.lock_version,
          model_profile_id: model.value,
        })
      ).task_id
    } else {
      const row = await api<S['PlanningResult']>(url, 'POST', {
        mode: mode.value,
        title: title.value,
        body: instruction.value,
        model_profile_id: external.value ? model.value : undefined,
      })
      if ('task_id' in row) job = row.task_id
    }
    dialog.value = ''
    skipped.value = false
    if (job) await monitor(job)
    else emit('changed')
  })
}
onMounted(() =>
  run(async () => {
    models.value = await profiles()
    const id = String(route.query.task || '')
    if (id) await monitor(id)
  }),
)
</script>
<template>
  <div class="row wrap">
    <button class="outline" @click="open('free')" :disabled="busy"><BookOpen />新建提案</button>
    <button class="outline" @click="open('composition')" :disabled="busy || !origins.length">
      <Layers />组合提案
    </button>
    <button class="outline" @click="open('rolling')" :disabled="busy || !chapters.length || running">
      <Sparkles />滚动细纲
    </button>
    <button class="right" @click="skipped = !skipped">
      {{ skipped ? '返回待审' : '已跳过 · ' + items.filter((a) => a.status === 'skipped').length }}
    </button>
  </div>
  <p v-if="!dialog && (error || failure)" role="alert" class="error">{{ error || failure }}</p>
  <div class="row wrap panel" v-if="task && task.kind === 'planning'">
    <span role="status">策划任务 · {{ taskLabels[task.status] }}</span
    >{{ hint }}<button class="right" @click="monitor(task.id)">刷新任务</button
    ><button v-if="!running" @click="reset">收起</button>
  </div>
  <p v-if="skipped && !pending.length">暂无跳过的提案。</p>
  <article v-for="a in pending" :key="a.id" class="panel stack">
    <header class="row between wrap">
      <h3>{{ a.proposal.title }}</h3>
      <small>{{ names[a.mode] }} {{ a.locked ? '· 已锁定' : '' }}</small>
    </header>
    <p class="prose">{{ a.proposal.body }}</p>
    <details v-if="a.proposal.diff">
      <summary>查看细纲变化</summary>
      <pre>{{ a.proposal.diff }}</pre>
    </details>
    <div class="row wrap">
      <button @click="decide(a, a.locked ? 'unlock' : 'lock')" :disabled="busy || loading">
        {{ a.locked ? '解除提案锁定' : '锁定提案' }}
      </button>
      <template v-if="!a.locked"
        ><button v-if="skipped" :disabled="busy || loading" @click="decide(a, 'restore')">
          恢复提案</button
        ><template v-else>
          <button
            v-if="a.mode === 'composition' && blocks(a).some((p) => !p.locked)"
            @click="open('redo', a)"
            :disabled="busy || running"
          >
            局部重拟
          </button>
          <button :disabled="busy || loading" @click="decide(a, 'skip')">跳过</button
          ><button class="primary right" :disabled="busy || loading" @click="decide(a, 'accept')">
            采纳提案
          </button></template
        ></template
      >
    </div>
  </article>
  <Modal v-if="dialog" wide :title="dialog" @close="!busy && (dialog = '')"
    ><form class="stack" @submit.prevent="submit">
      <div v-if="dialog === '新建提案'" class="row wrap">
        <label class="row"><input type="radio" value="free" v-model="mode" />手写</label
        ><label class="row"
          ><input type="radio" value="dialogue" v-model="mode" :disabled="running" />AI 策划</label
        >
      </div>
      <label v-if="!['rolling', 'redo'].includes(mode)"
        >提案标题<input maxlength="300" v-model.trim="title" required
      /></label>
      <template v-if="mode === 'composition'"
        ><div class="row wrap">
          <label class="grow"
            >来源提案<select v-model="source">
              <option v-for="(a, i) in origins" :key="a.id" :value="a.id">
                {{ i + 1 }} · {{ a.proposal.title }}
              </option>
            </select></label
          ><button type="button" class="outline" @click="add" :disabled="parts.length >= 30">
            添加片段
          </button>
        </div>
        <div v-for="(p, i) in parts" :key="i" class="rule stack">
          <div class="grid">
            <label>片段名称<input v-model.trim="p.label" maxlength="80" required /></label>
            <div class="row">
              <label
                >起始字<input
                  type="number"
                  v-model.number="p.start"
                  :max="p.end"
                  min="1"
                  required /></label
              ><label
                >结束字<input
                  type="number"
                  v-model.number="p.end"
                  :min="p.start"
                  :max="limit(p)"
                  required
              /></label>
            </div>
          </div>
          <p class="prose">{{ extract(p) }}</p>
          <div class="row between">
            <label class="row"
              ><input type="checkbox" v-model="p.locked" :disabled="p.item.locked" />锁定片段</label
            ><button type="button" @click="parts.splice(i, 1)">移除片段</button>
          </div>
        </div></template
      >
      <template v-if="mode === 'rolling'"
        ><p>最多选择 30 章。发送所选章节的标题和现有细纲。锁定细纲只用于参考，生成后逐章审核。</p>
        <div class="scroll">
          <label v-for="c in chapters" :key="c.id" class="row rule"
            ><input
              v-model="selected"
              type="checkbox"
              :value="c.id"
              :disabled="selected.length >= 30 && !selected.includes(c.id)"
            />{{ c.title }} {{ outline(c.id)?.locked ? '· 已锁定' : ''
            }}<small class="prose">{{ outline(c.id)?.body }}</small></label
          >
        </div></template
      >
      <template v-if="mode === 'redo' && redo"
        ><p>仅发送勾选和锁定的片段。锁定片段保留原文，新结果另存为待审提案。</p>
        <label v-for="p in blocks(redo)" :key="p.label" class="row rule"
          ><input type="checkbox" v-model="selected" :value="p.label" :disabled="p.locked" />{{ p.label
          }}{{ p.locked ? ' · 锁定' : '' }}<small>{{ p.body }}</small></label
        ></template
      >
      <label v-if="mode !== 'composition'"
        >{{ external ? '策划要求' : '提案内容'
        }}<textarea v-model.trim="instruction" rows="5" required maxlength="5000" />
      </label>
      <template v-if="external"
        ><label
          >策划模型<select v-model="model" required>
            <option disabled value="">请选择已配置模型</option>
            <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
          </select></label
        >
        <p>本次只请求策划，不生成章节正文。请先在作品设置中允许外发。</p></template
      >
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button
        class="primary right"
        :disabled="
          busy ||
          (mode === 'composition' && !parts.length) ||
          (mode === 'redo' && !selected.length) ||
          (mode === 'rolling' && !selected.some((id) => !outline(id)?.locked))
        "
      >
        {{ external ? '确认发送策划要求' : '保存提案' }}
      </button>
    </form></Modal
  >
</template>
<style scoped>
.grow {
  flex: 1;
  min-width: 150px;
}
pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
