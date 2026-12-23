<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CalendarDays, Download, Info } from '@lucide/vue'
import { api, saveText, useAction, type S } from '../../shared/http'

type Group = 'model' | 'project' | 'task'
type Report = S['UsageReport']
type Row = NonNullable<Report['groups']>[number]
const labels = { model: '按模型', project: '按作品', task: '按任务' }
const kinds: Record<string, string> = {
  write: '单章写作',
  inline: '续写',
  review: '审稿',
  analyze_history: '旧稿分析',
  analysis: '旧稿分析',
  planning: '策划提案',
  extract: '提取记忆',
  study: '拆书',
  question: '问这本书',
  debug: '节点调试',
  resource_organize: '整理资料',
}
const route = useRoute(),
  router = useRouter()
const book = ref(String(route.query.book || '')),
  title = ref('')
const group = ref<Group>('model'),
  start = ref(String(route.query.from || '')),
  end = ref(String(route.query.to || '')),
  selected = ref('')
const applied = ref({ from_date: '', to_date: '' }),
  result = ref<Report>()
const { run, busy, error } = useAction()
const tokenCount = (n: number | null) => (n === null ? '未知' : n.toLocaleString('zh-CN'))
const amountText = (a: Report['amounts'][number]) =>
  a.currency + ' ' + a.amount.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
const basis = (key: string) => (key === 'provider' ? '服务商' : '估算')
function name(row: Row) {
  if (!row.group_id || group.value !== 'task') return row.label
  return (kinds[row.label] || row.label) + ' · ' + row.group_id.slice(0, 8)
}
const key = (row: Row) => row.group_id || row.label
const rows = computed(() => result.value?.groups || [])
const report = computed(() => {
  const all = result.value
  if (!all || !selected.value) return all
  const item = rows.value.find((row) => key(row) === selected.value)
  if (item) return { ...item, timezone: all.timezone, groups: [item] }
})
function query(next = group.value, reset = false, global = false) {
  run(async () => {
    if (reset) start.value = end.value = ''
    if (start.value && end.value && start.value > end.value) throw Error('开始日期不能晚于结束日期。')
    const params = new URLSearchParams({ group_by: next })
    if (start.value) params.set('from_date', start.value)
    if (end.value) params.set('to_date', end.value)
    if (book.value && !global) {
      if (!/^[a-f0-9-]{36}$/i.test(book.value)) throw Error('作品编号无效。')
      if (!title.value) title.value = (await api<S['BookSettings']>('/projects/' + book.value)).title
      params.set('project_id', book.value)
    }
    const response = await api<Report>('/me/usage?' + params)
    if (global) {
      book.value = ''
      title.value = ''
      await router.replace('/usage')
    }
    applied.value = { from_date: start.value, to_date: end.value }
    selected.value = ''
    group.value = next
    result.value = response
  })
}
function exportRows() {
  if (!report.value) return
  saveText(
    'Lullomi-用量与费用.json',
    JSON.stringify(
      { group_by: group.value, project_id: book.value || null, ...applied.value, report: report.value },
      null,
      2,
    ),
  )
}
onMounted(() => query())
</script>
<template>
  <div class="row between wrap panel" v-if="book">
    <strong>{{ title || '当前作品' }} · 主线</strong
    ><button :disabled="busy" @click="query(group, true, true)">全部作品与个人用量</button>
  </div>
  <nav class="tabs" aria-label="用量分组">
    <button
      v-for="(label, k) in labels"
      :key="k"
      :class="{ active: group === k }"
      :aria-pressed="group === k"
      :disabled="busy"
      @click="query(k)"
    >
      {{ label }}
    </button>
  </nav>
  <form class="row wrap controls" @submit.prevent="query()">
    <CalendarDays />
    <label>开始日期<input type="date" v-model="start" :disabled="busy" /></label>
    <label>结束日期<input type="date" v-model="end" :disabled="busy" /></label>
    <button class="outline" :disabled="busy">查询</button
    ><button type="button" :disabled="busy" @click="query(group, true)">全部日期</button>
    <button type="button" class="outline right" :disabled="!report || busy" @click="exportRows">
      <Download />导出记录
    </button>
  </form>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <p v-if="busy" role="status">正在读取用量…</p>
  <template v-else-if="report">
    <div class="row between wrap">
      <select aria-label="选择统计项" v-model="selected" :disabled="!rows.length">
        <option value="">查看全部</option>
        <option v-for="row in rows" :key="key(row)" :value="key(row)">{{ name(row) }}</option>
      </select>
      <small
        >{{ applied.from_date || '最早记录' }} 至 {{ applied.to_date || '现在' }}　·　{{
          report.timezone
        }}</small
      >
    </div>
    <section class="summary">
      <div>
        <small>调用次数</small
        ><strong aria-label="调用次数">{{ report.calls.toLocaleString('zh-CN') }}</strong
        ><small>含未采纳候选</small>
      </div>
      <div>
        <small>输入 Token</small><strong>{{ tokenCount(report.input_tokens) }}</strong>
      </div>
      <div>
        <small>输出 Token</small><strong>{{ tokenCount(report.output_tokens) }}</strong>
      </div>
      <div>
        <small>分币种金额</small><strong v-if="!report.amounts.length">—</strong>
        <div v-for="a in report.amounts" :key="a.currency + a.basis" class="row wrap">
          <b>{{ amountText(a) }}</b
          ><small>{{ basis(a.basis) }}</small>
        </div>
        <small>金额未知 {{ report.unknown_amounts }} 次</small>
      </div>
    </section>
    <div v-if="report.calls" class="ledger">
      <div class="entry headings">
        <span>{{ group === 'model' ? '模型连接' : group === 'project' ? '作品' : '任务' }}</span
        ><span>调用</span><span>输入</span><span>输出</span><span>金额及依据</span>
      </div>
      <div v-for="row in report.groups" :key="key(row)" class="entry">
        <strong>{{ name(row) }}</strong><span><small>调用 </small>{{ row.calls }}</span
        ><span><small>输入 </small>{{ tokenCount(row.input_tokens) }}</span
        ><span><small>输出 </small>{{ tokenCount(row.output_tokens) }}</span>
        <div>
          <div class="row wrap" v-for="a in row.amounts" :key="a.currency + a.basis">
            <span>{{ amountText(a) }}</span
            ><span class="badge">{{ basis(a.basis) }}</span>
          </div>
          <small v-if="row.unknown_amounts">未知 · {{ row.unknown_amounts }} 次</small>
        </div>
      </div>
    </div>
    <p v-else class="panel">此期间没有模型调用记录。</p>
    <p class="row panel">
      <Info />费用仅供统计。优先记录服务商返回的金额，有完整单价和用量时才估算。未知金额不计入合计。{{
        book ? '不含个人连接测试。' : '连接测试归入个人用量。'
      }}
    </p>
  </template>
</template>
<style scoped>
.controls {
  align-items: flex-end;
}
.controls svg {
  margin-bottom: 10px;
}
.controls button svg {
  margin: 0;
}
.controls label {
  width: 155px;
  min-width: 0;
}
.controls input {
  width: 100%;
  min-width: 0;
}
select {
  width: auto;
  max-width: 100%;
}
.summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding: 8px 0 16px;
}
.summary > div {
  padding: 0 16px;
  display: grid;
  gap: 6px;
  align-content: start;
  border-left: 1px solid var(--line);
  overflow-wrap: anywhere;
}
.summary > div:first-child {
  border: 0;
  padding-left: 0;
}
.summary strong {
  font: 34px var(--serif);
  color: var(--ink);
}
.summary b {
  font: 22px var(--serif);
  color: var(--ink);
}
.ledger {
  border-radius: 20px;
  border: 1px solid var(--line);
  overflow: hidden;
  background: #fafaf288;
}
.entry {
  display: grid;
  align-items: center;
  gap: 16px;
  grid-template-columns: 1.45fr 0.55fr 1fr 1fr 1.7fr;
  padding: 18px 24px;
  border-top: 1px solid var(--line);
  overflow-wrap: anywhere;
}
.entry > span small {
  display: none;
}
.headings {
  border: none;
  background: #dfe6d6;
  color: var(--ink);
}
.entry .row + .row {
  margin-top: 6px;
}
@media (max-width: 980px) {
  .summary {
    grid-template-columns: 1fr 1fr;
    row-gap: 20px;
  }
  .summary > div:nth-child(odd) {
    border: none;
    padding-left: 0;
  }
  .summary strong {
    font-size: 26px;
  }
  .entry {
    grid-template-columns: repeat(3, 1fr);
    padding: 16px;
    gap: 10px;
  }
  .entry > strong,
  .entry > div {
    grid-column: 1/-1;
  }
  .headings {
    display: none;
  }
  .entry > span small {
    display: block;
  }
  .controls > svg {
    display: none;
  }
  .controls label {
    flex: 1 1 43%;
  }
  .controls .outline {
    padding-inline: 12px;
  }
  .controls {
    gap: 8px;
  }
}
</style>
