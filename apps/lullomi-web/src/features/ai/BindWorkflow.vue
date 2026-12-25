<script setup lang="ts">
import { ref, computed } from 'vue'
import { modelTitle, api, useAction, type S } from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import PackagePreview from './PackagePreview.vue'
import { nodesOf, bindings, type Recipe } from './packages'
import { labels } from './workflow'
const props = defineProps<{
  source: Recipe
  flows: Recipe[]
  agents: S['AgentVersionDetail'][]
  connections: S['ConnectionInfo'][]
}>()
const emit = defineEmits<{ close: []; saved: [Recipe] }>()
const { run, busy, error } = useAction(),
  values = ref<Record<string, string>>({})
const fields = computed(() =>
  nodesOf(props.source.definition).flatMap((node, i) =>
    (node.bindings ?? []).map((key) => ({ node, key, id: i + '_' + key })),
  ),
)
function submit() {
  run(async () => {
    const entries = new Map<string, Record<string, unknown>>()
    for (const { node, key, id } of fields.value) {
      let raw: unknown = values.value[id]
      if (key === 'equals') {
        try {
          raw = JSON.parse(values.value[id])
        } catch {
          raw = values.value[id]
        }
        if (!['string', 'number', 'boolean'].includes(typeof raw))
          throw Error('条件值请填写文字、数字或布尔值。')
      }
      entries.set(node.id, { ...entries.get(node.id), [key]: raw })
    }
    emit(
      'saved',
      await api<S['WorkflowBinding']>('/workflows/' + props.source.id + '/bind', 'POST', {
        bindings: Object.fromEntries(entries),
      }),
    )
  })
}
</script>
<template>
  <Modal title="绑定个人工作流" wide @close="!busy && emit('close')"
    ><div class="grid">
      <PackagePreview :data="source" />
      <form class="stack" @submit.prevent="submit">
        <h3>个人配置</h3>
        <p>确认后保存为新版本。私有提示词需在画布中补充，生成时仍需单章授权。</p>
        <label v-for="{ node, key, id } in fields" :key="id"
          >{{ labels[node.type] }} · {{ node.id }} · {{ bindings[key] }}
          <input
            v-if="key === 'equals'"
            required
            v-model="values[id]"
            placeholder="文字、数字或 true / false"
          />
          <select v-else v-model="values[id]" required>
            <option value="" disabled>请选择</option>
            <template v-if="key === 'agent_version_id'"
              ><option v-for="r in agents.filter((a) => !a.project_id)" :key="r.id" :value="r.id">
                {{ r.title }} · v{{ r.version }}
              </option></template
            >
            <template v-else-if="key === 'model_profile_id'"
              ><optgroup v-for="c in connections" :key="c.id" :label="c.name">
                <option v-for="p in c.profiles" :key="p.id" :value="p.id">{{ modelTitle(p) }}</option>
              </optgroup></template
            >
            <template v-else
              ><option
                v-for="r in flows.filter((f) => !f.project_id && !f.definition.requires_binding)"
                :key="r.id"
                :value="r.id"
              >
                {{ r.title }} · v{{ r.version }}
              </option></template
            >
          </select></label
        >
        <p class="panel">
          {{
            fields.length
              ? '选项为空时，请先创建对应的个人资源，再回到我的工作流继续绑定。'
              : '此模板没有专属依赖，将沿用本次写作选择的模型。'
          }}
        </p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="primary" :disabled="busy">确认绑定并保存</button>
      </form>
    </div></Modal
  >
</template>
