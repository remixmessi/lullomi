<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Play, ShieldCheck } from '@lucide/vue'
import { modelTitle, api, branch, useAction, taskLabels, type S, type Book } from '../../shared/http'
import { useTask } from '../story/useTask'
import { nodesOf, type Recipe, type ExchangeNode } from './packages'
import { labels, modelNodes } from './workflow'
const props = defineProps<{ row: Recipe; books: Book[]; connections: S['ConnectionInfo'][] }>()
const nodes = nodesOf(props.row.definition),
  path = '/workflows/' + props.row.id
const id = ref(nodes[0]?.id || ''),
  description = ref<S['NodePreview']>(),
  values = ref<Record<string, string>>({}),
  kinds = ref<Record<string, string>>({})
const node = computed(() => description.value?.node as ExchangeNode | undefined)
const type = computed(() =>
  node.value?.type === 'custom' ? node.value.operation || '' : node.value?.type || '',
)
const control = computed(() => ['condition', 'author_confirm', 'author_review'].includes(type.value))
const fields = computed(() => {
  const n = node.value
  if (!n) return []
  if (!control.value) return Object.keys(n.inputs || {})
  return [
    ...new Set([
      ...Object.values(n.inputs || {}),
      ...(n.when ? [n.when] : []),
      ...(n.source ? [n.source] : []),
    ]),
  ]
})
const { run, error, busy } = useAction(),
  book = ref(props.row.project_id || ''),
  model = ref(''),
  sample = ref(''),
  simulation = ref<S['ControlPreview']>()
const target = computed(() => props.books.find((b) => b.id === book.value))
const { task, monitor, reset, failure } = useTask(
  () => branch(target.value!),
  async () => () => {},
)
const running = computed(() => busy.value || ['queued', 'running'].includes(task.value?.status || ''))
const status = computed(() =>
  simulation.value?.state === 'skipped'
    ? '条件未满足，跳过节点'
    : simulation.value?.state === 'awaiting_confirmation'
      ? '等待作者确认'
      : simulation.value?.matched
        ? '条件匹配'
        : '条件不匹配',
)
watch(
  id,
  (key) =>
    run(async () => {
      reset()
      simulation.value = undefined
      description.value = undefined
      sample.value = model.value = ''
      description.value = await api<S['NodePreview']>(path + '/debug?node_id=' + encodeURIComponent(key))
      values.value = Object.fromEntries(fields.value.map((name) => [name, '']))
      kinds.value = Object.fromEntries(
        fields.value.map((name) => [name, node.value?.when === name ? 'boolean' : 'text']),
      )
    }),
  { immediate: true },
)
function parse(name: string) {
  const v = values.value[name]
  if (kinds.value[name] === 'boolean') return v === 'true'
  if (kinds.value[name] === 'number') {
    if (!v.trim() || !Number.isFinite(Number(v))) throw Error('请输入有效数字')
    return Number(v)
  }
  return v
}
function test() {
  run(async () => {
    const variables = Object.fromEntries(fields.value.map((k) => [k, parse(k)]))
    simulation.value = undefined
    reset()
    if (control.value) {
      simulation.value = await api<S['ControlPreview']>(path + '/simulate', 'POST', {
        node_id: id.value,
        prior: variables,
      })
      return
    }
    const b = target.value
    if (!b || !model.value || !modelNodes.includes(type.value)) return
    const result = await api<S['SampleTask']>(path + '/debug', 'POST', {
      project_id: b.id,
      branch_id: b.main_branch_id,
      node_id: id.value,
      model_profile_id: model.value,
      sample: sample.value,
      variables,
    })
    await monitor(result.task_id)
  })
}
</script>
<template>
  <div class="stack">
    <p>{{ row.title }} · 已保存的第 {{ row.version }} 版</p>
    <label
      >调试节点<select :disabled="running" v-model="id">
        <option v-for="n in nodes" :key="n.id" :value="n.id">{{ labels[n.type] }} · {{ n.id }}</option>
      </select></label
    >
    <p v-if="error || failure" role="alert" class="error">{{ error || failure }}</p>
    <div v-if="node && description" class="grid">
      <form class="stack" @submit.prevent="test">
        <h3>测试输入</h3>
        <p>上游节点 · {{ description.inputs.join('、') || '无' }}</p>
        <p v-for="(from, to) in node.inputs" :key="to">{{ to }} ← {{ from }}</p>
        <details v-if="node.type === 'condition' || node.when || node.type === 'revise'">
          <summary>查看节点规则</summary>
          <pre>{{ JSON.stringify(node, null, 2) }}</pre>
        </details>
        <template v-if="control || modelNodes.includes(type)">
          <div v-for="name in fields" :key="name" class="stack">
            <label v-if="control && name !== node.when"
              >{{ name }} 的类型<select
                v-model="kinds[name]"
                @change="values[name] = ''"
                :disabled="running"
              >
                <option value="text">文本</option>
                <option value="number">数字</option>
                <option value="boolean">布尔值</option>
              </select></label
            >
            <label
              >样例 · {{ name
              }}<select
                v-if="kinds[name] === 'boolean'"
                v-model="values[name]"
                required
                :disabled="running"
              >
                <option disabled value="">选择结果</option>
                <option value="true">真</option>
                <option value="false">假</option></select
              ><textarea
                v-else
                required
                rows="2"
                maxlength="20000"
                v-model="values[name]"
                :readonly="running"
              />
            </label>
          </div>
          <template v-if="control"
            ><p>只模拟判断，不会批准实际任务，也不会调用模型。</p>
            <button class="primary right" :disabled="running"><Play />模拟节点</button></template
          >
          <template v-else>
            <label
              >测试样例<textarea
                required
                rows="4"
                maxlength="20000"
                v-model="sample"
                :readonly="running"
              />
            </label>
            <label
              >授权作品<select v-model="book" :disabled="!!row.project_id || running" required>
                <option disabled value="">选择已授权作品</option>
                <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
              </select></label
            >
            <label
              >测试模型<select required v-model="model" :disabled="running">
                <option disabled value="">选择模型</option>
                <optgroup v-for="c in connections" :key="c.id" :label="c.name">
                  <option v-for="m in c.profiles" :key="m.id" :value="m.id">{{ modelTitle(m) }}</option>
                </optgroup>
              </select></label
            >
            <p>发送样例、变量和已保存的节点提示词及绑定技能，按实际调用统计。</p>
            <button class="primary right" :disabled="running || !model || !target || !sample.trim()">
              <Play />运行调试
            </button>
          </template></template
        >
        <p v-else>此节点只显示输入映射。请在相应流程中查看执行记录。</p>
      </form>
      <section class="stack panel">
        <h3>最近一次输出</h3>
        <p class="row"><ShieldCheck />调试结果不会写入正文或长期记忆。</p>
        <p v-if="simulation" role="status">{{ status }}</p>
        <template v-else-if="task"
          ><p role="status">{{ taskLabels[task.status] || task.status }}</p>
          <article class="prose" v-if="task.debug_output">{{ task.debug_output }}</article>
          <small>{{ new Date(task.updated_at).toLocaleString() }}</small></template
        >
        <p v-else>{{ running ? '正在提交…' : '本次尚未运行' }}</p>
      </section>
    </div>
  </div>
</template>
<style scoped>
.grid {
  align-items: start;
}
.panel {
  min-height: 200px;
  overflow-wrap: anywhere;
}
pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
