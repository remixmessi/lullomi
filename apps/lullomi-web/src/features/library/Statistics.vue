<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  ArrowUpRight,
  BookOpen,
  CalendarDays,
  ChartNoAxesColumn,
  Clock,
  Library,
  PenLine,
  Trash2,
  UserRound,
} from '@lucide/vue'
import { api, project, list, useAction, type Book, type S } from '../../shared/http'
import Modal from '../../shared/Modal.vue'

const route = useRoute()
const books = ref<Book[]>([]),
  id = ref(String(route.query.book || '')),
  book = computed(() => books.value.find((b) => b.id === id.value))
const { error, run, busy } = useAction(),
  loaded = ref(false),
  stats = ref<S['WritingStatistics']>()
const period = ref('14'),
  start = ref(''),
  end = ref(''),
  request = ref('days=14'),
  current = ref(0)
const series = computed(() => stats.value?.daily || [])
const day = computed(() => series.value[current.value])
const maximum = computed(() => Math.max(1, ...series.value.map((d) => d.manual + d.ai)))
const count = (n: number) => n.toLocaleString('zh-CN')
const progress = { daily: '每日目标', weekly: '每周目标', monthly: '每月目标', total: '完本目标' }
type Period = keyof typeof progress
const measures = computed(() => ({
  daily: stats.value?.today_net || 0,
  weekly: stats.value?.week_net || 0,
  monthly: stats.value?.month_net || 0,
  total: stats.value?.draft_words || 0,
}))
const goal = (key: Period) => stats.value?.goals.find((x) => x.period === key && x.metric === 'words')?.target
const editing = ref(false),
  key = ref<Period>('daily'),
  target = ref<number | ''>('')
function choose(k: Period) {
  key.value = k
  target.value = goal(k) ?? ''
}
function edit() {
  error.value = ''
  choose('daily')
  editing.value = true
}
function save() {
  run(async () => {
    if (!book.value || !stats.value) return
    if (target.value !== '' && !Number.isSafeInteger(target.value)) throw Error('请填写有效的正整数字数。')
    const result = await api<S['WritingGoalInfo']>(project(book.value) + '/goals', 'PUT', {
      metric: 'words',
      period: key.value,
      target: target.value || null,
    })
    stats.value.goals = stats.value.goals
      .filter((g) => g.period !== key.value || g.metric !== 'words')
      .concat(result)
    editing.value = false
  })
}
async function read(params = request.value) {
  if (!book.value) return
  const next = await api<S['WritingStatistics']>(project(book.value) + '/statistics?' + params)
  stats.value = next
  request.value = params
  current.value = next.daily.length - 1
}
function changeBook() {
  stats.value = undefined
  run(() => read())
}
function range() {
  run(async () => {
    if (period.value !== 'custom') return read('days=' + period.value)
    const days = (Date.parse(end.value) - Date.parse(start.value)) / 86400000 + 1
    if (!Number.isInteger(days) || days < 1 || days > 31)
      throw Error('请选择先后有序、最多 31 天的日期范围。')
    await read('days=' + days + '&to_date=' + end.value)
  })
}
function init() {
  run(async () => {
    books.value = await list('/projects')
    if (!book.value) id.value = books.value[0]?.id || ''
    await read()
    loaded.value = true
  })
}
onMounted(init)
</script>
<template>
  <main class="workspace">
    <aside class="rail stack">
      <h2>个人空间</h2>
      <div>
        <RouterLink to="/" class="item"><BookOpen />作品书架</RouterLink>
        <RouterLink to="/library" class="item"><Library />创作资源</RouterLink>
        <RouterLink to="/stats" class="item chosen"><ChartNoAxesColumn />创作数据</RouterLink>
        <RouterLink to="/tasks" class="item"><Clock />任务中心</RouterLink>
        <RouterLink to="/trash" class="item"><Trash2 />回收站</RouterLink>
      </div>
      <RouterLink to="/account" class="item"><UserRound />个人设置</RouterLink>
    </aside>
    <section class="stack">
      <header class="row between wrap">
        <h1>创作数据</h1>
        <div class="controls row wrap" v-if="book">
          <select
            aria-label="选择作品"
            v-model="id"
            :disabled="busy"
            @change="changeBook"
          >
            <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
          </select>
          <label class="row"
            ><CalendarDays /><select
              aria-label="统计周期"
              v-model="period"
              :disabled="busy"
              @change="period !== 'custom' && range()"
            >
              <option v-for="n in [7, 14, 30]" :key="n" :value="String(n)">最近 {{ n }} 天</option>
              <option value="custom">自选日期</option>
            </select></label
          >
        </div>
      </header>
      <nav class="tabs">
        <span class="active">字数与目标</span
        ><RouterLink v-if="book" :to="'/book/' + id + '/releases'">存稿与发布记录</RouterLink
        ><RouterLink to="/usage">模型用量</RouterLink>
      </nav>
      <form v-if="period === 'custom'" class="row wrap dates" @submit.prevent="range">
        <label>开始日期<input type="date" v-model="start" required :disabled="busy" /></label
        ><label>结束日期<input type="date" v-model="end" required :disabled="busy" /></label
        ><button class="outline" :disabled="busy">查询</button><small>最多 31 天</small>
      </form>
      <p v-if="error && !editing" class="error" role="alert">
        {{ error }} <button @click="init" v-if="!stats">重新读取</button>
      </p>
      <p v-if="busy && !stats" role="status">正在读取创作数据…</p>
      <div v-else-if="loaded && !book" class="landscape stack">
        <h2>还没有作品。</h2>
        <div class="row wrap">
          <RouterLink class="primary" to="/new">新建作品</RouterLink
          ><RouterLink to="/import">导入旧稿</RouterLink>
        </div>
      </div>
      <template v-if="stats && book">
        <section class="summary">
          <div>
            <small>今日净增</small><strong aria-label="今日净增">{{ count(stats.today_net) }} 字</strong
            ><small
              >手写 {{ stats.today_delta.manual }} · 采纳 {{ stats.today_delta.ai }} · 删除
              {{ stats.today_delta.removed }}</small
            >
          </div>
          <div>
            <small>本周净增</small><strong>{{ count(stats.week_net) }} 字</strong
            ><small>本月净增 {{ count(stats.month_net) }} 字</small>
          </div>
          <div>
            <small>全书正文</small><strong>{{ count(stats.draft_words) }} 字</strong
            ><small>共 {{ stats.chapters }} 章 · 已定稿 {{ stats.finalized_chapters }} 章</small>
          </div>
          <div>
            <small>存稿</small><strong>{{ stats.release.inventory }} 章</strong
            ><small
              >{{ count(stats.inventory_words) }} 字 · 连续可发
              {{ stats.release.continuous_chapters.length }} 章<span
                v-if="stats.release.inventory_days != null"
              >
                · 总计 {{ stats.release.inventory_days }} 天</span
              ></small
            >
          </div>
        </section>
        <div class="grid two">
          <article class="card stack">
            <header class="row between wrap">
              <h2>每日新增</h2>
              <div class="row legend"><small>手写</small><small>AI 采纳</small></div>
            </header>
            <small
              >{{ stats.timezone }}　·　{{ series[0]?.date }} 至 {{ series.at(-1)?.date }}　·　期间净增
              <b aria-label="期间净增">{{ count(stats.net) }} 字</b></small
            >
            <div class="chart" role="group" aria-label="每日新增">
              <button
                v-for="(d, i) in series"
                :key="d.date"
                :aria-label="d.date + ' 手写 ' + d.manual + '，AI 采纳 ' + d.ai + '，删除 ' + d.removed"
                :aria-pressed="i === current"
                @focus="current = i"
                @click="current = i"
                @mouseenter="current = i"
              >
                <span
                  v-if="d.manual + d.ai"
                  class="bar"
                  :style="{ height: ((d.manual + d.ai) * 100) / maximum + '%' }"
                  ><i :style="{ height: (d.manual * 100) / (d.manual + d.ai) + '%' }" /></span
                ><span v-else class="zero" />
                <small v-if="i % Math.ceil(series.length / 6) === 0">{{
                  d.date.slice(5).replace('-', '/')
                }}</small>
              </button>
            </div>
            <div v-if="day" class="row wrap detail" aria-live="polite">
              <b>{{ day.date.slice(5).replace('-', '/') }}</b
              ><span>手写 {{ count(day.manual) }}</span
              ><span>采纳 {{ count(day.ai) }}</span
              ><span>删除 {{ count(day.removed) }}</span>
            </div>
            <small>导入、恢复和切换分支不计入新增。点击柱形查看当日明细。</small>
          </article>
          <article class="card stack goals">
            <header class="row between wrap">
              <h2>创作目标</h2>
              <button :disabled="busy" aria-label="编辑目标" @click="edit"><PenLine />编辑</button>
            </header>
            <div v-for="(title, k) in progress" :key="k">
              <div class="row wrap between">
                <b>{{ title }}</b
                ><small v-if="goal(k)">{{ count(measures[k]) }} / {{ count(goal(k)!) }} 字</small
                ><small v-else>未设置</small>
              </div>
              <progress
                :aria-label="title"
                :value="Math.max(0, measures[k])"
                :max="goal(k) || 1"
                v-if="goal(k)"
              />
              <div v-else class="track" />
            </div>
            <RouterLink :to="'/book/' + id + '/releases'">查看存稿与发布记录<ArrowUpRight /></RouterLink>
          </article>
        </div>
        <section class="row wrap between panel">
          <span
            >所选期间　手写 {{ count(stats.writing_delta.manual) }} 字　采纳
            {{ count(stats.writing_delta.ai) }} 字　删除 {{ count(stats.writing_delta.removed) }} 字</span
          ><RouterLink
            :to="{ path: '/usage', query: { book: id, from: series[0]?.date, to: series.at(-1)?.date } }"
            >本书调用 {{ stats.model_usage.calls }} 次 · 查看用量<ArrowUpRight
          /></RouterLink>
        </section>
        <small
          >有草稿或修订 {{ stats.draft_chapters }} 章　·　有待审候选
          {{ stats.review_chapters }} 章。修订稿与已有定稿可并存，存稿只计尚未发布的定稿。</small
        >
      </template>
    </section>
    <Modal v-if="editing" title="编辑创作目标" @close="!busy && (editing = false)"
      ><form class="stack" @submit.prevent="save">
        <label
          >选择目标<select v-model="key" @change="choose(key)" :disabled="busy">
            <option v-for="(title, k) in progress" :key="k" :value="k">{{ title }}</option>
          </select></label
        >
        <label
          >目标字数<input
            type="number"
            min="1"
            max="9007199254740991"
            step="1"
            v-model.number="target"
            placeholder="留空取消目标"
            :disabled="busy"
        /></label>
        <p>每日、每周和每月按净增字数计算，完本进度以当前主线正文为准。留空保存即可取消该目标。</p>
        <p role="alert" class="error" v-if="error">{{ error }}</p>
        <button class="primary right" :disabled="busy">保存目标</button>
      </form></Modal
    >
  </main>
</template>
<style scoped>
.rail h2 {
  padding: 0 14px;
}
.controls select {
  width: auto;
  max-width: min(240px, 80vw);
  border-radius: 30px;
  background: transparent;
}
.dates {
  align-items: flex-end;
}
.dates label {
  width: 165px;
}
.summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding: 9px 0;
}
.summary > div {
  display: grid;
  align-content: start;
  gap: 6px;
  padding: 0 18px;
  border-left: 1px solid var(--line);
}
.summary > div:first-child {
  padding-left: 0;
  border: 0;
}
.summary strong {
  color: var(--ink);
  font: clamp(24px, 2.4vw, 38px) var(--serif);
}
.summary > div:first-child strong {
  color: #34735a;
}
.legend small:before {
  content: '';
  display: inline-block;
  width: 9px;
  height: 9px;
  margin-right: 6px;
  background: var(--primary);
  border-radius: 2px;
}
.legend small + small:before {
  background: #a9ba8f;
}
.chart {
  display: flex;
  height: 205px;
  border-bottom: 1px solid #b2beaa;
  background: repeating-linear-gradient(to top, transparent 0, transparent calc(25% - 1px), #d5dcca 25%);
  margin: 4px 0 22px;
}
.chart button {
  padding: 0;
  flex: 1;
  min-width: 0;
  align-items: flex-end;
  position: relative;
  border-radius: 6px 6px 0 0;
}
.chart button[aria-pressed='true'] {
  background: #d7e0ce69;
}
.chart small {
  position: absolute;
  top: calc(100% + 5px);
  font-size: 11px;
  white-space: nowrap;
}
.bar,
.zero {
  display: flex;
  align-items: flex-end;
  width: 74%;
  max-width: 44px;
  background: #a9ba8f;
  border-radius: 5px 5px 0 0;
  overflow: hidden;
  min-height: 2px;
}
.bar i {
  display: block;
  width: 100%;
  background: var(--primary);
}
.zero {
  height: 3px;
  background: #c6cfb7;
}
.detail {
  color: var(--ink);
  font-size: 13px;
}
.goals {
  gap: 27px;
}
.goals a {
  justify-content: flex-start;
}
.goals b {
  font-weight: 500;
}
.track,
progress {
  height: 8px;
  border-radius: 8px;
  background: #e0e5d4;
  margin-top: 12px;
  width: 100%;
  accent-color: var(--primary);
  border: none;
  overflow: hidden;
}
progress::-webkit-progress-bar {
  background: #e0e5d4;
}
progress::-webkit-progress-value {
  background: var(--primary);
  border-radius: 8px;
}
@media (max-width: 1080px) {
  .grid.two {
    grid-template-columns: 1fr;
  }
  .summary {
    grid-template-columns: 1fr 1fr;
    row-gap: 20px;
  }
  .summary > div:nth-child(odd) {
    border: 0;
    padding-left: 0;
  }
  .dates label {
    flex: 1 1 42%;
    min-width: 0;
  }
  .dates input {
    width: 100%;
    min-width: 0;
  }
  .chart {
    height: 166px;
  }
  .chart small {
    font-size: 10px;
  }
  .controls select {
    max-width: 38vw;
  }
}
</style>
