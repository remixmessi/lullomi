<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { type S, type profiles } from '../../shared/http'
import { allTools, toolLabel, type Options, type Tool } from './permissions'
import { stepsOf, labels, modelNodes } from './workflow'
const props = defineProps<{
  flow?: S['WorkflowDetail']
  agents: S['AgentVersionDetail'][]
  models: Awaited<ReturnType<typeof profiles>>
  count: number
  model: string
}>()
const nodes = computed(() => stepsOf(props.flow?.definition))
const revisions = computed(() => nodes.value.some((n) => ['revise', 'subflow'].includes(n.type)))
const rounds = ref(1),
  fallback = ref(''),
  split = ref(false),
  candidates = ref<string[]>([]),
  overrides = ref<Record<string, string>>({}),
  allowed = ref<Tool[]>([]),
  toolRounds = ref(1)
const eligible = computed(() =>
  nodes.value.filter(
    (n) =>
      modelNodes.includes(n.type) ||
      (n.type === 'custom' && ['review', 'outline'].includes(n.operation || '')),
  ),
)
const available = computed(() =>
  allTools.filter((key) =>
    eligible.value.some((n) =>
      props.agents.find((a) => a.id === n.agent_version_id)?.definition.tools?.includes(key),
    ),
  ),
)
watch(
  () => props.flow?.id,
  () => {
    rounds.value = Math.max(
      1,
      Math.min(
        5,
        nodes.value.reduce((total, n) => total + (n.rounds || 0), 0),
      ),
    )
    allowed.value = []
    overrides.value = {}
    split.value = false
    fallback.value = ''
    candidates.value = []
    toolRounds.value = 1
  },
  { immediate: true },
)
watch(
  () => props.count,
  (count) => {
    candidates.value = candidates.value.slice(0, count)
    if (count === 1) split.value = false
  },
)
const settings = computed<Options>(() => ({
  max_revision_rounds: revisions.value ? rounds.value : 1,
  fallback_profile_id: fallback.value || undefined,
  candidate_profile_ids: split.value
    ? Array.from({ length: props.count }, (_, i) => candidates.value[i] || props.model)
    : [],
  overrides: eligible.value
    .filter((n) => overrides.value[n.id] && !(split.value && n.type === 'write_candidate'))
    .map((n) => ({ node: n.id, model_profile_id: overrides.value[n.id] })),
  allowed_tools: allowed.value,
  max_tool_rounds: allowed.value.length ? toolRounds.value : 0,
}))
defineExpose({ settings })
</script>
<template>
  <label v-if="revisions"
    >本章修订上限<select v-model.number="rounds">
      <option v-for="r in [0, 1, 2, 3, 4, 5]" :key="r" :value="r">{{ r ? r + ' 轮' : '不修订' }}</option>
    </select></label
  >
  <details v-if="models.length > 1 || available.length">
    <summary>本次模型与检索权限</summary>
    <div class="stack panel">
      <template v-if="models.length > 1">
        <label
          >备用模型<select v-model="fallback">
            <option value="">不使用备用</option>
            <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
          </select></label
        >
        <label v-if="count > 1" class="row"><input type="checkbox" v-model="split" />逐稿选择模型</label>
        <template v-if="split"
          ><label v-for="i in count" :key="i"
            >第 {{ i }} 稿模型<select v-model="candidates[i - 1]">
              <option :value="undefined">沿用主笔模型</option>
              <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
            </select></label
          ></template
        >
        <label v-for="n in eligible.filter((n) => !split || n.type !== 'write_candidate')" :key="n.id"
          >{{ labels[n.type] }} · {{ n.id
          }}<select v-model="overrides[n.id]">
            <option :value="undefined">沿用流程设置</option>
            <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
          </select></label
        >
      </template>
      <template v-if="available.length"
        ><h3>本章按需检索</h3>
        <p>仅限本次选定、角色有权读取的资料。检索后可能会继续调用模型。</p>
        <label class="row" v-for="t in available" :key="t"
          ><input type="checkbox" v-model="allowed" :value="t" />{{ toolLabel(t) }}</label
        >
        <label v-if="allowed.length"
          >最多检索轮数<select v-model.number="toolRounds">
            <option v-for="n in 4" :key="n" :value="n">{{ n }} 轮</option>
          </select></label
        ></template
      >
    </div>
  </details>
</template>
