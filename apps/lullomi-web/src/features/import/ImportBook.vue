<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { FileUp, FolderOpen, Scissors, Merge, ArrowRight, PenLine, ScanText } from '@lucide/vue'
import {
  api,
  Problem,
  branch,
  chapter,
  type Chapter,
  type Draft,
  upload,
  list,
  project,
  useAction,
  type Book,
  type S,
} from '../../shared/http'
import { splitAt, joinNext } from './boundaries'
const target = ref(String(useRoute().query.book || '')),
  books = ref<Book[]>([]),
  file = ref<File>(),
  title = ref(''),
  step = ref(0),
  input = ref<HTMLInputElement>(),
  job = ref<S['ImportPreview']>(),
  book = ref<Book>(),
  created = ref(false),
  lines = ref<string[]>([]),
  index = ref(0),
  line = ref(0),
  finals = ref(0),
  route = useRoute(),
  router = useRouter(),
  { busy, run, error } = useAction()
const pending = ref<{
  key: string
  body: { chapters: S['ImportBoundary'][]; finalized_count: number }
}>()
const creationKey = crypto.randomUUID()
let active = true
onBeforeUnmount(() => { active = false })
const rows = computed(() => job.value?.chapters || []),
  current = computed(() => rows.value[index.value])
onMounted(() =>
  run(async () => {
    books.value = await list('/projects')
  }),
)
function select(f?: File) {
  if (!f) return
  file.value = f
  title.value = f.name.replace(/\.(txt|markdown|md)$/i, '')
  error.value = ''
}
function preview() {
  run(async () => {
    const f = file.value!
    if (!/\.(txt|md|markdown)$/i.test(f.name)) throw Error('请选择 TXT 或 Markdown 文件')
    try {
      lines.value = new TextDecoder('utf-8', { fatal: true })
        .decode(await f.arrayBuffer())
        .replace(/\r\n?/g, '\n')
        .split('\n')
    } catch {
      throw Error('请先将原稿转为 UTF-8 编码')
    }
    if (!book.value) {
      book.value = books.value.find((b) => b.id === target.value)
      if (target.value && !book.value) throw Error('追加导入目标已失效，请返回书架重新选择作品。')
      if (!book.value) {
        book.value = await api<Book>('/projects', 'POST', { title: title.value }, undefined, creationKey)
        created.value = true
      }
    }
    await releasePreview(false)
    job.value = await upload(project(book.value) + '/imports/preview', f)
    step.value = 1
    index.value = 0
  })
}
async function releasePreview(discard: boolean) {
  if (!book.value) return
  if (!job.value) {
    if (discard && created.value) {
      await api(project(book.value) + '/imports/cancel-empty', 'DELETE', undefined, '"' + book.value.lock_version + '"')
      book.value = undefined
      created.value = false
    }
    return
  }
  const path = project(book.value) + '/imports/' + job.value.id
  const etag = discard ? '"' + book.value.lock_version + '"' : undefined
  await api(path + (discard ? '?discard_empty=true' : ''), 'DELETE', undefined, etag)
  job.value = undefined
}
function cancel() {
  run(async () => {
    if (pending.value) return
    const discard =
      created.value &&
      (!job.value || job.value.mode === 'new') &&
      confirm('同时将本次新建的空作品移入回收站？已有内容的作品会保留。')
    await releasePreview(discard)
    await router.push('/')
  })
}
function split() {
  run(async () => {
    splitAt(rows.value, index.value, line.value - 1)
    index.value++
  })
}
const existing = ref<Chapter[]>([])
const decisions = ref<{ action: string; chapterId: string; source?: Draft }[]>([])
const matches = (title: string) => existing.value.filter((c) => c.title === title)
const revised = computed(() => decisions.value.filter((d) => d.action === 'revision'))
const additions = computed(() => rows.value.filter((_, i) => decisions.value[i]?.action === 'new'))
const approved = computed(() => additions.value.slice(0, finals.value).map((row) => row.title))
const valid = computed(
  () =>
    decisions.value.some((d) => d.action !== 'skip') &&
    revised.value.every((d) => d.source?.chapter_id === d.chapterId) &&
    new Set(revised.value.map((d) => d.chapterId)).size === revised.value.length,
)
function review() {
  run(async () => {
    existing.value = job.value?.mode === 'append' ? await list(branch(book.value!) + '/chapters') : []
    decisions.value = rows.value.map((row) => ({
      action: matches(row.title).length ? 'skip' : 'new',
      chapterId: matches(row.title)[0]?.id || '',
    }))
    step.value = 2
    finals.value = 0
  })
}
function compare(i: number) {
  run(async () => {
    finals.value = 0
    const d = decisions.value[i]
    d.source = undefined
    if (d.action === 'revision') d.source = await api(chapter(book.value!, d.chapterId) + '/draft')
  })
}
function commit() {
  const submittedFrom = route.fullPath
  run(async () => {
    if (!pending.value) {
      const chapters = rows.value.map((row, i) => {
        const d = decisions.value[i]
        return {
          ...row,
          action: d.action,
          ...(d.action === 'revision' ? { chapter_id: d.chapterId, etag: d.source?.etag } : {}),
        }
      })
      pending.value = { key: crypto.randomUUID(), body: { chapters, finalized_count: finals.value } }
    }
    const { body, key } = pending.value
    let result: S['Imported']
    try {
      result = await api<S['Imported']>(
        project(book.value!) + '/imports/' + job.value!.id + '/commit',
        'POST',
        body,
        undefined,
        key,
      )
    } catch (e) {
      if (
        e instanceof Problem &&
        [409, 412, 422].includes(e.status) &&
        e.code !== 'idempotency_conflict'
      ) {
        pending.value = undefined
        throw e
      }
      throw Error('尚未收到导入回执。请核对导入结果，系统会沿用原请求，避免重复导入。')
    }
    created.value = false
    if (active && route.fullPath === submittedFrom && route.path === '/import')
      await router.replace('/book/' + book.value!.id + '/write/' + result.chapter_ids.at(-1))
  })
}
</script>
<template>
  <main class="page stack">
    <header class="row between">
      <h1>{{ ['导入旧稿', '核对分章', '确认导入'][step] }}</h1>
      <button class="outline" @click="cancel" :disabled="busy || !!pending">取消导入</button>
    </header>
    <div class="row steps">
      <span
        v-for="(s, i) in ['选择文件', '核对分章', '确认导入']"
        :key="s"
        class="row"
        :class="{ on: i <= step }"
        ><b class="spot">{{ i + 1 }}</b
        >{{ s }}</span
      >
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <template v-if="step === 0"
      ><section
        class="card drop stack"
        @dragover.prevent
        @drop.prevent="select($event.dataTransfer?.files[0])"
      >
        <span class="row"><FileUp />TXT / Markdown</span>
        <h2>{{ file?.name || '拖放旧稿文件到这里' }}</h2>
        <p>预览保留 24 小时，确认导入后保留 UTF-8 原件。</p>
        <input
          hidden
          type="file"
          accept=".txt,.markdown,.md"
          ref="input"
          @change="select(input?.files?.[0])"
        /><button class="primary" @click="input?.click()">
          <FolderOpen />{{ file ? '重新选择' : '选择文件' }}
        </button>
      </section>
      <div class="grid">
        <div class="card stack">
          <h2>导入到</h2>
          <label
            >目标作品<select v-model="target" :disabled="!!book">
              <option value="">创建新作品</option>
              <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
            </select></label
          ><label v-if="!target && file"
            >书名<input v-model.trim="title" :disabled="!!book" maxlength="200" /></label
          ><small>{{
            target
              ? '新章追加到目录末尾，同名章可先比较再决定。'
              : '预览时创建空作品，确认导入时才写入章节。'
          }}</small>
        </div>
        <div class="card stack">
          <h2>导入后可以做什么？</h2>
          <div class="row rule"><PenLine />继续编辑、检索和导出</div>
          <div class="row"><ScanText />按需选择章节或全书分析，导入不会自动调用模型</div>
        </div>
      </div>
      <button v-if="file" class="primary right" @click="preview" :disabled="busy || (!target && !title)">
        预览分章<ArrowRight /></button
    ></template>
    <template v-if="step === 1 && current"
      ><div class="grid side">
        <section class="card stack">
          <h3>{{ file?.name }} · {{ rows.length }} 章</h3>
          <div class="scroll">
            <button
              v-for="(r, i) in rows"
              :key="r.start"
              class="item"
              :class="{ chosen: index === i }"
              @click="index = i"
            >
              {{ i + 1 }}　{{ r.title }}
            </button>
          </div>
          <button @click="joinNext(rows, index)" :disabled="index === rows.length - 1">
            <Merge />合并下一章
          </button>
        </section>
        <section class="card stack">
          <div class="row wrap">
            <h2>原文预览</h2>
            <div class="row right">
              <input
                style="width: 110px"
                type="number"
                v-model.number="line"
                aria-label="在第几行前拆分"
              /><button class="outline tiny" @click="split"><Scissors />在此分章</button>
            </div>
          </div>
          <label>章节标题<input v-model.trim="current.title" maxlength="200" /></label>
          <div class="scroll prose" :key="current.start">
            <div
              v-for="(text, i) in lines.slice(current.start + Number(current.heading), current.end)"
              :key="i"
              @click="line = i + current.start + Number(current.heading) + 1"
            >
              <small>{{ i + current.start + Number(current.heading) + 1 }}</small
              >　{{ text }}
            </div>
          </div>
        </section>
      </div>
      <div class="row between">
        <button class="outline" @click="step = 0">上一步</button
        ><button class="primary" @click="review" :disabled="busy || rows.some((r) => !r.title)">
          确认章节边界
        </button>
      </div></template
    >
    <section class="card stack single" v-if="step === 2">
      <h2>《{{ book?.title }}》</h2>
      <p>
        新增 {{ decisions.filter((d) => d.action === 'new').length }} 章，修订
        {{ revised.length }} 章，跳过 {{ decisions.filter((d) => d.action === 'skip').length }} 章。
      </p>
      <fieldset :disabled="busy || !!pending" v-if="existing.length" class="append stack">
        <small
          >同名章节默认跳过。可对比两份稿件，保存修订只增加草稿版本。每个原章最多接收一次修订。</small
        >
        <section v-for="(d, i) in decisions" :key="i" class="rule stack">
          <label
            >{{ rows[i].title
            }}<select
              v-model="d.action"
              :aria-label="'第 ' + (i + 1) + ' 章处理方式'"
              @change="compare(i)"
            >
              <option value="new">新增独立章节</option>
              <option value="skip">跳过</option>
              <option v-if="matches(rows[i].title).length" value="revision">与原稿对比并保存修订</option>
            </select></label
          >
          <template v-if="d.action === 'revision'"
            ><label
              >原作品章节<select v-model="d.chapterId" @change="compare(i)">
                <option v-for="c in matches(rows[i].title)" :key="c.id" :value="c.id">
                  第 {{ existing.indexOf(c) + 1 }} 章 · {{ c.title }}
                </option>
              </select></label
            >
            <div class="grid" v-if="d.source">
              <div>
                <h3>当前草稿</h3>
                <p class="prose scroll">{{ d.source.plain_text }}</p>
              </div>
              <div>
                <h3>新导入稿</h3>
                <p class="prose scroll">
                  {{ lines.slice(rows[i].start + Number(rows[i].heading), rows[i].end).join('\n') }}
                </p>
              </div>
            </div></template
          >
        </section>
      </fieldset>
      <template v-if="additions.length">
        <label
          >{{ existing.length ? '从新增章节中定稿前几章？' : '从头开始已有几章定稿？'
          }}<input
            type="number"
            v-model.number="finals"
            min="0"
            :max="additions.length"
            :disabled="busy || !!pending"
        /></label>
        <p v-if="finals > 0 && finals <= additions.length" class="scroll">
          将定稿的新增章节为{{ approved.join('、') }}。
        </p>
        <p v-else>填 0 将新增章节保留为草稿。修订只保存草稿，原定稿不变。</p>
      </template>
      <div class="row between">
        <button class="outline" @click="step = 1" :disabled="busy || !!pending">上一步</button
        ><button
          class="primary"
          @click="commit"
          :disabled="
            busy || !valid || !Number.isInteger(finals) || finals < 0 || finals > additions.length
          "
        >
          {{ pending && !busy ? '核对导入结果' : '确认导入' }}
        </button>
      </div>
    </section>
  </main>
</template>
<style scoped>
.append {
  min-width: 0;
  border: none;
  margin: 0;
  padding: 0;
}
.append .scroll {
  max-height: 200px;
}
.steps {
  justify-content: space-between;
}
.steps span {
  white-space: nowrap;
  color: var(--muted);
}
.steps span:not(:last-child) {
  flex: 1;
}
.steps span:not(:last-child):after {
  content: '';
  height: 1px;
  background: var(--line);
  flex: 1;
}
.steps .on {
  color: var(--primary);
  font-weight: 600;
}
.spot {
  width: 26px;
  height: 26px;
}
.on b {
  background: var(--primary);
  color: white;
}
.drop {
  padding: clamp(30px, 5vw, 65px);
  min-height: 295px;
  align-items: flex-start;
  justify-content: center;
  background: #e5e9d899;
  border: 1px dashed #a7b598;
}
.prose div {
  cursor: pointer;
}
.prose div:hover {
  background: var(--soft);
}
@media (max-width: 600px) {
  .steps,
  .steps span {
    gap: 5px;
    font-size: 12px;
  }
}
</style>
