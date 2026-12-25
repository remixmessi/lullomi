<script setup lang="ts">
import { computed, ref } from 'vue'
import { orderedDimensions } from './study'
import { ArrowUpRight, History } from '@lucide/vue'
import { type S, taskLabels } from '../../shared/http'
const props = defineProps<{
  runs: S['StudyRunInfo'][]
  templates: S['TemplateWithDimensions'][]
  disabled: boolean
}>()
defineEmits<{ open: [id: string] }>()
const scope = ref(''),
  version = ref('')
const versions = computed(() =>
  [...new Set(props.runs.map((row) => row.source_version))].sort((a, b) => b - a),
)
const filtered = computed(() =>
  props.runs.filter(
    (row) =>
      (!version.value || row.source_version === Number(version.value)) &&
      (!scope.value || scope.value === row.scope),
  ),
)
function templateName(row: S['StudyRunInfo']) {
  const template = props.templates.find((t) => t.id === row.template_version_id)
  return template
    ? template.title + ' · 第 ' + template.version + ' 版'
    : orderedDimensions(row.dimensions).join('、')
}
</script>
<template>
  <section class="stack">
    <header class="row between wrap">
      <div class="row">
        <select v-model="version" aria-label="原书版本">
          <option value="">全部版本</option>
          <option v-for="v in versions" :key="v" :value="String(v)">第 {{ v }} 版</option></select
        ><select v-model="scope" aria-label="报告范围">
          <option value="">全部范围</option>
          <option value="all">全书</option>
          <option value="selected">手动选章</option>
        </select>
      </div>
      <small class="row"><History />回看历史报告不会调用模型</small>
    </header>
    <section class="records" aria-label="分析记录">
      <div class="columns titles" aria-hidden="true">
        <span>分析时间</span><span>原书版本</span><span>选择范围</span><span>分析内容</span
        ><span>完整覆盖</span><span>任务状态</span><span>报告</span>
      </div>
      <button
        v-for="r in filtered"
        :key="r.id"
        class="columns entry"
        :disabled="disabled"
        @click="$emit('open', r.id)"
      >
        <time :datetime="r.created_at">{{
          new Date(r.created_at).toLocaleString('zh-CN', {
            dateStyle: 'medium',
            timeStyle: 'short',
          })
        }}</time>
        <span>第 {{ r.source_version }} 版</span
        ><span>{{ r.scope === 'all' ? '全书' : '选章' }} {{ r.selected_count }} 章</span>
        <span class="subject"
          >{{ templateName(r) }}<small v-if="!r.source_available">缺少原件</small></span
        >
        <span>{{
          r.covered_count === null ? '尚无报告' : r.covered_count + ' / ' + r.selected_count + ' 章'
        }}</span>
        <span class="badge">{{ taskLabels[r.status] }}</span><strong class="row"
          >{{
            r.report_generation === null
              ? '查看进度'
              : r.partial
                ? '部分报告'
                : r.scope === 'all'
                  ? '报告总览'
                  : '选章报告'
          }}<ArrowUpRight
        /></strong>
      </button>
      <p v-if="!filtered.length" class="panel">没有符合条件的分析记录。</p>
    </section>
    <p>完整覆盖按最新一版报告统计。打开记录可查看当时选中的章节、原文依据和历次报告版本。</p>
  </section>
</template>
<style scoped>
select {
  width: auto;
  border-radius: 32px;
}
.records {
  background: var(--paper);
  border-radius: 21px;
  overflow: hidden;
}
.columns {
  width: 100%;
  display: grid;
  align-items: center;
  grid-template-columns: 1.3fr 0.7fr 0.9fr 2.2fr 0.95fr 1fr 1fr;
  gap: 16px;
  padding: 22px 25px;
  overflow-wrap: anywhere;
}
.columns > * {
  min-width: 0;
  justify-self: start;
}
.titles {
  background: #e1e6d7;
  padding-block: 14px;
  color: var(--muted);
}
.entry + .entry {
  border-top: 1px solid var(--line);
}
.entry {
  color: inherit;
}
.entry:hover,
.entry:focus-visible {
  background: #e8eeda;
  outline-offset: -4px;
}
.subject small {
  display: block;
}
.entry strong {
  color: var(--ink);
  gap: 5px;
}
@media (max-width: 950px) {
  .columns {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
    padding: 18px 16px;
  }
  .titles {
    display: none;
  }
  .subject {
    grid-column: 1/-1;
    grid-row: 2;
    font: 700 17px/1.6 var(--serif);
    color: var(--ink);
  }
  .entry strong {
    font-size: 13px;
  }
  .entry > :nth-child(3n) {
    justify-self: end;
  }
  time {
    font-size: 12px;
    color: var(--muted);
  }
}
</style>
