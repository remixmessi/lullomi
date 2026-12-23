<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { GitBranch, PenLine, Link2, Unlink, Plus, ArrowUpRight, Lock, Info } from '@lucide/vue'
import { api, list, useAction, type Chapter, type S } from '../../shared/http'
import { ordered } from './story'
import Modal from '../../shared/Modal.vue'

type Line = S['PlotlineInfo']
type Linked = S['LinkedOutline']
const props = defineProps<{
  url: string
  view: string
  outlines: S['OutlineNodeInfo'][]
  chapters: Chapter[]
  base: string
}>()
const emit = defineEmits<{ open: [id: string] }>()
const { busy, error, run } = useAction()
const lines = ref<Line[]>([]),
  links = ref<Linked[]>([]),
  selected = ref(''),
  filter = ref(''),
  target = ref('')
const editing = ref<Line>(),
  form = ref(false),
  title = ref(''),
  summary = ref('')
const current = computed(() => lines.value.find((l) => l.id === selected.value))
const tree = computed(() => ordered(props.outlines).map(({ node }) => node))
const linkMap = computed(() => new Map(links.value.map((item) => [item.id, item])))
const available = computed(() => tree.value.filter((n) => !linkMap.value.has(n.id)))
const connected = computed(() =>
  tree.value.flatMap((n) => {
    const item = linkMap.value.get(n.id)
    return item ? [item] : []
  }),
)
const cards = computed(() => (filter.value ? connected.value : tree.value))
const chapters = computed(() => new Map(props.chapters.map((ch) => [ch.id, ch])))
const path = (id: string) => props.url + '/' + id + '/outlines'
function select(id: string) {
  selected.value = id
  target.value = ''
  links.value = []
}
async function refresh() {
  const rows = await list<Line>(props.url)
  lines.value = rows
  if (!rows.some((l) => l.id === filter.value)) filter.value = ''
  const id =
    props.view === 'lines'
      ? filter.value || rows.find((l) => l.id === selected.value)?.id || rows[0]?.id || ''
      : filter.value
  select(id)
  if (id) links.value = await list<Linked>(path(id))
}
function change(id: string) {
  run(async () => {
    if (props.view === 'cards') filter.value = id
    select(id)
    if (id) links.value = await list<Linked>(path(id))
  })
}
// Keep one pending read while a write or another read is in flight.
let pending = false
function scheduleRefresh() {
  pending = busy.value
  if (!pending) void run(refresh)
}
onMounted(scheduleRefresh)
watch(() => [props.view, props.outlines], scheduleRefresh)
watch(busy, (active) => {
  if (!active && pending) scheduleRefresh()
})
function open(row?: Line) {
  editing.value = row
  title.value = row?.title || ''
  summary.value = row?.summary || ''
  error.value = ''
  form.value = true
}
function save() {
  run(async () => {
    const row = editing.value
    const result = await api<Line>(props.url + (row ? '/' + row.id : ''), row ? 'PATCH' : 'POST', {
      title: title.value,
      summary: summary.value,
      lock_version: row?.lock_version,
    })
    form.value = false
    filter.value = ''
    select(result.id)
    await refresh()
  })
}
function connect() {
  run(async () => {
    const url = path(selected.value)
    await api(url, 'POST', { outline_id: target.value })
    target.value = ''
    links.value = await list(url)
  })
}
function detach(row: Linked) {
  if (!confirm('从这条剧情线移除《' + row.title + '》？细纲和章节正文都会保留。')) return
  run(async () => {
    const url = path(selected.value)
    await api(url + '/' + row.link_id, 'DELETE')
    links.value = links.value.filter((item) => item.link_id !== row.link_id)
  })
}
</script>
<template>
  <div class="stack">
    <p role="alert" v-if="error && !form" class="error">
      {{ error }} <button @click="run(refresh)">重新读取</button>
    </p>
    <template v-if="view === 'cards'">
      <div class="row wrap between">
        <p>共 {{ cards.length }} 张剧情卡</p>
        <label class="row"
          ><GitBranch /><select
            :value="filter"
            aria-label="按剧情线筛选"
            :disabled="busy"
            @change="change(($event.target as HTMLSelectElement).value)"
          >
            <option value="">全部剧情线</option>
            <option v-for="l in lines" :value="l.id" :key="l.id">{{ l.title }}</option>
          </select></label
        >
      </div>
      <div class="cards">
        <article v-for="(n, index) in cards" :key="n.id" class="card stack">
          <header class="row between">
            <i>{{ String(index + 1).padStart(2, '0') }}</i
            ><small class="badge row"
              ><Lock v-if="n.locked" />{{
                n.locked ? '已锁定' : n.status === 'planned' ? '计划中' : '第 ' + n.revision_no + ' 版'
              }}</small
            >
          </header>
          <h2>{{ n.title }}</h2>
          <p class="prose">{{ n.body }}</p>
          <footer class="row between wrap">
            <RouterLink
              v-if="n.chapter_id && chapters.has(n.chapter_id)"
              class="cut"
              :to="base + n.chapter_id"
              ><ArrowUpRight />{{ chapters.get(n.chapter_id)?.title }}</RouterLink
            ><button @click="emit('open', n.id)">查看细纲</button>
          </footer>
        </article>
      </div>
      <p v-if="!busy && !cards.length">
        {{ filter ? '这条剧情线还没有关联细纲。' : '新增大纲后，可以在这里查看剧情卡片。' }}
      </p>
      <p class="panel row"><Info />计划中的剧情只用于策划，不计入已发生的事实。</p>
    </template>
    <div v-else class="grid side">
      <section class="card stack">
        <h3>剧情线</h3>
        <button
          v-for="l in lines"
          :key="l.id"
          :disabled="busy"
          class="item"
          :class="{ chosen: selected === l.id }"
          @click="change(l.id)"
        >
          <GitBranch />{{ l.title }}
        </button>
        <button class="outline" :disabled="busy" @click="open()"><Plus />新建剧情线</button>
      </section>
      <article v-if="current" class="card stack">
        <div class="landscape stack">
          <small>{{ connected.length }} 个细纲</small>
          <h2>{{ current.title }}</h2>
        </div>
        <div class="row wrap">
          <p class="prose">{{ current.summary }}</p>
          <button class="right" :disabled="busy" @click="open(current)"><PenLine />编辑剧情线</button>
        </div>
        <form v-if="available.length" class="row wrap panel" @submit.prevent="connect">
          <select v-model="target" required aria-label="选择细纲" :disabled="busy">
            <option value="">选择未关联的细纲</option>
            <option v-for="n in available" :key="n.id" :value="n.id">{{ n.title }}</option>
          </select>
          <button class="outline" :disabled="busy || !target"><Link2 />关联细纲</button>
        </form>
        <p v-if="!tree.length">先新增大纲，再将细纲关联到这条剧情线。</p>
        <ol>
          <li v-for="(n, i) in connected" :key="n.link_id" class="row">
            <i>{{ String(i + 1).padStart(2, '0') }}</i>
            <button class="entry" :aria-label="'查看细纲 ' + n.title" @click="emit('open', n.id)">
              <strong>{{ n.title }}</strong
              ><small>{{ n.body }}</small>
            </button>
            <button :aria-label="'解除关联 ' + n.title" title="解除关联" :disabled="busy" @click="detach(n)">
              <Unlink />
            </button>
          </li>
        </ol>
      </article>
      <p v-else-if="!busy" class="panel">新建一条剧情线，按大纲顺序串起分散在各章的线索。</p>
    </div>
    <Modal v-if="form" :title="editing ? '编辑剧情线' : '新建剧情线'" @close="!busy && (form = false)">
      <form class="stack" @submit.prevent="save">
        <label>剧情线名称<input v-model.trim="title" maxlength="200" required /></label
        ><label>梗概<textarea v-model="summary" rows="5" /></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="primary right" :disabled="busy || !title">保存剧情线</button>
      </form>
    </Modal>
  </div>
</template>
<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr));
  gap: 20px;
}
.cards article {
  min-width: 0;
  min-height: 295px;
}
.cards article:nth-child(3n + 2) {
  background: #e0e7d8;
}
.cards article:nth-child(3n) {
  background: #eee4d0;
}
.cards h2 {
  font-size: 30px;
  border-bottom: 1px solid #616d5621;
  padding-bottom: 20px;
}
.cards .prose,
.entry small {
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.cards footer {
  margin-top: auto;
  border-top: 1px solid #616d5621;
  padding-top: 16px;
}
.cards footer a {
  max-width: 60%;
  justify-content: flex-start;
}
.badge {
  gap: 5px;
}
.badge svg {
  width: 13px;
}
i {
  color: var(--ink);
  font: italic 38px var(--serif);
}
.item {
  overflow-wrap: anywhere;
}
.landscape {
  padding: 26px;
  min-height: 128px;
  gap: 9px;
}
.landscape > * {
  max-width: 60%;
  color: var(--ink);
}
.landscape h2 {
  font-size: 27px;
}
label.row {
  max-width: 100%;
}
select {
  max-width: 100%;
  flex: 1 1 150px;
}
ol {
  padding: 0;
  margin: 0;
}
li {
  padding: 14px 0;
  position: relative;
  isolation: isolate;
}
li:not(:last-child):before {
  content: '';
  position: absolute;
  border-left: 1px dashed #90a48b;
  top: 50%;
  height: 100%;
  left: 18px;
  z-index: -1;
}
li i {
  font-size: 18px;
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: var(--soft);
}
li:first-child i {
  background: var(--primary);
  color: var(--paper);
}
.entry {
  flex-direction: column;
  align-items: flex-start;
  flex: 1;
  min-width: 0;
  padding: 8px 12px;
  border-radius: 16px;
}
.entry:hover {
  background: var(--soft);
}
.entry strong {
  font: 700 17px var(--serif);
}
.entry small {
  -webkit-line-clamp: 2;
}
</style>
