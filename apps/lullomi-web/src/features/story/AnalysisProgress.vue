<script setup lang="ts">
import { computed } from 'vue'
import { BookOpen, ArrowRight } from '@lucide/vue'
import type { S, Chapter } from '../../shared/http'
const props = defineProps<{
  task: S['TaskDetail']
  chapters: Chapter[]
  items: S['AnalysisProgress'][]
  coverage?: S['AnalysisCoverage']
}>()
defineEmits<{ facts: [] }>()
const labels: Record<string, string> = {
  completed: '已分析',
  reused: '已复用',
  queued: '等待分析',
  empty: '空章',
  failed: '分析失败',
  stale: '依据失效',
}
const rows = computed(() => {
  const order = new Map(
    props.chapters.map((chapter, index) => [chapter.id, { index, title: chapter.title }]),
  )
  return props.items
    .map((item) => ({ ...item, ...order.get(item.chapter_id) }))
    .sort((a, b) => (a.index ?? Infinity) - (b.index ?? Infinity))
})
const done = computed(
  () => rows.value.filter((r) => ['completed', 'reused'].includes(r.status)).length,
)
const empty = computed(() => rows.value.filter((r) => r.status === 'empty').length)
const missing = computed(() => rows.value.reduce((n, r) => n + (r.missing_evidence_count || 0), 0))
const failed = computed(() => rows.value.filter((r) => r.status === 'failed').length)
</script>
<template>
  <section class="stack" aria-label="逐章分析记录">
    <header class="row wrap">
      <strong v-if="coverage?.active">已覆盖 {{ done }} 章</strong
      ><strong v-else-if="coverage" class="error">覆盖记录已失效，请重新核对章节和版本。</strong>
      <span v-else>已分析 {{ done }} / {{ rows.length }} 章</span>
      <small
        >复用 {{ rows.filter((r) => r.status === 'reused').length }} 章 · 空章 {{ empty }} 章</small
      >
      <button class="right" @click="$emit('facts')">查看记忆与来源<ArrowRight /></button>
    </header>
    <progress :max="rows.length || 1" :value="done + empty" aria-label="已处理章节" />
    <div class="panel" v-if="task.status === 'uncertain' || failed || missing">
      <p v-if="task.status === 'uncertain'">
        外部请求结果不明，请先核对服务商记录。系统不会自动重发。
      </p>
      <p v-else-if="task.status === 'failed'">
        {{ task.queue_reason === 'model_error' ? '模型服务拒绝了本次请求。' : ''
        }}{{ failed }} 章分析失败。重试会继续处理未完成的章节，已完成的章节会保留。
      </p>
      <p v-if="missing">
        有 {{ missing }} 条记忆在分析时找不到逐字引文，请在记忆与来源中逐条核对。
      </p>
    </div>
    <div class="entries">
      <div class="entry heading" aria-hidden="true">
        <span>章节</span><span>分析版本</span><span>分析结果</span><span>提取记忆</span
        ><span>原文依据</span>
      </div>
      <article v-for="row in rows" :key="row.id" class="entry">
        <strong class="row"
          ><BookOpen /><span class="cut">{{ row.title || '不在当前目录' }}</span></strong
        >
        <span>{{
          row.revision_seq == null ? '版本不可用' : '第 ' + row.revision_seq + ' 版'
        }}</span>
        <span
          ><small class="badge" :class="{ error: row.status === 'failed' }">{{
            row.status === 'failed' && task.status === 'uncertain'
              ? '结果不明'
              : labels[row.status] || row.status
          }}</small></span
        >
        <span>{{ row.proposal_count == null ? '—' : row.proposal_count + ' 条' }}</span>
        <span v-if="row.missing_evidence_count" class="warn"
          >{{ row.missing_evidence_count }} 条缺少原文依据</span
        >
        <small v-else-if="row.missing_evidence_count === 0">{{
          row.proposal_count ? '均有引文' : '未提取到记忆'
        }}</small>
        <small v-else>{{ ['completed', 'reused'].includes(row.status) ? '未统计' : '—' }}</small>
      </article>
    </div>
    <small>记录按分析当时的版本统计。有引文的记忆仍须符合本书审核策略。</small>
  </section>
</template>
<style scoped>
progress {
  width: 100%;
  height: 8px;
  accent-color: var(--primary);
}
.entries {
  overflow: auto;
  max-height: 52dvh;
}
.entry {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) 1fr 1fr 1fr 1.35fr;
  gap: 14px;
  align-items: center;
  border-bottom: 1px solid var(--line);
  padding: 14px 6px;
}
.entry > * {
  min-width: 0;
  overflow-wrap: anywhere;
}
.entry svg {
  flex: none;
}
.heading {
  position: sticky;
  top: 0;
  background: var(--paper);
  font-size: 13px;
  color: var(--muted);
}
.warn {
  color: #85401f;
}
.panel p {
  margin: 4px 0;
}
@media (max-width: 850px) {
  .entry {
    grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
    gap: 8px;
  }
  .heading {
    display: none;
  }
  .entry > :last-child {
    grid-column: 1/-1;
  }
  .entry > :nth-child(4)::before {
    content: '记忆 ';
  }
}
</style>
