<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { api, list, taskLabels, type S, useAction } from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import Trace from './Trace.vue'
import { origins } from './agentManagement'
import { sources, toolLabel, type Source } from './permissions'
const props = defineProps<{
  version: S['AgentVersionDetail']
  detail: S['AgentDetail']
  flows: S['WorkflowDetail'][]
  projects: S['Book'][]
}>()
const { error, busy, run } = useAction()
const target = ref(''),
  instruction = ref('写一个靠岸的动作'),
  draft = ref('雾散了，岸边的灯还亮着。'),
  variables = ref('{}'),
  result = ref<S['AgentSimulation']>()
const options = computed(() =>
  props.detail.flows.filter(
    (r) => r.agent_version === props.version.version && !r.requires_binding,
  ),
)
const inputNames = computed(() =>
  target.value ? options.value[Number(target.value)]?.input_names || [] : [],
)
const trace = ref<{ task: S['TaskDetail']; rows: S['TraceEntry'][]; flow?: S['WorkflowDetail'] }>()
watch([target, instruction, draft, variables], () => {
  result.value = undefined
  error.value = ''
})
function simulate() {
  run(async () => {
    result.value = undefined
    const node = target.value ? options.value[Number(target.value)] : undefined
    let values: unknown
    try {
      values = JSON.parse(variables.value)
    } catch {
      throw Error('请使用 JSON 对象填写变量。')
    }
    result.value = await api('/agents/' + props.version.id + '/simulate', 'POST', {
      instruction: instruction.value,
      draft: draft.value,
      variables: values,
      workflow_version_id: node?.id,
      node_id: node?.node,
    })
  })
}
function inspect(t: S['AgentTaskRef']) {
  run(async () => {
    const path = '/projects/' + t.project_id + '/branches/' + t.branch_id + '/tasks/' + t.id
    const [task, rows] = await Promise.all([
      api<S['TaskDetail']>(path),
      list<S['TraceEntry']>(path + '/trace'),
    ])
    trace.value = { task, rows, flow: props.flows.find((f) => f.id === t.flow_version_id) }
  })
}
const book = (id: string) => props.projects.find((p) => p.id === id)?.title || '作品不可用'
</script>
<template>
  <details
    v-if="detail.state === 'enabled' && !detail.unavailable_versions.includes(version.version)"
  >
    <summary>样本演算 · v{{ version.version }}</summary>
    <form class="stack" @submit.prevent="simulate">
      <p>只渲染样本与技能，不读取章节、不调用模型或检索工具。</p>
      <fieldset :disabled="busy" class="stack">
        <label
          >测试范围<select v-model="target">
            <option value="">当前智能体</option>
            <option v-for="(r, i) in options" :key="r.id + r.node" :value="String(i)">
              {{ r.title }} v{{ r.version }} · {{ r.node }}
            </option>
          </select></label
        >
        <label>样本要求<input required maxlength="10000" v-model="instruction" /></label
        ><label>合成草稿<textarea v-model="draft" maxlength="100000" /></label>
        <p v-if="inputNames.length">请填写这些上游变量 · {{ inputNames.join('、') }}</p>
        <label
          >上游变量（JSON 对象）<textarea v-model="variables" placeholder='{"outline":"夜渡"}' />
        </label>
        <button class="outline">演算输入</button>
      </fieldset>
      <div class="stack panel" v-if="result">
        <h3>模拟输入</h3>
        <p>{{ origins[result.model_source] }} · {{ result.model_label }}</p>
        <p>
          可读资料 ·
          {{ result.context_sources.map((k) => sources[k as Source]).join('、') || '不附加' }}
        </p>
        <p>
          声明的工具 · {{ result.declared_tools.map(toolLabel).join('、') || '无' }} · 本次均关闭
        </p>
        <p>要求 · {{ instruction }}</p>
        <p>草稿 · {{ draft }}</p>
        <div class="prose">{{ result.prompt }}</div>
        <details v-for="(s, i) in result.skills" :key="i">
          <summary>技能 {{ i + 1 }}</summary>
          <div class="prose scroll">{{ s }}</div>
        </details>
      </div>
    </form>
  </details>
  <details>
    <summary>运行活动 · 全部版本共 {{ detail.tasks.length }} 项</summary>
    <p v-if="!detail.tasks.length">暂无相关任务。</p>
    <div v-for="t in detail.tasks" :key="t.id" class="row between wrap rule">
      <div>
        {{ book(t.project_id) }} · {{ t.kind === 'debug' ? '节点调试' : '单章写作' }} · v{{
          t.agent_versions.join('、v')
        }}
        <p>
          {{ taskLabels[t.status] || t.status }} · {{ new Date(t.updated_at).toLocaleString() }}
        </p>
        <small v-if="t.queue_reason">{{ t.queue_reason }}</small>
      </div>
      <button class="outline" :disabled="busy" @click="inspect(t)">查看轨迹</button>
    </div>
  </details>
  <p role="alert" v-if="error" class="error">{{ error }}</p>
  <Modal v-if="trace" wide title="运行记录" @close="trace = undefined"
    ><Trace v-bind="trace"
  /></Modal>
</template>
<style scoped>
fieldset {
  border: 0;
  min-width: 0;
  padding: 0;
}
summary {
  cursor: pointer;
}
select,
textarea,
input {
  min-width: 0;
  max-width: 100%;
}
form {
  margin-top: 12px;
  min-width: 0;
}
.prose {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
