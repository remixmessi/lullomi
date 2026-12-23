<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  BookOpen,
  ChartNoAxesColumn,
  Clock,
  History,
  Library,
  Search,
  Trash2,
  UserRound,
  RotateCcw,
  RefreshCw,
  ArrowUpRight,
} from '@lucide/vue'
import { api, message, useAction, type S } from '../../shared/http'

type Entry = S['TrashPage']['items'][number]
const categories = {
  project: {
    title: '作品',
    detail: '包含章节',
    hint: '作品恢复到书架后，原有章节和版本一并保留。模型外发默认关闭。',
  },
  chapter: {
    title: '章节',
    detail: '所属作品',
    hint: '仅显示书架上作品的主线章节。已删除整本书时，请先恢复作品。',
  },
  asset: { title: '素材', detail: '素材类型', hint: '素材恢复到创作资源后，需重新授权作品引用。' },
}
type Kind = keyof typeof categories
const initial = useRoute().query.kind
const kind = ref<Kind>(initial === 'chapter' || initial === 'asset' ? initial : 'project')
const { busy, error, run } = useAction()
const result = ref<S['TrashPage']>(),
  notice = ref<{ text: string; to: string; link: string }>()
const input = ref(''),
  query = ref(''),
  cursor = ref(0),
  limit = 20
const date = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'long', day: 'numeric' })
const chapterTypes: Record<string, string> = {
  body: '正文',
  extra: '番外',
  prologue: '序章',
  epilogue: '尾声',
}
function detail(row: Entry) {
  if ('chapter_count' in row) return row.chapter_count + ' 章'
  if ('project_title' in row) return row.project_title
  return row.kind === 'document' ? '导入文档' : row.kind === 'note' ? '私人手记' : '个人素材'
}
function state(row: Entry) {
  if ('can_restore' in row && !row.can_restore) return '需先恢复原分卷'
  if (!row.is_deleted) return '待启用'
  if ('chapter_kind' in row) return chapterTypes[row.chapter_kind] || '章节'
  if ('kind' in row) return '未授权'
  return row.status === 'active' ? '创作中' : '已删除'
}
async function read(offset: number): Promise<S['TrashPage']> {
  const params = new URLSearchParams({
    kind: kind.value,
    limit: String(limit),
    cursor: String(offset),
    q: query.value,
  })
  const page = await api<S['TrashPage']>('/me/trash?' + params)
  if (offset && !page.items.length) return read(0)
  cursor.value = offset
  result.value = page
  return page
}
function load(offset = 0, tab: Kind = kind.value) {
  run(async () => {
    if (tab !== kind.value) {
      kind.value = tab
      input.value = ''
    }
    if (input.value.trim() !== query.value) offset = 0
    query.value = input.value.trim()
    result.value = notice.value = undefined
    await read(offset)
  })
}
function clear() {
  input.value = ''
  load()
}
function restore(row: Entry) {
  run(async () => {
    notice.value = undefined
    const isChapter = 'project_id' in row
    const path = isChapter
      ? '/projects/' + row.project_id + '/branches/' + row.branch_id + '/chapters/' + row.id
      : ('kind' in row ? '/resources/' : '/projects/') + row.id
    let version = isChapter ? row.order_version : row.lock_version
    const apply = (step: string) =>
      api<S['ChapterChange'] | S['Book'] | S['AssetChange']>(
        path + '/' + step,
        'POST',
        undefined,
        '"' + version + '"',
      )
    try {
      if (row.is_deleted) {
        const restored = await apply('restore')
        version = 'order_version' in restored ? restored.order_version : restored.lock_version
      }
      await apply('enable')
    } catch (e) {
      result.value = undefined
      let entry: Entry | undefined
      try {
        // 恢复会更新排序时间，待启用的记录会移到第一页。
        entry = (await read(0)).items.find((x) => x.id === row.id)
      } catch {
        throw new Error('未能确认操作结果，请刷新回收站再核对。')
      }
      throw new Error(
        entry && !entry.is_deleted ? '已恢复，尚未启用。核对后可继续启用。' : message(e),
      )
    }
    notice.value = isChapter
      ? {
          text: '《' + row.title + '》已恢复到原作品。',
          to: '/book/' + row.project_id + '/write/' + row.id,
          link: '打开章节',
        }
      : 'kind' in row
        ? {
            text: '《' + row.title + '》已恢复，作品引用仍未授权。',
            to: '/library?asset=' + row.id,
            link: '管理素材授权',
          }
        : { text: '《' + row.title + '》已恢复，模型外发已关闭。', to: '/', link: '返回书架' }
    result.value = undefined
    await read(cursor.value)
  })
}
onMounted(() => load())
</script>
<template>
  <main class="workspace">
    <aside class="rail stack">
      <h2>个人空间</h2>
      <div>
        <RouterLink class="item" to="/"><BookOpen />作品书架</RouterLink>
        <RouterLink class="item" to="/library"><Library />创作资源</RouterLink>
        <RouterLink class="item" to="/stats"><ChartNoAxesColumn />创作数据</RouterLink>
        <RouterLink class="item" to="/tasks"><Clock />任务中心</RouterLink>
        <RouterLink class="item chosen" to="/trash"><Trash2 />回收站</RouterLink>
      </div>
      <RouterLink class="item" to="/account"><UserRound />个人设置</RouterLink>
    </aside>
    <section class="stack" :aria-busy="busy">
      <header class="row between wrap">
        <h1>回收站</h1>
        <form class="field" role="search" @submit.prevent="load()">
          <input
            v-model="input"
            type="search"
            aria-label="搜索已删除的项目"
            placeholder="搜索已删除的项目"
            maxlength="200"
            :disabled="busy"
            @search="load()"
          />
          <button :disabled="busy" aria-label="按标题搜索"><Search /></button>
        </form>
      </header>
      <nav class="tabs" aria-label="回收站分类">
        <button
          v-for="(item, key) in categories"
          :key="key"
          :disabled="busy"
          :class="{ active: kind === key }"
          :aria-pressed="kind === key"
          @click="load(0, key)"
        >
          {{ item.title }}
        </button>
        <button class="right" :disabled="busy" aria-label="刷新回收站" @click="load(cursor)">
          <RefreshCw />
        </button>
      </nav>
      <p class="row panel"><History />{{ categories[kind].hint }}</p>
      <p v-if="notice" class="row wrap success" role="status">
        <span>{{ notice.text }}</span
        ><RouterLink :to="notice.to">{{ notice.link }}<ArrowUpRight /></RouterLink>
      </p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <div v-if="query" class="row wrap">
        <span>标题含“{{ query }}”</span><button :disabled="busy" @click="clear">清除筛选</button>
      </div>
      <template v-if="result">
        <div class="card ledger" v-if="result.items.length">
          <table>
            <thead>
              <tr>
                <th scope="col">已删除{{ categories[kind].title }}</th>
                <th scope="col">{{ categories[kind].detail }}</th>
                <th scope="col">{{ kind === 'chapter' ? '章节类型' : '状态' }}</th>
                <th scope="col">删除日期</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in result.items" :key="row.id">
                <th scope="row">{{ row.title }}</th>
                <td :data-label="categories[kind].detail">{{ detail(row) }}</td>
                <td :data-label="kind === 'chapter' ? '章节状态' : '状态'">{{ state(row) }}</td>
                <td data-label="删除日期">
                  {{ row.deleted_at ? date.format(new Date(row.deleted_at)) : '已恢复' }}
                </td>
                <td>
                  <button
                    v-if="!('can_restore' in row) || row.can_restore"
                    :disabled="busy"
                    @click="restore(row)"
                  >
                    <RotateCcw />{{ row.is_deleted ? '恢复' : '继续启用' }}</button
                  ><span v-else>暂不可用</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="empty">
          {{
            query
              ? '没有匹配的' + categories[kind].title + '。'
              : '暂无需要恢复的' + categories[kind].title + '。'
          }}
        </p>
        <footer v-if="cursor || result.next_cursor !== null" class="row between">
          <button :disabled="busy || !cursor" @click="load(cursor - limit)">上一页</button>第
          {{ 1 + cursor / limit }} 页<button
            :disabled="busy || result.next_cursor === null"
            @click="load(cursor + limit)"
          >
            下一页
          </button>
        </footer>
      </template>
      <p v-else-if="busy" class="empty">正在读取回收站…</p>
    </section>
  </main>
</template>
<style scoped>
.field {
  width: min(255px, 100%);
}
.field input {
  border-radius: 24px;
}
.field button {
  padding: 8px;
  right: 8px;
}
.panel {
  color: #435548;
}
.ledger {
  padding: 0;
  overflow: hidden;
}
.success {
  color: var(--ink);
}
.success a {
  font-weight: 600;
}
.stack .wrap {
  overflow-wrap: anywhere;
}
table {
  border-collapse: collapse;
  width: 100%;
  table-layout: fixed;
  text-align: left;
}
thead {
  background: #dfe5d6;
  color: #495b4d;
  font-size: 13px;
}
th,
td {
  padding: 18px 20px;
  overflow-wrap: anywhere;
}
thead th {
  font-weight: 500;
  padding-block: 14px;
}
thead th:first-child {
  width: 30%;
}
thead th:nth-child(4) {
  width: 21%;
}
thead th:last-child {
  width: 140px;
}
tbody th {
  font: 600 17px/1.6 var(--serif);
  color: var(--ink);
}
tbody tr + tr {
  border-top: 1px solid var(--line);
}
tbody button {
  font-weight: 600;
}
tbody tr:hover {
  background: #e4e9da69;
}
@media (max-width: 1080px) {
  th,
  td {
    padding-inline: 12px;
  }
  thead th:last-child {
    width: 115px;
  }
}
@media (max-width: 740px) {
  .field {
    width: 100%;
  }
  .ledger {
    border-radius: 18px;
  }
  table,
  tbody {
    display: block;
  }
  thead {
    display: none;
  }
  tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 7px 14px;
    padding: 18px;
  }
  td,
  th {
    padding: 0;
    grid-column: 1;
  }
  td {
    font-size: 13px;
    color: var(--muted);
  }
  td[data-label]:before {
    content: attr(data-label);
    margin-right: 10px;
  }
  td:last-child {
    grid-area: 1/2/3/3;
    align-self: start;
  }
  td button {
    padding: 6px 0;
    font-size: 14px;
  }
}
</style>
