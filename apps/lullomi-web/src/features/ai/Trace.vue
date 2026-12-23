<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { History } from '@lucide/vue'
import { taskLabels, type S } from '../../shared/http'
import { labels, stepsOf } from './workflow'
const props = defineProps<{
  task: S['TaskDetail']
  rows: S['TraceEntry'][]
  flow?: S['WorkflowDetail']
}>()
const selected = ref('')
watch(
  () => props.task.id,
  () => (selected.value = ''),
)
const current = computed(() => props.rows.find((r) => r.id === selected.value) || props.rows.at(-1))
const steps = computed(() => stepsOf(props.flow?.definition))
const key = (row: S['TraceEntry']) => row.node_path.replace(/^flow[/]/, '')
function label(row: S['TraceEntry']) {
  const id = key(row),
    node = steps.value.find((n) => n.id === id)
  return node ? labels[node.type] + ' · ' + id : id
}
const status = (s: string) => (s === 'skipped' ? '已跳过' : taskLabels[s] || s)
const mapping = computed(
  () => steps.value.find((n) => current.value && n.id === key(current.value))?.inputs,
)
const date = (value: string) => new Date(value).toLocaleString()
</script>
<template>
  <div class="stack">
    <p class="row">
      <History />只读回看，不会调用模型。{{ flow ? flow.title + ' · v' + flow.version : '' }}
    </p>
    <div class="grid" v-if="current">
      <section class="stack">
        <h3>运行轨迹</h3>
        <div class="runs">
          <button
            v-for="r in rows"
            :key="r.id"
            class="item between"
            :class="{ chosen: r.id === current.id }"
            @click="selected = r.id"
          >
            <span
              >{{ label(r) }}<small>第 {{ r.generation }} 次执行 · 尝试 {{ r.attempt }}</small></span
            ><small>{{ status(r.status) }}</small>
          </button>
        </div>
      </section>
      <section class="stack panel">
        <h3>{{ label(current) }}</h3>
        <p>{{ status(current.status) }} · 第 {{ current.round_no }} 轮</p>
        <p>创建于 {{ date(current.created_at) }}<br />更新于 {{ date(current.updated_at) }}</p>
        <template v-if="mapping && Object.keys(mapping).length"
          ><strong>版本输入映射</strong>
          <p v-for="(from, to) in mapping" :key="to">{{ to }} ← {{ from }}</p></template
        >
        <p v-if="current.status === 'uncertain'">外部请求结果尚未确定，请先核对服务商记录。</p>
      </section>
    </div>
    <p v-else>暂无节点执行记录。</p>
    <section v-if="task.debug_output" class="panel stack">
      <h3>调试输出</h3>
      <article class="prose">{{ task.debug_output }}</article>
    </section>
    <template v-if="Object.keys(task.outputs).length"
      ><h3>任务当前输出</h3>
      <small>仅展示本次任务仍然保留的结果，早前尝试的输出不在此列。</small>
      <details v-for="(out, id) in task.outputs" :key="id">
        <summary>{{ id }} · 当前输出</summary>
        <article v-if="typeof out === 'string'" class="prose">{{ out }}</article>
        <pre v-else>{{ out === null ? '无输出' : JSON.stringify(out, null, 2) }}</pre>
      </details></template
    >
  </div>
</template>
<style scoped>
.grid {
  align-items: start;
}
.runs {
  max-height: 320px;
  overflow: auto;
}
.item {
  width: 100%;
  overflow-wrap: anywhere;
}
.item small {
  display: block;
}
.item > small {
  flex-shrink: 0;
}
pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
