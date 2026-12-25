<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { useRouter, useRoute, onBeforeRouteLeave } from 'vue-router'
import { ArrowRight, ArrowLeft, PenLine, Check, Lock, Unlock } from '@lucide/vue'
import { api, branch, list, useAction, type Book, type Chapter, type S } from '../../shared/http'
import CoverPicker from './CoverPicker.vue'
import Cover from '../../shared/Cover.vue'
import { languages, coverData } from './identity'
import Discussion from './Discussion.vue'
import NewDiscussion from './NewDiscussion.vue'
import { steps, checkpoint, restore, type Plan, type Guide } from './planning'
const router = useRouter(),
  route = useRoute(),
  existing = String(route.query.book || '')
const modes = { free: '自由创作', wizard: '引导策划', dialogue: 'AI 对话' }
const mode = ref<keyof typeof modes>(
  route.query.mode === 'dialogue'
    ? 'dialogue'
    : route.query.mode === 'wizard' || existing
      ? 'wizard'
      : 'free',
)
const book = ref<Book>(),
  allowed = ref(false),
  items = ref<Plan[]>([]),
  title = ref(''),
  genre = ref(''),
  synopsis = ref('')
const language = ref('zh-Hans'),
  cover = ref<string | null>(),
  readingCover = ref(false)
const guide = ref<Guide>(restore([])),
  saved = ref(''),
  ready = ref(!existing),
  working = ref(false),
  hasDiscussion = ref(mode.value === 'dialogue')
const discussion = ref<{ dirty: boolean }>()
const { error, busy, run } = useAction()
const disabled = computed(() => busy.value || working.value || readingCover.value || !ready.value)
const base = computed(() => (book.value ? '/book/' + book.value.id : ''))
const accepted = computed(() => items.value.filter((a) => a.status === 'accepted'))
const data = computed(() => checkpoint(guide.value))
const hasInput = computed(() => Object.keys(data.value.fields).length > 0)
const dirty = computed(() => JSON.stringify(data.value) !== saved.value)
saved.value = JSON.stringify(data.value)
const step = computed(() => steps[guide.value.step])
const metadata = computed(() => ({
  title: title.value.trim(),
  genre: genre.value.trim() || undefined,
  language: language.value,
  cover_base64: coverData(cover.value) || undefined,
  synopsis: synopsis.value.trim() || undefined,
}))
const valid = computed(() => !!metadata.value.title && !disabled.value)
let creationKey = crypto.randomUUID(),
  lastCreate = '',
  planKey = crypto.randomUUID(),
  lastPlan = '',
  departing = false
const firstChapter = crypto.randomUUID()
function switchMode(key: keyof typeof modes) {
  mode.value = key
  error.value = ''
  if (key === 'dialogue') hasDiscussion.value = true
  if (key === 'wizard') showTitle.value = !title.value.trim()
}
function toggle(label: string) {
  const a = guide.value.locked
  const pos = a.indexOf(label)
  if (pos < 0) a.push(label)
  else a.splice(pos, 1)
}
const showTitle = ref(false)
function changeStep(n: number) {
  showTitle.value = !title.value.trim()
  guide.value.step = n
  nextTick(() =>
    document
      .querySelector<HTMLElement>('.steps [aria-current="step"]')
      ?.scrollIntoView({ block: 'nearest', inline: 'center' }),
  )
  window.scrollTo(0, 0)
}
async function refresh() {
  const rows = await list<Plan>(branch(book.value!) + '/outline-proposals')
  items.value = rows
  return rows
}
function init() {
  run(async () => {
    const b = await api<S['BookSettings']>('/projects/' + existing)
    book.value = b
    allowed.value = b.external_allowed
    language.value = b.language
    title.value = b.title
    genre.value = b.genre || ''
    synopsis.value = b.synopsis || ''
    guide.value = restore(await refresh())
    saved.value = JSON.stringify(data.value)
    ready.value = true
  })
}
onMounted(() => {
  if (existing) init()
  window.addEventListener('beforeunload', unload)
})
onBeforeUnmount(() => window.removeEventListener('beforeunload', unload))
function unsaved() {
  return (
    dirty.value ||
    discussion.value?.dirty ||
    (!book.value &&
      !!(
        title.value ||
        genre.value ||
        synopsis.value ||
        cover.value ||
        language.value !== 'zh-Hans'
      ))
  )
}
function unload(e: BeforeUnloadEvent) {
  if (!departing && unsaved()) {
    e.preventDefault()
    e.returnValue = true
  }
}
onBeforeRouteLeave(() => departing || !unsaved() || confirm('尚有未保存的内容，确定离开吗？'))
async function prepare() {
  if (book.value) return book.value
  if (!metadata.value.title) throw Error('请先填写书名。')
  const signature = JSON.stringify(metadata.value)
  if (lastCreate !== signature) {
    creationKey = crypto.randomUUID()
    lastCreate = signature
  }
  const b = await api<Book>('/projects', 'POST', metadata.value, undefined, creationKey)
  book.value = b
  await router.replace({ path: '/new', query: { book: b.id, chapter: route.query.chapter } })
  return b
}
async function saveGuide(b: Book) {
  if (!hasInput.value || !dirty.value) return
  const signature = JSON.stringify(data.value)
  if (lastPlan !== signature) {
    planKey = crypto.randomUUID()
    lastPlan = signature
  }
  await api(
    branch(b) + '/outline-proposals',
    'POST',
    { mode: 'wizard', title: b.title + ' · 引导策划', guide: data.value },
    undefined,
    planKey,
  )
  saved.value = signature
  await refresh()
}
async function created(result: Book) {
  departing = true
  try {
    await router.replace('/book/' + result.id + '?tab=outlines')
  } finally {
    departing = false
  }
}
function finish(target: 'write' | 'exit' | 'outline') {
  if (discussion.value?.dirty && !confirm('对话里未发送的问题和本页修改不会保存，确定继续吗？'))
    return
  run(async () => {
    const b = await prepare()
    await saveGuide(b)
    let url = target === 'exit' ? '/' : base.value + '?tab=outlines'
    if (target === 'write') {
      const path = branch(b) + '/chapters'
      const requested = route.query.chapter
      if (requested !== undefined && (typeof requested !== 'string' || !requested))
        throw Error('返回章节定位无效，请从作品概览重新进入策划。')
      const rows = await list<Chapter>(path)
      const ch = requested
        ? rows.find((row) => row.id === requested)
        : rows[0] ||
          (await api<Chapter>(path, 'POST', {
            title: '未命名章节',
            client_chapter_id: firstChapter,
          }))
      if (!ch) throw Error('原章节已不在当前目录中，请从作品概览重新选择章节。')
      url = base.value + '/write/' + ch.id
    }
    departing = true
    try {
      await router.replace(url)
    } finally {
      departing = false
    }
  })
}
</script>
<template>
  <main class="page stack planning" :class="{ 'chat-page': ready && mode === 'dialogue' }">
    <header class="planning-header row between">
      <div class="row">
        <h1>{{ book ? '作品策划' : '新建作品' }}</h1>
        <RouterLink :to="base || '/'">{{ book ? '作品概览' : '返回书架' }}</RouterLink><button
          v-if="book || mode !== 'dialogue'"
          :disabled="!valid"
          @click="finish('exit')"
        >
          保存并退出
        </button>
      </div>
      <nav v-if="ready" class="tabs" aria-label="创作入口">
        <button
          v-for="(value, key) in modes"
          :key="key"
          :class="{ active: key === mode }"
          :aria-pressed="key === mode"
          :disabled="disabled"
          @click="switchMode(key)"
        >
          {{ value }}
        </button>
      </nav>
    </header>
    <p v-if="error" class="error" role="alert">
      {{ error }} <button v-if="!ready" @click="init">重新读取</button>
    </p>
    <template v-if="ready">
      <datalist id="genres">
        <option
          v-for="item in ['悬疑', '都市', '言情', '科幻', '奇幻', '历史', '仙侠', '现实']"
          :key="item"
        >
          {{ item }}
        </option>
      </datalist>
      <div class="grid two" v-if="mode === 'free'">
        <form class="card stack" @submit.prevent="finish('write')">
          <h2>基本信息</h2>
          <label
            >书名<input
              maxlength="200"
              v-model="title"
              required
              placeholder="作品名称"
              :disabled="!!book || disabled"
          /></label>
          <div class="grid">
            <label
              >题材<input
                list="genres"
                v-model="genre"
                placeholder="选择或输入题材"
                :disabled="!!book || disabled" /></label
            ><label
              >创作语言<select v-model="language" :disabled="!!book || disabled">
                <option v-for="(name, key) in languages" :value="key" :key="key">{{ name }}</option>
              </select></label
            >
          </div>
          <label
            >作品简介（选填）<textarea
              v-model="synopsis"
              rows="5"
              placeholder="写下故事的起点…"
              :disabled="!!book || disabled"
            />
          </label>
          <div class="row wrap">
            <button type="button" @click="switchMode('wizard')" :disabled="disabled">
              补充创作设定</button
            ><button class="primary right" :disabled="!valid">
              <ArrowRight />{{ book ? '直接进入写作台' : '创建并写第一章' }}
            </button>
          </div>
        </form>
        <aside class="stack">
          <div class="card stack">
            <h2>封面</h2>
            <CoverPicker
              v-if="!book"
              :title="title"
              :disabled="disabled"
              v-model="cover"
              @reading="readingCover = $event"
            />
            <div v-else class="row">
              <Cover style="width: 112px" :title="title" :cover-id="book.cover_id" />
              <RouterLink :to="base + '?tab=settings'">前往作品设置更换封面</RouterLink>
            </div>
          </div>
          <div class="panel row"><PenLine />未配置模型也可以建书、写作与导出。</div>
        </aside>
      </div>
      <template v-if="mode === 'wizard'">
        <nav class="steps" aria-label="策划步骤">
          <button
            v-for="(s, i) in steps"
            :key="s.name"
            :class="{ active: i <= guide.step }"
            :aria-current="i === guide.step ? 'step' : undefined"
            :disabled="disabled"
            @click="changeStep(i)"
          >
            <b
              ><Check v-if="i < guide.step && s.fields.some((f) => data.fields[f])" /><template
                v-else
                >{{ i + 1 }}</template
              ></b
            >{{ s.name }}
          </button>
        </nav>
        <div class="grid two">
          <section class="card stack">
            <header class="row between">
              <h2>{{ step.name }}</h2>
              <small v-if="hasInput" class="badge">{{ dirty ? '尚未保存' : '已保存' }}</small>
            </header>
            <label v-if="guide.step === 0 || (!book && showTitle)"
              >书名<input
                v-model="title"
                maxlength="200"
                :disabled="!!book || disabled"
                placeholder="为作品取一个名字"
            /></label>
            <label v-if="guide.step === 1"
              >题材<input
                v-model="genre"
                list="genres"
                :disabled="!!book || disabled"
                placeholder="选择或输入题材"
            /></label>
            <div v-for="field in step.fields" :key="field" class="fieldBlock stack">
              <div class="row between">
                <label :for="'draft-' + field">{{ field }}</label>
                <button
                  :aria-label="(guide.locked.includes(field) ? '解锁' : '锁定') + field"
                  :disabled="disabled || !data.fields[field]"
                  @click="toggle(field)"
                >
                  <Lock v-if="guide.locked.includes(field)" /><Unlock v-else />
                </button>
              </div>
              <textarea
                :id="'draft-' + field"
                v-model="guide.fields[field]"
                :disabled="disabled"
                :readonly="guide.locked.includes(field)"
                :rows="step.fields.length > 2 ? 2 : 4"
                maxlength="10000"
              />
            </div>
            <div class="row wrap">
              <button
                v-if="guide.step"
                class="outline"
                :disabled="disabled"
                @click="changeStep(guide.step - 1)"
              >
                <ArrowLeft />上一步</button
              ><template v-if="guide.step < steps.length - 1"
                ><button class="right" @click="changeStep(guide.step + 1)" :disabled="disabled">
                  跳过</button
                ><button class="primary" @click="changeStep(guide.step + 1)" :disabled="disabled">
                  下一步<ArrowRight /></button></template
              ><button v-else class="primary right" :disabled="!valid" @click="finish('outline')">
                进入故事大纲
              </button>
            </div>
          </section>
          <aside class="card stack summary">
            <h2>策划草案</h2>
            <strong v-if="title"
              >{{ title }}<small v-if="genre">　{{ genre }}</small></strong
            >
            <p v-if="!hasInput">每一步都可以跳过。填写的内容会在保存时另存为待审提案。</p>
            <article class="rule row" v-for="(v, k, i) in data.fields" :key="k">
              <i>{{ String(i + 1).padStart(2, '0') }}</i>
              <div>
                <strong>{{ k }}</strong>
                <p>{{ v }}</p>
              </div>
              <Lock class="right" v-if="guide.locked.includes(k)" />
            </article>
            <template v-if="accepted.length"
              ><h3>已采纳的策划</h3>
              <article v-for="a in accepted" :key="a.id">
                <strong>{{ a.proposal.title }}</strong>
                <p>{{ a.proposal.body }}</p>
              </article></template
            >
            <small>保存后可从作品概览继续策划。字段锁定可防止本页误改。</small
            ><button :disabled="!valid" @click="finish('write')"><PenLine />直接进入写作台</button>
          </aside>
        </div>
      </template>
      <template v-if="hasDiscussion">
        <div v-show="mode === 'dialogue'" class="stack discussion-host">
          <NewDiscussion
            v-if="!book"
            ref="discussion"
            :metadata="metadata"
            :guide="data"
            @working="working = $event"
            @created="created"
          />
          <Discussion
            v-else
            ref="discussion"
            :book="book"
            :items="items"
            v-model:allowed="allowed"
            :ready="!disabled"
            :refresh="refresh"
            @working="working = $event"
          >
            <section class="card stack summary">
              <h2>策划草案</h2>
              <strong>{{ title }}</strong>
              <p v-for="(value, key) in data.fields" :key="key">{{ key }}　{{ value }}</p>
              <article v-for="a in accepted" :key="a.id">
                <strong>{{ a.proposal.title }}</strong>
                <p>{{ a.proposal.body }}</p>
              </article>
              <p v-if="!hasInput && !accepted.length">采用方案后，可以回到引导策划继续补充。</p>
              <RouterLink v-if="book" :to="base + '?tab=outlines'"
                >组合与局部重拟<ArrowRight
              /></RouterLink>
              <button :disabled="!valid" @click="finish('write')"><PenLine />直接进入写作台</button>
            </section></Discussion
          >
        </div>
      </template>
    </template>
  </main>
</template>
<style scoped>
.planning .card {
  padding: clamp(20px, 3vw, 36px);
  gap: 24px;
}
.planning .grid {
  align-items: start;
}
.planning .fieldBlock {
  gap: 6px;
}
.fieldBlock textarea[readonly] {
  color: var(--ink);
  background: var(--soft);
}
.steps {
  display: flex;
  align-items: center;
  gap: 15px;
  overflow: auto;
}
.steps button {
  flex: auto;
  white-space: nowrap;
  font-weight: 500;
  color: var(--muted);
}
.steps button:not(:last-child):after {
  content: '';
  height: 1px;
  background: var(--line);
  flex: 1;
  min-width: 14px;
  margin-left: 8px;
}
.steps button.active {
  color: var(--primary);
}
.steps b {
  display: grid;
  place-items: center;
  width: 27px;
  height: 27px;
  border-radius: 50%;
  border: 1px solid var(--line);
}
.steps .active b {
  background: var(--primary);
  color: var(--paper);
}
.steps button[aria-current='step'] {
  font-weight: 700;
}
.summary .row {
  align-items: start;
}
.summary .row div {
  min-width: 0;
}
.summary i {
  font: 26px/1.2 var(--serif);
  color: var(--primary);
}
.summary p {
  white-space: pre-wrap;
  max-height: 140px;
  overflow: auto;
}
.summary button {
  align-self: start;
}
.summary .rule {
  padding-top: 0;
}
.steps button:last-child {
  flex: none;
}
@media (max-width: 600px) {
  .planning .card {
    gap: 16px;
  }
  .steps {
    gap: 9px;
  }
  .steps button:not(:last-child):after {
    display: none;
  }
  .steps b {
    width: 23px;
    height: 23px;
  }
  .steps button {
    font-size: 13px;
  }
  .planning .outline,
  .planning .primary {
    padding-inline: 13px;
  }
}
/* 三个入口共用同一页头、左栏和内容起点。只有对话需要限制整页高度。 */
:global(.app-body:has(main.planning)) {
  --rail-width: clamp(152px, 12vw, 180px);
}
main.planning {
  padding: 0 clamp(14px, 1.6vw, 24px) 16px;
  gap: 12px;
}
.planning-header {
  flex: none;
  white-space: nowrap;
}
.planning-header > div {
  gap: 16px;
}
.planning-header h1 {
  font-size: 23px;
}
.planning-header .tabs {
  border: 0;
}
.planning-header .tabs button {
  min-width: 4em;
  padding: 6px 0 9px;
}
:global(#app:has(.chat-page)) {
  height: 100dvh;
}
:global(.app-body:has(.chat-page)) {
  flex: 1 1 0;
  min-height: 0;
}
:global(.view:has(.chat-page)) {
  min-height: 0;
}
main.chat-page {
  flex: 1 1 0;
  min-height: 0;
}
.chat-page .discussion-host {
  flex: 1;
  min-height: 0;
}
@media (max-width: 820px) {
  :global(#app:has(main.planning) > .top) {
    min-height: 56px;
    padding-block: 8px;
  }
  :global(.app-body:has(main.planning) .rail nav[aria-label='书架栏目']) {
    display: none;
  }
  :global(.app-body:has(main.planning) .rail) {
    padding-bottom: 0;
  }
  main.planning {
    gap: 6px;
    padding: 0 8px 8px;
  }
  .planning-header {
    flex-direction: column;
    gap: 0;
    padding: 0 8px;
  }
  .planning-header > div {
    align-self: stretch;
    gap: 12px;
  }
  .planning-header h1 {
    font-size: 18px;
  }
  .planning-header > div > button {
    margin-left: auto;
  }
  .planning-header .tabs button {
    padding: 2px 0 7px;
  }
}
</style>
