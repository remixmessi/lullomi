<script setup lang="ts">
import { ref, watch } from 'vue'
import { modelTitle, api, useAction, type S } from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import { roleIcon, rolePurpose } from './agentManagement'
import { sources, type Source } from './permissions'
const props = defineProps<{
  roles: S['RoleTemplate'][]
  loadError: string
  loading: boolean
  allowLeave: () => boolean
  projects: S['Book'][]
  connections: S['ConnectionInfo'][]
  skills: S['SkillDetail'][]
  reload: () => Promise<void>
}>()
const emit = defineEmits<{
  retry: []
  close: []
  apply: [role: S['RoleTemplate']]
  installed: [flowId: string]
}>()
const { run, busy, error } = useAction()
const team = ref(false),
  title = ref('单章协作'),
  project = ref('')
const bindings = ref<Record<string, { skill_ids: string[]; model_profile_id?: string }>>({})
let signature = '',
  key = ''
watch(
  () => props.roles,
  (rows) => {
    for (const r of rows) bindings.value[r.key] ??= { skill_ids: [] }
  },
  { immediate: true },
)
function install() {
  if (!props.allowLeave()) return
  run(async () => {
    const payload = {
      title: title.value,
      project_id: project.value || null,
      bindings: bindings.value,
    }
    if (signature !== JSON.stringify(payload)) {
      signature = JSON.stringify(payload)
      key = crypto.randomUUID()
    }
    const result = await api<S['TeamReceipt']>('/agents/teams', 'POST', payload, undefined, key)
    await props.reload()
    emit('installed', result.workflow_version_id)
  })
}
</script>
<template>
  <Modal wide title="角色模板与套件" @close="!busy && emit('close')">
    <div class="stack">
      <p v-if="loading" role="status">正在读取模板…</p>
      <p v-if="loadError" class="error" role="alert">
        {{ loadError }} <button @click="emit('retry')">重试</button>
      </p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <template v-if="!team"
        ><p>选用单个模板后，可以编辑提示词、模型和技能再保存。</p>
        <div class="grid">
          <section class="stack panel" v-for="r in roles" :key="r.key">
            <div class="row">
              <span class="spot"><component :is="roleIcon(r.key)" aria-hidden="true" /></span>
              <h3>{{ r.title }}</h3>
              <small class="right">{{ rolePurpose(r.key) }}</small>
            </div>
            <p>{{ r.prompt.split('。')[1] }}。</p>
            <details>
              <summary>查看配置</summary>
              <p>{{ r.prompt }}</p>
              <p>
                资料 ·
                {{
                  r.context_sources.map((k) => sources[k as Source]).join('、')
                }}。检索关闭，沿用任务模型。
              </p>
            </details>
            <button class="outline" @click="emit('apply', r)">使用{{ r.title }}</button>
          </section>
        </div>
        <button class="primary" :disabled="!roles.length" @click="team = true">
          创建四人套件
        </button></template
      >
      <form v-else @submit.prevent="install">
        <fieldset :disabled="busy" class="stack">
          <p>
            星衍策划，作者确认章纲，执笔生成候选，明鉴和清辞并行审稿，最后由作者终审。保存会创建四个独立智能体和一条工作流，不会启动写作。
          </p>
          <div class="grid">
            <label>套件名称<input required maxlength="130" v-model.trim="title" /></label
            ><label
              >适用范围<select
                v-model="project"
                @change="Object.values(bindings).forEach((b) => (b.skill_ids = []))"
              >
                <option value="">个人通用</option>
                <option v-for="b in projects" :key="b.id" :value="b.id">{{ b.title }}</option>
              </select></label
            >
          </div>
          <div class="grid">
            <div v-for="r in roles" :key="r.key" class="stack panel">
              <label
                >{{ r.title }}模型<select v-model="bindings[r.key].model_profile_id">
                  <option :value="undefined">沿用任务模型</option>
                  <optgroup v-for="c in connections" :key="c.id" :label="c.name">
                    <option v-for="p in c.profiles" :key="p.id" :value="p.id">
                      {{ modelTitle(p) }}
                    </option>
                  </optgroup>
                </select></label
              >
              <details>
                <summary>配置与技能 · 已选 {{ bindings[r.key].skill_ids.length }}</summary>
                <p>{{ r.prompt }}</p>
                <p>本章已授权资料 · 检索关闭</p>
                <label
                  class="row"
                  v-for="s in skills.filter((s) => !s.project_id || s.project_id === project)"
                  :key="s.id"
                  ><input type="checkbox" v-model="bindings[r.key].skill_ids" :value="s.id" />{{
                    s.title
                  }}
                  · v{{ s.version }}</label
                >
              </details>
            </div>
          </div>
          <div class="row wrap">
            <button type="button" @click="team = false">返回模板</button
            ><button class="primary" :disabled="!title">保存套件并查看流程</button>
          </div>
        </fieldset>
      </form>
    </div></Modal
  >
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
section.panel {
  gap: 12px;
}
section.panel .outline {
  margin-top: auto;
}
details[open] p {
  margin-top: 8px;
}
fieldset {
  margin: 0;
}
select {
  max-width: 100%;
}
@media (max-width: 680px) {
  .grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
  }
}
</style>
