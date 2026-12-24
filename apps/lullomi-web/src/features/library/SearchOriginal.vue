<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft,
  ArrowUpRight,
  AtSign,
  BookOpen,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FileText,
  FolderOpen,
  Flag,
  Globe,
  History,
  LayoutDashboard,
  Library,
  ListTree,
  MessagesSquare,
  PenLine,
  Replace,
  SearchX,
  SlidersHorizontal,
  Users,
} from '@lucide/vue'
import {
  api,
  branch,
  chapter,
  list,
  message,
  useAction,
  type Book,
  type Chapter,
  type Draft,
  type S,
} from '../../shared/http'
import { reading, session } from '../../shared/session'
import { passSearch, pendingQuery } from '../writing/search'
import Cover from '../../shared/Cover.vue'
import Modal from '../../shared/Modal.vue'
import SearchBox from './SearchBox.vue'
import { searchBooks, type SearchPage, type Hit } from './searchBooks'

type Category = S['SearchRequest']['category']
const labels = { text: '正文', entity: '人物', world: '设定', asset: '素材' } as const
const icons = { text: FileText, entity: Users, world: Globe, asset: FolderOpen }
const hints = {
  text: '搜索当前作品的正文',
  entity: '搜索姓名、别名或人物资料',
  world: '搜索设定名称、描述或规则',
  asset: '搜索本书已授权的素材正文',
}
const sections = [
  ['outlines', '故事大纲', ListTree],
  ['entities', '人物档案', Users],
  ['worlds', '世界观', Globe],
  ['foreshadows', '伏笔管理', Flag],
  ['facts', '记忆与来源', History],
] as const
const { busy: loading, error, run } = useAction(),
  route = useRoute(),
  router = useRouter(),
  user = session()
const active = shallowRef<AbortController>()
let disposed = false
const busy = computed(() => loading.value || !!active.value)
const origin = { book: route.query.book, from: route.query.from }
const books = ref<Book[]>([]),
  bookId = ref(typeof origin.book === 'string' ? origin.book : ''),
  book = computed(() => books.value.find((x) => x.id === bookId.value))
const chapters = ref<Chapter[]>([]),
  volumes = ref<S['VolumeInfo'][]>([]),
  volume = ref(''),
  section = ref('')
const listed = computed(() =>
  chapters.value.filter((ch) => !volume.value || ch.volume_id === volume.value),
)
const base = computed(() => '/book/' + bookId.value)
const target = computed(() => {
  if (!book.value || !user.me) return
  const id = origin.book === bookId.value && origin.from ? origin.from : reading()[bookId.value]
  return chapters.value.find((c) => c.id === id)
})
const desk = computed(() => base.value + '/write' + (target.value ? '/' + target.value.id : ''))
const q = ref(''),
  category = ref<Category>('text'),
  drafts = ref(true),
  exact = ref(false),
  result = shallowRef<SearchPage>(),
  offset = ref(0),
  limit = 10
const placeholder = computed(() => {
  if (!book.value && category.value === 'text') return '搜索全部作品的正文'
  if (!book.value && category.value === 'asset') return '搜索各作品已授权的素材正文'
  return hints[category.value]
})
const comparison = ref<{ hit: Hit; before: string; after: string }>()
const chapterNumbers = computed(() => new Map(chapters.value.map((row, i) => [row.id, i])))
const index = (id: string) => chapterNumbers.value.get(id) ?? -1
const canCite = (hit: Hit) =>
  book.value?.id === hit.source.id &&
  category.value === 'text' &&
  hit.is_final &&
  target.value &&
  index(hit.id) >= 0 &&
  index(hit.id) < index(target.value.id)
const box = ref<InstanceType<typeof SearchBox>>()
const ready = ref(false)
const resultsTop = ref<HTMLElement>()
const filtersOpen = ref(false)
const filtered = computed(
  () =>
    exact.value ||
    (category.value === 'text' && (!!volume.value || !!section.value || !drafts.value)),
)
const filterSummary = computed(() => {
  if (filtered.value) return '已筛选'
  if (category.value !== 'text') return labels[category.value]
  return book.value ? '全部章节，含草稿' : '全部作品，含草稿'
})
function clear() {
  active.value?.abort()
  active.value = undefined
  result.value = undefined
  offset.value = 0
  error.value = ''
}
async function directory() {
  ready.value = false
  clear()
  volume.value = section.value = ''
  chapters.value = []
  volumes.value = []
  if (!book.value) {
    ready.value = !!books.value.length
    return
  }
  const b = branch(book.value)
  const [rows, parts] = await Promise.all([
    list<Chapter>(b + '/chapters'),
    list<S['VolumeInfo']>(b + '/volumes'),
  ])
  chapters.value = rows
  volumes.value = parts
  ready.value = true
}
function load() {
  run(async () => {
    books.value = await list('/projects')
    if (!book.value) bookId.value = ''
    await directory()
  })
}
onMounted(load)
// 等范围就绪后消费一次顶栏提交。新的关键词可中止仍在进行的跨书查询。
watch([pendingQuery, ready, loading], ([request, loaded, working]) => {
  if (!request || working) return
  if (!loaded) {
    if (!books.value.length && !error.value) pendingQuery.value = undefined
    return
  }
  pendingQuery.value = undefined
  if (request.owner !== user.me?.id) return
  q.value = request.keyword
  search('text')
  window.scrollTo(0, 0)
})
onBeforeUnmount(() => {
  disposed = true
  active.value?.abort()
  pendingQuery.value = undefined
})
async function changeBook(id = bookId.value) {
  const repeat = !!result.value || !!active.value || !!error.value
  bookId.value = id
  const from = id === origin.book ? origin.from : undefined
  void router.replace({ query: id ? { book: id, from } : {} })
  await run(directory)
  if (repeat && ready.value && !pendingQuery.value && !active.value) search()
}
function resetFilters() {
  volume.value = section.value = ''
  drafts.value = true
  exact.value = false
  search()
}
function runQuery(keyword: string) {
  q.value = keyword
  search()
}
async function search(next: Category = category.value, pageOffset?: number) {
  if (disposed || loading.value || !ready.value) return
  // 只有翻页按钮显式传入偏移，改词、换分类或重置筛选时都重新统计各作品。
  const cursor = pageOffset ?? 0
  const previous = pageOffset === undefined ? undefined : result.value
  clear()
  category.value = next
  if (!q.value.trim()) return
  const sources = book.value ? [book.value] : books.value
  const query: S['SearchRequest'] = {
    q: q.value.trim(),
    category: next,
    include_drafts: drafts.value,
    exact: exact.value,
    volume_id: volume.value || null,
    chapter_id: section.value || null,
    cursor,
    limit,
  }
  const controller = new AbortController()
  active.value = controller
  try {
    const page = await searchBooks(sources, query, controller.signal, previous)
    if (controller.signal.aborted) return
    result.value = page
    offset.value = cursor
    if (previous) {
      await nextTick()
      resultsTop.value?.scrollIntoView({ block: 'start' })
    }
  } catch (err) {
    if (!controller.signal.aborted) error.value = message(err)
  } finally {
    if (active.value === controller) active.value = undefined
  }
}
function filterVolume() {
  section.value = ''
  search()
}
function go(hit: Hit, action: 'locate' | 'cite' = 'locate') {
  const path = '/book/' + hit.source.id
  if (category.value !== 'text') {
    const url =
      category.value === 'asset'
        ? '/library?asset=' + hit.id + '&book=' + hit.source.id
        : path +
          '?tab=' +
          (category.value === 'entity' ? 'entities' : 'worlds') +
          '&entry=' +
          hit.id
    return router.push(url)
  }
  if (!hit.revision_id || !hit.paragraph_id) return
  if (action === 'locate' && !hit.is_draft) return showFinal(hit)
  if (action === 'cite' && !canCite(hit)) return
  const id = action === 'cite' ? target.value!.id : hit.id
  const jump = passSearch({ owner: user.me!.id, book: hit.source.id, chapter: id }, action, {
    chapter_id: hit.id,
    revision_id: hit.revision_id,
    paragraph_id: hit.paragraph_id,
    start: hit.start,
    end: hit.end,
  })
  return router.push({ path: path + '/write/' + id, query: { jump } })
}
function showFinal(hit: Hit) {
  run(async () => {
    const url = chapter(hit.source, hit.id)
    const draft = await api<Draft>(url + '/draft')
    if (!draft.final_id || draft.final_id !== hit.revision_id)
      throw Error('定稿已变化，请重新搜索。')
    const revision = await api<S['RevisionDetail']>(url + '/revisions/' + draft.final_id)
    const chars = Array.from(
      revision.content_json.find((p) => p.id === hit.paragraph_id)?.text || '',
    )
    if (chars.slice(hit.start, hit.end).join('') !== hit.match)
      throw Error('原文已变化，请重新搜索。')
    comparison.value = {
      hit,
      before: chars.slice(0, hit.start).join(''),
      after: chars.slice(hit.end).join(''),
    }
  })
}
function context(row: Hit) {
  if (category.value === 'text') {
    const current = chapters.value[index(row.id)]
    const vol = volumes.value.find((v) => v.id === current?.volume_id)
    return [vol?.title, '第 ' + row.paragraph + ' 段'].filter(Boolean).join(' · ')
  }
  return category.value === 'asset'
    ? '第 ' + row.page + ' 页 · 第 ' + row.paragraph + ' 段 · 本书已授权'
    : labels[category.value]
}
</script>
<template>
  <main v-if="books.length" class="page search-page">
    <header class="search-heading row between wrap">
      <h1>{{ book ? '全书搜索' : '作品搜索' }}</h1>
      <nav v-if="book" class="row shortcuts" aria-label="作品操作">
        <RouterLink :to="base + '?tab=directory&operation=replace'"><Replace />跨章替换</RouterLink>
        <RouterLink :to="base + '?tab=questions'"><MessagesSquare />问这本书</RouterLink>
        <RouterLink class="outline" :to="desk"><PenLine />返回写作台</RouterLink>
      </nav>
      <RouterLink v-else to="/"><ArrowLeft />返回书架</RouterLink>
    </header>
    <div class="layout">
      <label class="scope">
        <Cover v-if="book" :title="book.title" :cover-id="book.cover_id" />
        <Library v-else class="shelf-icon" />
        <span>
          <small>{{ book ? '当前作品' : '搜索范围 · ' + books.length + ' 部' }}</small>
          <strong class="cut" :title="book?.title">{{ book?.title ?? '全部作品' }}</strong>
        </span>
        <ChevronDown />
        <select aria-label="选择作品" v-model="bookId" @change="changeBook()" :disabled="loading">
          <option value="">全部作品</option>
          <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
        </select>
      </label>
      <SearchBox
        ref="box"
        class="query"
        v-model="q"
        :placeholder="placeholder"
        :disabled="loading || !ready"
        @update:model-value="clear"
        @search="runQuery"
      />
      <aside class="tools">
        <div class="filters" :class="{ expanded: filtersOpen }">
          <button
            type="button"
            class="filter-toggle"
            aria-label="查找范围"
            :aria-expanded="filtersOpen"
            @click="filtersOpen = !filtersOpen"
          >
            <SlidersHorizontal />查找范围
            <small class="cut">{{ filterSummary }}</small>
            <ChevronDown />
          </button>
          <header class="row between">
            <h2 class="row"><SlidersHorizontal />查找范围</h2>
            <button v-if="filtered" :disabled="busy || !ready" @click="resetFilters">
              重置筛选
            </button>
          </header>
          <template v-if="book && category === 'text'">
            <label
              >分卷<select
                aria-label="选择分卷"
                v-model="volume"
                @change="filterVolume"
                :disabled="busy || !ready"
              >
                <option value="">全部分卷</option>
                <option v-for="v in volumes" :key="v.id" :value="v.id">{{ v.title }}</option>
              </select></label
            >
            <label
              >章节<select
                aria-label="章节范围"
                v-model="section"
                @change="search()"
                :disabled="busy || !ready"
              >
                <option value="">全部章节</option>
                <option v-for="c in listed" :key="c.id" :value="c.id">
                  {{ index(c.id) + 1 }} · {{ c.title }}
                </option>
              </select></label
            >
          </template>
          <label v-if="category === 'text'" class="row between"
            >包含草稿<input
              type="checkbox"
              v-model="drafts"
              @change="search()"
              :disabled="busy || !ready"
          /></label>
          <label class="row between" title="区分英文字母大小写"
            >精确匹配<input
              type="checkbox"
              v-model="exact"
              @change="search()"
              :disabled="busy || !ready"
          /></label>
          <small v-if="exact">精确匹配会区分英文字母大小写。</small>
          <small v-if="category === 'asset'">{{ placeholder }}。</small>
          <small v-if="category === 'text' && target && result?.items.some(canCite)"
            >引用的定稿段落将加入《{{ target.title }}》的本章资料。</small
          >
        </div>
        <nav v-if="book" class="links" aria-label="作品导航">
          <RouterLink class="item" :to="base"><LayoutDashboard />作品概览</RouterLink>
          <RouterLink
            class="item"
            v-for="[key, name, icon] in sections"
            :key="key"
            :to="base + '?tab=' + key"
            ><component :is="icon" />{{ name }}</RouterLink
          >
          <RouterLink class="item" to="/"><ArrowLeft />返回书架</RouterLink>
        </nav>
      </aside>
      <section class="matches" ref="resultsTop" :aria-busy="busy">
        <nav class="categories" aria-label="搜索结果分类">
          <button
            v-for="(name, key) in labels"
            :key="key"
            :aria-pressed="category === key"
            :disabled="busy || !ready"
            @click="search(key)"
          >
            <component :is="icons[key]" />{{ name
            }}<span v-if="result"> {{ result.counts[key] }}</span>
          </button>
        </nav>
        <div aria-live="polite">
          <div v-if="error" class="row wrap issue" role="alert">
            <p class="error">{{ error }}</p>
            <button @click="ready ? search() : changeBook()" :disabled="busy">重试</button>
          </div>
          <p v-if="busy && !result" class="state" role="status">
            {{ ready ? '正在查找…' : '正在读取目录…' }}
          </p>
          <template v-else-if="result">
            <div v-if="result.failed" class="row wrap issue" role="alert">
              <p class="error">有 {{ result.failed }} 部作品检索失败，目前只显示其余作品的结果。</p>
              <button :disabled="busy" @click="search()">重试</button>
            </div>
            <div v-if="!result.items.length" class="state">
              <SearchX />
              <h2>{{ result.failed ? '其余作品中' : '' }}未找到匹配的{{ labels[category] }}</h2>
              <p>换个关键词，或试试其他分类。</p>
              <button v-if="filtered" class="outline" @click="resetFilters">
                清除筛选并重新搜索
              </button>
              <button v-else class="outline" @click="box?.focus()">修改关键词</button>
            </div>
            <article v-for="(hit, i) in result.items" :key="i">
              <span
                class="ordinal"
                v-if="category === 'text'"
                :aria-label="'第 ' + (offset + i + 1) + ' 条结果'"
                >{{ String(offset + i + 1).padStart(2, '0') }}</span
              >
              <component v-else class="kind" :is="icons[category]" />
              <div class="excerpt">
                <header class="row wrap">
                  <button
                    v-if="!book"
                    class="source"
                    :disabled="busy"
                    :title="'只搜索《' + hit.source.title + '》'"
                    @click="changeBook(hit.source.id)"
                  >
                    《{{ hit.source.title }}》
                  </button>
                  <h3>{{ hit.title }}</h3>
                  <span
                    v-if="category === 'text'"
                    class="version"
                    :class="{ final: hit.is_final }"
                    >{{ hit.is_final ? '定稿' : '草稿' }}</span
                  >
                </header>
                <button class="snippet prose" :disabled="busy" @click="go(hit)">
                  <span
                    >{{ hit.before }}<mark>{{ hit.match }}</mark
                    >{{ hit.after }}</span
                  >
                </button>
                <footer class="row wrap">
                  <small>{{ context(hit) }}</small>
                  <button :disabled="busy" v-if="canCite(hit)" @click="go(hit, 'cite')">
                    <AtSign />引用到本章
                  </button>
                </footer>
              </div>
              <button class="locate" :disabled="busy" @click="go(hit)">
                {{ category === 'text' && !hit.is_draft ? '查看定稿' : '定位' }}<ArrowUpRight />
              </button>
            </article>
            <nav
              class="row between pagination"
              aria-label="结果翻页"
              v-if="result.next_cursor != null || offset"
            >
              <button
                :disabled="!offset || busy"
                @click="search(category, Math.max(0, offset - limit))"
              >
                <ChevronLeft />上一页
              </button>
              第 {{ 1 + Math.floor(offset / limit) }} 页
              <button
                :disabled="busy || result.next_cursor === null"
                @click="search(category, result.next_cursor ?? 0)"
              >
                下一页<ChevronRight />
              </button>
            </nav>
          </template>
          <div v-else-if="!error" class="state start">
            <BookOpen />
            <h2>{{ q.trim() ? '按回车开始搜索' : '输入关键词，查找' + labels[category] }}</h2>
            <p>
              {{ category === 'text' ? '按段显示匹配的原文，点击摘录可查看上下文。' : placeholder }}
            </p>
          </div>
        </div>
      </section>
    </div>
  </main>
  <main v-else class="page search-page">
    <h1>作品搜索</h1>
    <section class="state start">
      <template v-if="error"
        ><p role="alert" class="error">{{ error }}</p>
        <button class="outline" @click="load">重试</button></template
      >
      <p v-else-if="busy" role="status">正在读取作品…</p>
      <template v-else>
        <BookOpen />
        <h2>还没有作品</h2>
        <p>新建作品或导入旧稿后，就能查找书中的内容。</p>
        <div class="row">
          <RouterLink class="outline" to="/import">导入旧稿</RouterLink
          ><RouterLink class="primary" to="/new">新建作品</RouterLink>
        </div>
      </template>
    </section>
  </main>
  <Modal v-if="comparison" title="查看定稿" @close="comparison = undefined"
    ><div class="stack">
      <h3>
        《{{ comparison.hit.source.title }}》{{ comparison.hit.title }} · 第
        {{ comparison.hit.paragraph }} 段
      </h3>
      <p>本段来自定稿，当前草稿另有修改。</p>
      <p class="prose scroll">
        {{ comparison.before }}<mark>{{ comparison.hit.match }}</mark
        >{{ comparison.after }}
      </p>
      <RouterLink
        class="outline"
        :to="'/book/' + comparison.hit.source.id + '/write/' + comparison.hit.id"
        >打开当前草稿</RouterLink
      >
    </div></Modal
  >
</template>
<style scoped>
.filter-toggle {
  display: none;
}
.search-page {
  max-width: 1296px;
  margin-inline: auto;
}
.search-heading {
  margin-bottom: 24px;
}
.shortcuts {
  gap: 24px;
}
.layout {
  display: grid;
  grid-template-columns: clamp(246px, 22vw, 282px) minmax(0, 1fr);
  grid-template-areas: 'scope query' 'tools results';
  align-items: start;
  gap: 18px clamp(24px, 3.2vw, 48px);
}
.layout > * {
  min-width: 0;
}
.scope {
  grid-area: scope;
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr) auto;
  align-items: center;
  position: relative;
  gap: 14px;
  padding: 0 16px;
  color: var(--ink);
}
.scope > span {
  display: grid;
  min-width: 0;
}
.shelf-icon {
  width: 100%;
  height: 36px;
  stroke-width: 1.5;
}
.source {
  font-weight: 500;
  color: #48644d;
  overflow-wrap: anywhere;
  padding: 0;
  margin-left: -0.45em;
}
.source:hover {
  text-decoration: underline;
  text-underline-offset: 4px;
}
.scope strong {
  font: 700 20px/1.5 var(--serif);
}
.scope select {
  position: absolute;
  inset: 0;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
.scope:focus-within {
  outline: 2px solid var(--primary);
  border-radius: 16px;
}
.query {
  grid-area: query;
  align-self: center;
}
.tools {
  grid-area: tools;
}
.filters {
  background: #dfe6d8
    url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='144' height='144'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.75' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Cpath fill='%238B9D83' filter='url(%23n)' opacity='.025' d='M0 0h144v144H0z'/%3E%3C/svg%3E");
  border-radius: 24px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  padding: 22px;
  gap: 18px;
  color: var(--ink);
}
.filters header {
  min-height: 30px;
}
.filters h2 {
  font-size: 19px;
  gap: 9px;
}
.filters label {
  min-width: 0;
  gap: 6px;
}
.filters select {
  border-color: #c5d0c0;
  border-radius: 16px;
  text-overflow: ellipsis;
}
.filters small {
  color: #4f604f;
  line-height: 1.7;
}
.filters input {
  appearance: none;
  position: relative;
  width: 38px;
  height: 22px;
  border-radius: 16px;
  border: 1px solid #7d9079;
  background: #abc0a6;
  padding: 0;
  cursor: pointer;
  transition: background 300ms;
}
.filters input:checked {
  background: var(--primary);
  border-color: var(--primary);
}
.filters input::after {
  content: '';
  position: absolute;
  inset: 2px auto auto 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: var(--paper);
  transition: transform 300ms;
}
.filters input:checked::after {
  transform: translateX(16px);
}
.filters input:focus-visible {
  outline-color: #b65935;
  outline-offset: 2px;
}
.links {
  display: grid;
  gap: 2px;
  margin-top: 18px;
  color: #445848;
}
.links .item {
  padding-inline: 22px;
}
.links a:last-child {
  margin-top: 8px;
}
.matches {
  grid-area: results;
  scroll-margin-top: 14px;
  border-radius: 24px;
  background: var(--paper);
}
.categories,
article,
.pagination,
.issue {
  margin-inline: clamp(20px, 2.4vw, 34px);
}
.categories {
  display: flex;
  gap: clamp(20px, 3.4vw, 52px);
  border-bottom: 1px solid var(--line);
}
.categories button {
  position: relative;
  padding-block: 19px;
  font-size: 15px;
  color: #586653;
}
.categories button[aria-pressed='true'] {
  font-weight: 600;
  color: var(--ink);
}
.categories button[aria-pressed='true']::after {
  content: '';
  position: absolute;
  bottom: -1px;
  height: 3px;
  border-radius: 4px;
  background: var(--primary);
  width: 100%;
}
.categories span,
.version {
  border-radius: 16px;
  background: #e9eadd;
  padding: 1px 8px;
  font-size: 12px;
}
.categories button[aria-pressed='true'] span {
  background: var(--primary);
  color: var(--paper);
}
.issue {
  padding-block: 20px;
}
.state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 320px;
  padding: 36px 20px;
  text-align: center;
  color: var(--primary);
}
.state > svg {
  width: 36px;
  height: 36px;
  stroke-width: 1.35;
}
.state h2 {
  font-size: 22px;
}
.start {
  min-height: clamp(320px, 46vh, 500px);
  padding-bottom: 132px;
  border-radius: 24px;
  background:
    linear-gradient(var(--paper) 30%, #fafaf2f5 50%, #fafaf252),
    url('../../assets/harbor.png') center 60% / cover;
}
article {
  display: grid;
  grid-template-columns: minmax(40px, auto) minmax(0, 1fr) auto;
  gap: 18px;
  padding-block: 24px;
  align-items: start;
}
article + article,
.pagination {
  border-top: 1px solid var(--line);
}
.ordinal {
  font: italic 30px/1 var(--serif);
  color: #607a60;
}
.kind {
  width: 24px;
  height: 24px;
  color: var(--primary);
}
.excerpt h3 {
  font-size: 19px;
}
.version {
  background: #e8dcc7;
  color: #78471d;
}
.version.final {
  color: var(--primary);
  background: var(--soft);
}
.snippet {
  display: block;
  width: 100%;
  padding-block: 9px;
  color: inherit;
  text-align: left;
  line-height: 1.85;
}
.snippet:hover {
  color: var(--primary);
}
mark {
  color: #693b14;
  background: #f4d59c;
  border-radius: 4px;
  padding: 1px 2px;
}
.locate,
.excerpt footer button {
  white-space: nowrap;
  gap: 5px;
}
.excerpt footer {
  gap: 5px 18px;
}
.excerpt footer button {
  font-size: 13px;
}
.pagination {
  padding-block: 16px;
  color: var(--muted);
}
@media (min-width: 821px) and (max-width: 960px) {
  .categories {
    gap: 12px;
    justify-content: space-between;
  }
  .categories button {
    flex-wrap: wrap;
    gap: 5px;
  }
  .categories svg {
    display: none;
  }
}
@media (max-width: 820px) {
  .layout {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas: 'scope' 'query' 'filters' 'results' 'links';
    gap: 14px;
  }
  .tools {
    display: contents;
  }
  .links {
    grid-area: links;
    display: flex;
    flex-wrap: wrap;
    margin: 0;
  }
  .links .item {
    width: auto;
    padding: 9px 12px;
    margin: 0;
  }
  .filters {
    grid-area: filters;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 14px 16px;
    gap: 12px;
    border-radius: 18px;
  }
  .filters header,
  .filters small {
    grid-column: 1/-1;
  }
  .filters header {
    min-height: 26px;
  }
  .filters h2 {
    font-size: 17px;
  }
  .scope {
    padding-inline: 4px;
    grid-template-columns: 30px minmax(0, 1fr) auto;
  }
  .search-heading {
    margin-bottom: 16px;
  }
  .shortcuts {
    gap: 14px;
  }
  .categories {
    justify-content: space-between;
    gap: 6px;
  }
}
@media (max-width: 600px) {
  .filters {
    padding-block: 8px;
  }
  .filters.expanded {
    padding-bottom: 16px;
  }
  .filter-toggle {
    display: flex;
    grid-column: 1/-1;
    justify-content: flex-start;
    min-height: 34px;
    font-weight: 500;
  }
  .filter-toggle small {
    margin-left: auto;
    font-weight: 400;
  }
  .expanded .filter-toggle svg:last-child {
    transform: rotate(180deg);
  }
  .filters:not(.expanded) > :not(.filter-toggle),
  .filters header h2,
  .filters header:not(:has(button)) {
    display: none;
  }
  .filters.expanded header:has(button) {
    order: 1;
    justify-content: flex-end;
    min-height: 0;
  }
  .filters.expanded header button {
    padding: 0;
    font-size: 13px;
  }
  .shortcuts {
    width: 100%;
    justify-content: space-between;
    font-size: 13px;
    gap: 5px;
  }
  .shortcuts a {
    gap: 5px;
  }
  .shortcuts .outline {
    padding: 5px 12px;
    min-height: 34px;
  }
  .matches {
    border-radius: 18px;
  }
  .categories,
  article,
  .pagination,
  .issue {
    margin-inline: 16px;
  }
  .categories button {
    min-width: 0;
    font-size: 14px;
    gap: 4px;
    padding-block: 15px;
    flex-wrap: wrap;
  }
  .categories svg {
    display: none;
  }
  .categories span {
    max-width: 100%;
    word-break: break-all;
    padding: 1px 6px;
  }
  article {
    padding-block: 18px;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 10px;
  }
  .ordinal,
  .kind {
    display: none;
  }
  .excerpt {
    display: contents;
  }
  .locate {
    grid-column: 2;
    grid-row: 1;
  }
  .snippet,
  .excerpt footer {
    grid-column: 1 / -1;
  }
  .excerpt h3 {
    font-size: 17px;
  }
  .excerpt header {
    gap: 6px;
  }
  .source {
    width: 100%;
    justify-content: start;
    font-size: 13px;
  }
  .snippet {
    padding: 0;
    font-size: 16px;
  }
  .start {
    min-height: 270px;
    padding-bottom: 86px;
  }
}
@media (max-width: 365px) {
  .shortcuts svg {
    display: none;
  }
  .filters select {
    padding-inline: 8px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .filters input,
  .filters input::after {
    transition: none;
  }
}
</style>
