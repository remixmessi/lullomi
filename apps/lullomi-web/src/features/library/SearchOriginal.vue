<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft,
  ArrowUpRight,
  AtSign,
  BookOpen,
  Flag,
  Globe,
  History,
  LayoutDashboard,
  ListTree,
  MessagesSquare,
  PenLine,
  Replace,
  Search,
  Users,
  X,
} from '@lucide/vue'
import {
  api,
  branch,
  chapter,
  list,
  useAction,
  type Book,
  type Chapter,
  type Draft,
  type S,
} from '../../shared/http'
import { reading, session } from '../../shared/session'
import { passSearch } from '../writing/search'
import Cover from '../../shared/Cover.vue'
import Modal from '../../shared/Modal.vue'

type Hit = S['SearchHit']
type Category = S['SearchRequest']['category']
const labels = { text: '正文', entity: '人物', world: '设定', asset: '素材' } as const
const sections = [
  ['outlines', '故事大纲', ListTree],
  ['entities', '人物档案', Users],
  ['worlds', '世界观', Globe],
  ['foreshadows', '伏笔管理', Flag],
  ['facts', '记忆与来源', History],
] as const
const { busy, error, run } = useAction(),
  route = useRoute(),
  router = useRouter(),
  user = session()
const books = ref<Book[]>([]),
  bookId = ref(String(route.query.book || '')),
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
  const id =
    route.query.book === bookId.value && route.query.from
      ? route.query.from
      : reading()[bookId.value]
  return chapters.value.find((c) => c.id === id)
})
const desk = computed(() => base.value + '/write' + (target.value ? '/' + target.value.id : ''))
const q = ref(''),
  category = ref<Category>('text'),
  drafts = ref(true),
  exact = ref(false),
  result = ref<S['SearchResults']>(),
  offset = ref(0),
  limit = 10
const comparison = ref<{ hit: Hit; before: string; after: string }>()
const chapterNumbers = computed(() => new Map(chapters.value.map((row, i) => [row.id, i])))
const index = (id: string) => chapterNumbers.value.get(id) ?? -1
const canCite = (hit: Hit) =>
  hit.is_final && target.value && index(hit.id) >= 0 && index(hit.id) < index(target.value.id)
function resetQuery() {
  q.value = ''
  clear()
}
function clear() {
  result.value = undefined
  offset.value = 0
  error.value = ''
}
async function directory() {
  clear()
  q.value = volume.value = section.value = ''
  category.value = 'text'
  chapters.value = []
  volumes.value = []
  if (!book.value) return
  const b = branch(book.value)
  const [rows, parts] = await Promise.all([
    list<Chapter>(b + '/chapters'),
    list<S['VolumeInfo']>(b + '/volumes'),
  ])
  chapters.value = rows
  volumes.value = parts
}
onMounted(() =>
  run(async () => {
    books.value = await list('/projects')
    if (!book.value) bookId.value = books.value[0]?.id || ''
    await directory()
  }),
)
function search(next: Category = category.value, cursor = 0) {
  if (busy.value) return
  category.value = next
  if (!book.value || !q.value.trim()) {
    clear()
    return
  }
  const path = branch(book.value) + '/search/results'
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
  run(async () => {
    result.value = undefined
    const page = await api<S['SearchResults']>(path, 'POST', query)
    result.value = page
    offset.value = cursor
  })
}
function filterVolume() {
  section.value = ''
  search()
}
function go(hit: Hit, action: 'locate' | 'cite' = 'locate') {
  if (!book.value) return
  if (category.value !== 'text') {
    const url =
      category.value === 'asset'
        ? '/library?asset=' + hit.id + '&book=' + bookId.value
        : base.value +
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
  const jump = passSearch({ owner: user.me!.id, book: bookId.value, chapter: id }, action, {
    chapter_id: hit.id,
    revision_id: hit.revision_id,
    paragraph_id: hit.paragraph_id,
    start: hit.start,
    end: hit.end,
  })
  return router.push({ path: base.value + '/write/' + id, query: { jump } })
}
function showFinal(hit: Hit) {
  run(async () => {
    const url = chapter(book.value!, hit.id)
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
    return [vol?.title, '第 ' + row.paragraph + ' 段', row.is_final ? '定稿' : '草稿']
      .filter(Boolean)
      .join(' · ')
  }
  return category.value === 'asset'
    ? '第 ' + row.page + ' 页 · 第 ' + row.paragraph + ' 段 · 本书已授权'
    : labels[category.value]
}
</script>
<template>
  <main class="workspace" v-if="book">
    <aside class="rail stack">
      <RouterLink class="current row" :to="base"
        ><Cover :title="book.title" :cover-id="book.cover_id" />
        <h3 class="cut">{{ book.title }}</h3></RouterLink
      >
      <div>
        <RouterLink class="item" :to="base"><LayoutDashboard />作品概览</RouterLink>
        <RouterLink class="item chosen" :to="desk"><PenLine />写作台</RouterLink>
      </div>
      <div>
        <small>故事资料</small>
        <RouterLink
          class="item"
          v-for="[key, name, icon] in sections"
          :key="key"
          :to="base + '?tab=' + key"
          ><component :is="icon" />{{ name }}</RouterLink
        >
      </div>
      <RouterLink to="/" class="item"><ArrowLeft />返回书架</RouterLink>
    </aside>
    <section class="stack">
      <header class="row between wrap">
        <h1>搜索原文</h1>
        <div class="row wrap shortcuts">
          <RouterLink class="outline" :to="base + '?tab=directory&operation=replace'"
            ><Replace />跨章替换</RouterLink
          >
          <RouterLink class="outline" :to="desk"><ArrowLeft />返回写作台</RouterLink>
          <RouterLink class="primary" :to="base + '?tab=questions'"
            ><MessagesSquare />问这本书</RouterLink
          >
        </div>
      </header>
      <section class="stack controls">
        <form class="row" @submit.prevent="search()" role="search">
          <div class="field">
            <Search /><input
              aria-label="搜索关键词"
              placeholder="搜索当前作品的正文"
              type="search"
              required
              maxlength="200"
              v-model="q"
              @input="clear"
              :disabled="busy"
            /><button
              v-if="q"
              type="button"
              :disabled="busy"
              aria-label="清空搜索"
              @click="resetQuery"
            >
              <X />
            </button>
          </div>
          <select
            aria-label="章节范围"
            v-model="section"
            @change="search()"
            :disabled="busy || category !== 'text'"
          >
            <option value="">全部章节</option>
            <option v-for="c in listed" :key="c.id" :value="c.id">
              {{ index(c.id) + 1 }} · {{ c.title }}
            </option>
          </select>
          <button class="primary" :disabled="busy || !q.trim()">搜索</button>
        </form>
        <nav class="tabs" aria-label="搜索结果分类">
          <button
            v-for="(name, key) in labels"
            :key="key"
            :aria-pressed="category === key"
            :disabled="busy"
            :class="{ active: category === key }"
            @click="search(key)"
          >
            {{ name }}{{ result ? ' ' + result.counts[key] : '' }}
          </button>
        </nav>
      </section>
      <div class="grid hits">
        <aside class="card stack filters">
          <h2>查找范围</h2>
          <label
            >作品<select
              aria-label="选择作品"
              v-model="bookId"
              @change="run(directory)"
              :disabled="busy"
            >
              <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
            </select></label
          >
          <label v-if="category === 'text'"
            >卷<select
              v-model="volume"
              @change="filterVolume"
              :disabled="busy"
              aria-label="选择分卷"
            >
              <option value="">全部分卷</option>
              <option v-for="v in volumes" :key="v.id" :value="v.id">{{ v.title }}</option>
            </select></label
          >
          <label v-if="category === 'text'" class="row between rule"
            >包含草稿<input type="checkbox" v-model="drafts" @change="search()" :disabled="busy"
          /></label>
          <label class="row between"
            >精确匹配<input type="checkbox" v-model="exact" @change="search()" :disabled="busy"
          /></label>
          <small>精确匹配区分英文字母大小写。</small>
          <small v-if="category === 'text' && target"
            >引用到本章时，所选定稿段落会加入《{{ target.title }}》的本章资料。</small
          >
        </aside>
        <section class="stack matches" aria-live="polite">
          <p v-if="error" role="alert" class="error">{{ error }}</p>
          <p v-if="busy && !result" class="empty">正在查找…</p>
          <template v-else-if="result">
            <p v-if="!result.items.length" class="empty">未找到匹配{{ labels[category] }}。</p>
            <article class="card stack" v-for="(hit, i) in result.items" :key="i">
              <header class="row">
                <i v-if="category === 'text'">{{ index(hit.id) < 0 ? '—' : String(index(hit.id) + 1).padStart(2, '0') }}</i>
                <h3>{{ hit.title }}</h3>
                <button class="right" :disabled="busy" @click="go(hit)">
                  <ArrowUpRight />{{ category === 'text' && !hit.is_draft ? '查看定稿' : '定位' }}
                </button>
              </header>
              <button class="snippet prose" :disabled="busy" @click="go(hit)">
                <span
                  >{{ hit.before }}<mark>{{ hit.match }}</mark
                  >{{ hit.after }}</span
                >
              </button>
              <footer class="row between wrap">
                <small>{{ context(hit) }}</small
                ><button :disabled="busy" v-if="canCite(hit)" @click="go(hit, 'cite')">
                  <AtSign />引用到本章
                </button>
              </footer>
            </article>
            <nav class="row between" v-if="result.next_cursor != null || offset">
              <button :disabled="!offset || busy" @click="search(category, offset - limit)">
                上一页</button
              >第 {{ 1 + offset / limit }} 页<button
                :disabled="busy || result.next_cursor === null"
                @click="search(category, offset + limit)"
              >
                下一页
              </button>
            </nav>
          </template>
          <div v-else-if="!error" class="panel row">
            <BookOpen />
            <p>
              {{
                category === 'asset'
                  ? '只查找已授权当前作品引用的素材。'
                  : '输入关键词，查找本书的正文、人物、设定和已授权素材。'
              }}
            </p>
          </div>
        </section>
      </div>
    </section>
  </main>
  <main v-else class="page stack">
    <h1>搜索原文</h1>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-else-if="busy">正在读取作品…</p>
    <p v-else>还没有作品。<RouterLink to="/new">新建作品</RouterLink></p>
  </main>
  <Modal v-if="comparison" title="查看定稿" @close="comparison = undefined"
    ><div class="stack">
      <h3>{{ comparison.hit.title }} · 第 {{ comparison.hit.paragraph }} 段</h3>
      <p>本段来自定稿，当前草稿另有修改。</p>
      <p class="prose scroll">
        {{ comparison.before }}<mark>{{ comparison.hit.match }}</mark
        >{{ comparison.after }}
      </p>
      <RouterLink class="outline" :to="base + '/write/' + comparison.hit.id"
        >打开当前草稿</RouterLink
      >
    </div></Modal
  >
</template>
<style scoped>
.current {
  justify-content: flex-start;
  padding-inline: 12px;
}
.current .cover {
  width: 42px;
}
.rail small {
  display: block;
  margin: 4px 14px 8px;
}
.controls {
  gap: 0;
}
.field {
  flex: 1;
  min-width: 0;
}
.field input {
  padding-left: 40px;
  border-radius: 24px;
}
.field > svg {
  left: 15px;
}
.field input::-webkit-search-cancel-button {
  display: none;
}
form select {
  width: min(25%, 175px);
  border-radius: 24px;
  background: transparent;
}
.hits {
  grid-template-columns: minmax(0, 1fr) minmax(255px, 34%);
}
.matches {
  grid-column: 1;
  grid-row: 1;
}
.filters {
  grid-column: 2;
}
.filters select {
  background: transparent;
}
.filters label.row {
  color: var(--ink);
}
.filters input[type='checkbox'] {
  appearance: none;
  position: relative;
  width: 36px;
  height: 21px;
  border-radius: 15px;
  background: #c3cabb;
  padding: 0;
  transition: background 0.3s;
}
.filters input[type='checkbox']:checked {
  background: var(--primary);
}
.filters input[type='checkbox']:after {
  content: '';
  position: absolute;
  left: 3px;
  top: 2px;
  width: 15px;
  height: 15px;
  background: var(--paper);
  border-radius: 50%;
  transition: transform 0.3s;
}
.filters input[type='checkbox']:checked:after {
  transform: translateX(14px);
}
article {
  gap: 10px;
}
article i {
  font: italic 29px/1 var(--serif);
  color: var(--primary);
  margin-right: 12px;
}
article .right {
  white-space: nowrap;
}
article h3 {
  font-size: 18px;
}
.snippet {
  justify-content: flex-start;
  color: inherit;
  text-align: left;
  overflow-wrap: anywhere;
}
.snippet span {
  min-width: 0;
}
.snippet:hover {
  color: var(--primary);
}
mark {
  color: #704319;
  background: #f2d39b;
  border-radius: 3px;
  padding: 1px 2px;
}
@media (max-width: 860px) {
  .current,
  .rail small {
    display: none;
  }
  .hits {
    grid-template-columns: minmax(0, 1fr);
  }
  .matches,
  .filters {
    grid-column: auto;
    grid-row: auto;
  }
  .filters {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .filters h2 {
    display: none;
  }
  .filters small {
    grid-column: 1/-1;
  }
  .filters .rule {
    border: 0;
    padding: 0;
  }
  .shortcuts {
    gap: 8px;
  }
  .shortcuts a {
    font-size: 13px;
    padding: 6px 10px;
  }
  .shortcuts svg {
    display: none;
  }
}
@media (max-width: 520px) {
  form.row {
    flex-wrap: wrap;
    gap: 8px;
  }
  .field {
    flex-basis: 100%;
  }
  form select {
    flex: 1;
  }
  .tabs {
    justify-content: space-between;
    gap: 8px;
  }
  article i {
    margin-right: 0;
  }
  .filters {
    padding: 14px;
    gap: 10px;
  }
  .filters select {
    font-size: 13px;
  }
  .filters input[type='checkbox'] {
    min-height: 21px;
  }
}
</style>
