<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { allSources, allTools, tools, sources, toolLabel, type Tool, type Source } from './permissions'
import Exchange from './Exchange.vue'
import Canvas from './Canvas.vue'
import Styles from './Styles.vue'
import ConnectionDetail from './ConnectionDetail.vue'
import { useRoute, useRouter } from 'vue-router'
import { Feather, Blocks, Bot, Sparkles, Workflow, Plus, ShieldCheck, Search } from '@lucide/vue'
import { api, list, useAction, type S } from '../../shared/http'
const sections = [
  ['connections', '模型管理', Blocks],
  ['agents', '智能体', Bot],
  ['skills', '技能中心', Sparkles],
  ['workflows', '工作流', Workflow],
  ['styles', '文风管理', Feather],
] as const
const protocolOptions = [
  ['openai_compatible', 'OpenAI Compatible'],
  ['opencode_go', 'OpenCode Go'],
  ['openai_responses', 'OpenAI Responses'],
  ['anthropic_messages', 'Anthropic Messages'],
  ['google_generative_ai', 'Google Generative AI'],
  ['google_interactions', 'Google Interactions'],
  ['google_vertex', 'Google Vertex AI API key'],
  ['pi_messages', 'Pi Messages'],
] as const
const router = useRouter()
const requested = String(useRoute().query.tab || '')
const tab = ref<string>(sections.some(([key]) => key === requested) ? requested : 'connections'),
  connections = ref<S['ConnectionInfo'][]>([]),
  skills = ref<S['SkillDetail'][]>([]),
  agents = ref<S['AgentVersionDetail'][]>([]),
  flows = ref<S['WorkflowDetail'][]>([]),
  picked = ref(''),
  name = ref(''),
  endpoint = ref(''),
  secret = ref(''),
  model = ref(''),
  protocol = ref('openai_compatible'),
  text = ref(''),
  project = ref(''),
  projects = ref<S['Book'][]>([]),
  sourceKeys = ref<Source[]>([...allSources]),
  granted = ref<Tool[]>([]),
  previous = ref<S['AgentVersionDetail']>(),
  skillIds = ref<string[]>([]),
  profile = ref(''),
  note = ref(''),
  { run, error, busy } = useAction()
const canvas = ref(false),
  source = ref<S['WorkflowDetail']>()
const canvasView = ref<InstanceType<typeof Canvas>>()
const exchangeView = ref<InstanceType<typeof Exchange>>()
function editFlow(row?: S['WorkflowDetail']) {
  source.value = row
  canvas.value = true
}
function closeCanvas() {
  if (canvasView.value?.allowLeave() !== false) canvas.value = false
}
function saved(row: S['WorkflowDetail']) {
  canvas.value = false
  note.value = '已保存第 ' + row.version + ' 版'
  flows.value.push(row)
}
const current = computed(() => connections.value.find((x) => x.id === picked.value))
function stored(row: S['SkillDetail']) {
  if (tab.value === 'skills') skills.value.push(row)
  else flows.value.push(row)
}
async function load() {
  ;[connections.value, skills.value, agents.value, flows.value, projects.value] = await Promise.all([
    api<S['ConnectionInfoPage']>('/connections').then((x) => x.items),
    list<S['SkillDetail']>('/skills'),
    list<S['AgentVersionDetail']>('/agents'),
    list<S['WorkflowDetail']>('/workflows'),
    list<S['Book']>('/projects'),
  ])
  if (picked.value && !current.value) clear()
}
function chooseConnection(id: string) {
  clear()
  picked.value = id
}
const loaded = ref(false),changing=ref(false),query=ref('')
const modelBusy=ref(false),discoveredModels=ref<{id:string;name:string}[]>([]),modelNotice=ref('')
const pricing=ref(false),inputPrice=ref(''),outputPrice=ref(''),currency=ref('')
const filtered=computed(()=>connections.value.filter(c=>[c.name,c.endpoint,...c.profiles.map(p=>p.model_name)].some(v=>v.toLowerCase().includes(query.value.toLowerCase()))))
function resetModelDiscovery(clearName = true) {
  discoveryGeneration++
  modelBusy.value = false
  discoveredModels.value = []
  modelNotice.value = ''
  if (clearName) model.value = ''
}
let discoveryGeneration = 0
async function fetchConnectionModels() {
  const generation = ++discoveryGeneration
  const requested = { endpoint: endpoint.value, protocol: protocol.value, secret: secret.value }
  modelBusy.value = true
  modelNotice.value = ''
  try {
    const result = await api<{items:{id:string;name:string}[]}>('/connections/models', 'POST', {
      ...requested,
    })
    if (generation !== discoveryGeneration || endpoint.value !== requested.endpoint || protocol.value !== requested.protocol || secret.value !== requested.secret) return
    discoveredModels.value = result.items
    model.value = result.items.some((item) => item.id === model.value) ? model.value : ''
    modelNotice.value = result.items.length ? '已读取 ' + result.items.length + ' 个模型' : '服务商未返回可用模型'
  } catch (e) {
    if (generation !== discoveryGeneration) return
    discoveredModels.value = []
    modelNotice.value = e instanceof Error ? e.message : '读取模型列表失败，可手动填写模型名称'
  } finally {
    if (generation === discoveryGeneration) modelBusy.value = false
  }
}
function clear(k = tab.value) {
  if (tab.value === 'skills' && exchangeView.value?.allowLeave() === false) return
  if (tab.value !== k) void router.replace({ query: { tab: k } })
  if (tab.value !== k) query.value=''
  pricing.value = false
  resetModelDiscovery()
  inputPrice.value = outputPrice.value = currency.value = ''
  tab.value = k
  picked.value =
    name.value =
    endpoint.value =
    secret.value =
    model.value =
    text.value =
    profile.value =
    note.value =
    error.value =
      ''
  protocol.value = 'openai_compatible'
  skillIds.value = []
  sourceKeys.value = [...allSources]
  granted.value = []
  project.value = ''
  previous.value = undefined
}
function editAgent(row: S['AgentVersionDetail']) {
  clear()
  previous.value = agents.value
    .filter((a) => a.definition_id === row.definition_id)
    .sort((a, b) => b.version - a.version)[0]
  project.value = row.project_id || ''
  name.value = row.title
  text.value = row.definition.prompt
  profile.value = row.definition.model_profile_id || ''
  skillIds.value = [...(row.definition.skill_ids || [])]
  sourceKeys.value = [...(row.definition.context_sources ?? allSources)]
  granted.value = [...(row.definition.tools || [])]
  note.value = '基于第 ' + row.version + ' 版编辑，保存后将追加新版本。'
}
const availableSkills = computed(() =>
  skills.value.filter((s) => !s.project_id || s.project_id === project.value),
)
const availableTools = computed(() => allTools.filter((t) => sourceKeys.value.includes(tools[t])))
function pruneTools() {
  granted.value = granted.value.filter((t) => availableTools.value.includes(t))
}
function pruneSkills() {
  skillIds.value = skillIds.value.filter((id) => availableSkills.value.some((s) => s.id === id))
}
onMounted(() =>
  run(async () => {
    await load()
    loaded.value = true
    if (tab.value === 'connections') picked.value = connections.value[0]?.id ?? ''
  }),
)
function save() {
  run(async () => {
    if (tab.value === 'connections') {
      const created = await api<S['ConnectionCreated']>('/connections', 'POST', {
        name: name.value,
        model_name: model.value,
        endpoint: endpoint.value,
        secret: secret.value,
        protocol: protocol.value,
        ...(pricing.value ? {input_price:inputPrice.value,output_price:outputPrice.value,currency:currency.value.toUpperCase()} : {}),
      })
      clear()
      query.value=''
      picked.value = created.id
    } else {
      if (
        profile.value &&
        !connections.value.some((c) => c.profiles.some((m) => m.id === profile.value))
      )
        throw Error('原模型不可用，请重新选择角色模型。')
      if (skillIds.value.some((id) => !availableSkills.value.some((s) => s.id === id)))
        throw Error('原技能版本不可用，请重新选择技能。')
      await api('/agents' + (previous.value ? '/' + previous.value.id + '/versions' : ''), 'POST', {
        project_id: project.value || null,
        title: name.value,
        definition: {
          prompt: text.value,
          model_profile_id: profile.value || undefined,
          skill_ids: skillIds.value,
          tools: granted.value.filter((t) => availableTools.value.includes(t)),
          context_sources: sourceKeys.value,
        },
      })
      clear()
    }
    await load()
    note.value = '已保存'
  })
}
</script>
<template>
  <Canvas
    v-if="canvas"
    :source="source"
    :flows="flows"
    :agents="agents"
    :connections="connections"
    ref="canvasView"
    @close="closeCanvas"
    @saved="saved"
  />
  <main v-else class="workspace">
    <aside class="rail stack">
      <h2>AI 工具</h2>
      <div>
        <button
          v-for="[k, v, icon] in sections"
          :key="k"
          class="item"
          :class="{ chosen: tab === k }"
          :disabled="busy||changing"
          @click="clear(k)"
        >
          <component :is="icon" />{{ v }}
        </button>
      </div>
      <RouterLink to="/account" class="item">个人设置</RouterLink>
    </aside>
    <section class="stack">
      <p v-if="!loaded" :role="error ? 'alert' : 'status'">{{ error || '正在加载个人资源…' }}</p>
      <Exchange
        v-else-if="tab === 'skills' || tab === 'workflows'"
        ref="exchangeView"
        :key="tab"
        :kind="tab"
        :agents="agents"
        :connections="connections"
        :rows="tab === 'skills' ? skills : flows"
        :note="note"
        @edit="editFlow"
        @saved="stored"
      /><template v-else
        ><header class="row between">
          <h1>{{ sections.find((s) => s[0] === tab)?.[1] }}</h1>
          <button v-if="tab === 'connections'" class="primary" :disabled="busy||changing" @click="clear()"><Plus />添加连接</button
          ><button v-if="tab === 'agents'" class="primary" @click="clear()"><Plus />新建智能体</button>
        </header>
        <Styles v-if="tab === 'styles'" /><template v-else
          ><div class="tabs">
            <span class="active">{{ tab === 'connections' ? '模型连接' : '个人版本' }}</span>
          </div>
          <div class="grid side">
            <div class="card stack">
              <h3>{{ tab === 'connections' ? '连接' : '已创建' }}</h3>
              <template v-if="tab === 'connections'">
                <label class="row" v-if="connections.length"><Search/><input aria-label="搜索连接" type="search" placeholder="搜索连接" v-model.trim="query"/></label>
                <button :disabled="busy||changing"
                  class="item"
                  :class="{ chosen: c.id === picked }"
                  v-for="c in filtered"
                  :key="c.id"
                  @click="chooseConnection(c.id)"
                >
                  <Blocks />
                  <div>
                    {{ c.name }}
                    <p>{{ c.profiles.map((p) => p.model_name).join('、') || '尚未添加模型' }}</p>
                  </div>
                </button>
                <p v-if="!connections.length">还没有模型连接。</p><p v-else-if="!filtered.length">没有匹配的连接。</p></template
              >
              <template v-else
                ><details v-for="r in agents" :key="r.id">
                  <summary>{{ r.title }} · v{{ r.version }}</summary>
                  <p class="prose">{{ r.definition.prompt }}</p>
                  <p>
                    资料 ·
                    {{
                      (r.definition.context_sources ?? allSources).map((s) => sources[s]).join('、') ||
                      '不附加'
                    }}
                  </p>
                  <p>工具 · {{ r.definition.tools?.map(toolLabel).join('、') || '关闭' }}</p>
                  <button @click="editAgent(r)" class="outline">编辑此版本</button>
                </details>
                <p v-if="!agents.length">暂无个人版本。</p></template
              >
            </div>
            <ConnectionDetail v-if="tab==='connections' && current" :key="current.id" :row="current" :refresh="load" @busy="changing=$event" @change="note=error=''">
              <p class="error" role="alert" v-if="error">{{error}}</p><p role="status" v-if="note">{{note}}</p>
            </ConnectionDetail>
            <form v-else class="card stack" @submit.prevent="save">
              <label>显示名称<input v-model.trim="name" required maxlength="100" /></label>
                <template v-if="tab === 'connections'"
                  ><label
                    >服务地址<input
                      v-model.trim="endpoint"
                      @input="resetModelDiscovery()"
                      required
                      type="url"
                      placeholder="https://example.org/v1"
                  /></label>
                  <label
                    >个人密钥<input
                        type="password"
                        v-model="secret"
                        @input="resetModelDiscovery()"
                        autocomplete="new-password"
                        placeholder="按服务要求填写" /></label
                  >
                  <label
                    >接口协议<select v-model="protocol" @change="resetModelDiscovery()">
                      <option v-for="[value, label] in protocolOptions" :key="value" :value="value">
                        {{ label }}
                      </option>
                    </select></label>
                  <p>协议决定请求路径、认证头和流式事件格式。内网地址须由部署者核准。</p>
                  <div class="panel stack">
                    <h3>选择模型</h3>
                    <p>先读取服务商模型目录，再选择要添加的模型。没有目录接口时可以手动填写模型名称。</p>
                    <div class="row wrap">
                      <button type="button" class="outline" :disabled="busy || modelBusy || !endpoint || !secret" @click="fetchConnectionModels">
                        {{ modelBusy ? '正在读取…' : '拉取模型列表' }}
                      </button>
                      <select v-if="discoveredModels.length" v-model="model" aria-label="选择模型">
                        <option value="">从目录选择模型</option>
                        <option v-for="item in discoveredModels" :key="item.id" :value="item.id">{{ item.name }} · {{ item.id }}</option>
                      </select>
                    </div>
                    <label>模型名称<input v-model.trim="model" required maxlength="200" placeholder="选择目录模型或手动填写" /></label>
                    <p role="status" v-if="modelNotice">{{ modelNotice }}</p>
                    <div class="row wrap between"><h3>费用统计</h3><button type="button" :aria-expanded="pricing" @click="pricing=!pricing"><Plus v-if="!pricing"/>{{pricing?'不填单价':'选填单价'}}</button></div>
                    <div v-if="pricing" class="stack">
                      <small>每百万 Token 计价，支持 10 位小数。</small>
                      <div class="grid">
                        <label>输入单价<input inputmode="decimal" pattern="[0-9]{1,14}([.][0-9]{1,10})?" v-model.trim="inputPrice" required /></label>
                        <label>输出单价<input inputmode="decimal" pattern="[0-9]{1,14}([.][0-9]{1,10})?" v-model.trim="outputPrice" required /></label>
                      </div>
                      <label>币种<input v-model.trim="currency" required maxlength="3" pattern="[A-Za-z]{3}" placeholder="CNY 或 USD" /></label>
                    </div>
                  </div>
                  <div class="panel row">
                    <ShieldCheck />保存即授权此连接使用该地址，书稿外发按作品单独确认。
                  </div></template
                >
                <template v-else
                  ><label>角色提示词<textarea v-model="text" rows="8" required /></label
                  ><template v-if="tab === 'agents'"
                    ><label
                      >适用范围<select v-model="project" :disabled="!!previous" @change="pruneSkills">
                        <option value="">个人 · 所有作品</option>
                        <option v-for="b in projects" :key="b.id" :value="b.id">{{ b.title }}</option>
                      </select></label
                    >
                    <label
                      >角色模型<select v-model="profile">
                        <option value="">沿用任务模型</option>
                        <option
                          v-for="p in connections.flatMap((c) => c.profiles)"
                          :key="p.id"
                          :value="p.id"
                        >
                          {{ p.model_name }}
                        </option>
                      </select></label
                    ><label class="row" v-for="skill in availableSkills" :key="skill.id"
                      ><input v-model="skillIds" type="checkbox" :value="skill.id" />绑定技能 ·
                      {{ skill.title }} · v{{ skill.version }}</label
                    >
                    <button
                      v-if="skillIds.some((id) => !availableSkills.some((s) => s.id === id))"
                      type="button"
                      @click="pruneSkills"
                    >
                      移除失效技能
                    </button>
                    <h3>可读资料</h3>
                    <p>只在本章已授权的资料中取用。正文和写作要求仍会发送。</p>
                    <div class="row wrap">
                      <label v-for="s in allSources" :key="s" class="row"
                        ><input type="checkbox" v-model="sourceKeys" :value="s" @change="pruneTools" />{{
                          sources[s]
                        }}</label
                      >
                    </div>
                    <h3>按需检索</h3>
                    <p>勾选后，仍需在写作台单独授权本次调用。</p>
                    <div class="row wrap">
                      <label v-for="t in allTools" :key="t" class="row"
                        ><input
                          type="checkbox"
                          v-model="granted"
                          :value="t"
                          :disabled="!availableTools.includes(t)"
                        />{{ toolLabel(t) }}</label
                      >
                    </div></template
                  ></template
                >
                <button class="primary right" :disabled="busy">
                  {{ tab === 'connections' ? '保存连接' : previous ? '保存新版本' : '创建版本' }}
                </button>
              <p class="error" role="alert" v-if="error">{{ error }}</p>
              <p role="status" v-if="note">{{ note }}</p>
            </form>
          </div></template
        ></template
      >
    </section>
  </main>
</template>
