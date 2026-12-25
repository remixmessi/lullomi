<script setup lang="ts">
import { computed, ref, onMounted, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import {
  Plus,
  Search,
  LayoutGrid,
  Check,
  RefreshCw,
  Bot,
  Feather,
  Pencil,
  ArrowUpRight,
  ChevronRight,
  Copy,
  Archive,
  Pause,
  Play,
  RotateCcw,
  Trash2,
  ArrowLeft,
  CircleCheck,
} from '@lucide/vue'
import AgentTemplates from './AgentTemplates.vue'
import AgentActivity from './AgentActivity.vue'
import Modal from '../../shared/Modal.vue'
import { modelTitle, api, list, useAction, taskLabels, message, Problem, type S } from '../../shared/http'
import {
  allSources,
  allTools,
  sources,
  tools,
  toolLabel,
  type Source,
  type Tool,
} from './permissions'
import { differences, roleIcon, rolePurpose } from './agentManagement'
type Version = S['AgentVersionDetail']
type Entry = S['AgentCatalogEntry']
const emit = defineEmits<{ flow: [id: string]; skills: [] }>()
const props = defineProps<{
  flows: S['WorkflowDetail'][]
  projects: S['Book'][]
  connections: S['ConnectionInfo'][]
  skills: S['SkillDetail'][]
  reload: () => Promise<void>
}>()
const templates = ref(false)
const roles = ref<S['RoleTemplate'][]>([]),
  loadingRoles = ref(false),
  roleError = ref(''),
  presetKey = ref('')
async function loadRoles() {
  if (loadingRoles.value) return
  loadingRoles.value = true
  roleError.value = ''
  try {
    roles.value = (await api<S['RoleTemplates']>('/agents/templates')).items
  } catch (e) {
    roleError.value = message(e)
  } finally {
    loadingRoles.value = false
  }
}
function chooseTemplate(role: S['RoleTemplate']) {
  if (!allowLeave()) return
  templates.value = false
  edit()
  presetKey.value = role.key
  name.value = role.title
  text.value = role.prompt
  sourceKeys.value = [...role.context_sources] as Source[]
  original = signature.value
}
function showTeam(id: string) {
  editing.value = false
  templates.value = false
  emit('flow', id)
}
const router = useRouter()
const route = useRoute()
const inTrash = computed(() => route.query.agentView === 'trash')
async function setTrash(value: boolean) {
  if (inTrash.value !== value) {
    await router.replace({
      query: { ...route.query, tab: 'agents', agentView: value ? 'trash' : undefined },
    })
  }
}
function switchDirectory() {
  if (!allowLeave()) return
  run(async () => {
    await setTrash(!inTrash.value)
    clearSelection()
    resetFilters()
    await refresh()
  })
}
function resetFilters(state = 'visible') {
  query.value = scope.value = ''
  filter.value = state
}
function clearFilters() {
  resetFilters('all')
  if (!entry.value && filtered.value.length) run(() => open(filtered.value[0].definition_id))
}
async function reloadAll() {
  await refresh(selected.value)
  await props.reload()
  if (!roles.value.length) await loadRoles()
}
const root = '/agents/catalog'
const { busy, error, run } = useAction()
const catalog = ref<Entry[]>([]),
  detail = ref<S['AgentDetail']>(),
  selected = ref(''),
  version = ref(''),
  compare = ref('')
const current = computed(() => detail.value?.versions.find((r) => r.id === version.value))
const other = computed(() => detail.value?.versions.find((r) => r.id === compare.value))
const trashCount = computed(() => catalog.value.filter((r) => r.state === 'deleted').length)
const directory = computed(() =>
  catalog.value.filter((r) => (r.state === 'deleted') === inTrash.value),
)
const entry = computed(() => filtered.value.find((r) => r.definition_id === selected.value))
const scope = ref(''),
  query = ref(''),
  note = ref('')
const book = (id: string | null) =>
  id ? props.projects.find((b) => b.id === id)?.title || '作品不可用' : '个人通用'
const states: Record<string, string> = {
  enabled: '启用中',
  disabled: '已停用',
  archived: '已归档',
}
const stateLabel = (state: string) => (state === 'deleted' ? '已回收' : states[state])
const actions: Record<string, string> = {
  copy: '复制',
  archive: '归档',
  disable: '停用',
  enable: '启用',
  restore: '恢复',
  delete: '删除',
  purge: '彻底删除',
}
const actionIcons: Record<string, typeof Copy> = {
  copy: Copy,
  archive: Archive,
  disable: Pause,
  enable: Play,
  restore: RotateCcw,
  delete: Trash2,
  purge: Trash2,
}
const transitions: Record<string, string[]> = {
  enabled: ['copy', 'disable', 'archive', 'delete'],
  disabled: ['copy', 'enable', 'archive', 'delete'],
  archived: ['copy', 'restore', 'delete'],
  deleted: ['restore', 'purge'],
}
const filter = ref('visible'),
  pending = ref(''),
  retain = ref(false),
  confirmed = ref(false),
  copyName = ref(''),
  destination = ref('')
const hasRefs = computed(() => !!(detail.value?.flows.length || detail.value?.tasks.length))
const removing = computed(() => pending.value === 'delete' || pending.value === 'purge')
let actionKey: string
async function handleConflict(e: unknown): Promise<never> {
  if (
    e instanceof Problem &&
    (e.status === 404 || e.code === 'version_conflict' || e.code === 'invalid_transition')
  ) {
    const id = selected.value
    clearSelection()
    await refresh(id)
    throw Error('智能体状态或引用已更新，请重新核对。')
  }
  throw e
}
function previewAction(action: string) {
  run(async () => {
    const before = detail.value!.basis
    const fresh = await api<S['AgentDetail']>(root + '/' + selected.value).catch(handleConflict)
    if (fresh.basis !== before) {
      await refresh(selected.value)
      throw Error('配置或引用已更新，请重新核对。')
    }
    detail.value = fresh
    retain.value = confirmed.value = false
    copyName.value = current.value!.title.slice(0, 153) + ' 副本'
    destination.value = current.value!.project_id || ''
    actionKey = crypto.randomUUID()
    pending.value = action
    note.value = ''
  })
}
function confirmAction() {
  run(async () => {
    const action = pending.value
    const payload = {
      action,
      basis: detail.value!.basis,
      ...(action === 'copy'
        ? {
            title: copyName.value,
            project_id: destination.value || null,
            version_id: current.value!.id,
          }
        : {}),
      ...(removing.value ? { retain_history: retain.value } : {}),
      ...(action === 'purge' ? { confirm_purge: confirmed.value } : {}),
    }
    const result = await api<S['AgentChange']>(
      root + '/' + selected.value + '/actions',
      'POST',
      payload,
      undefined,
      actionKey,
    ).catch(handleConflict)
    clearSelection()
    resetFilters(result.state === 'archived' ? 'archived' : 'visible')
    if (action === 'restore') await setTrash(false)
    if (action === 'delete') {
      const removed = catalog.value.find((r) => r.definition_id === result.definition_id)
      if (removed) removed.state = 'deleted'
    } else if (action === 'purge') {
      catalog.value = catalog.value.filter((r) => r.definition_id !== result.definition_id)
    }
    if ((action === 'delete' || action === 'purge') && !directory.value.length) {
      await setTrash(false)
      if (!directory.value.length) edit()
    }
    await refresh(result.definition_id)
    note.value =
      action === 'delete'
        ? '已删除，可在回收站恢复。'
        : action === 'purge'
          ? '已彻底删除智能体，历史任务与稿件已保留。'
          : '已' + actions[action] + (action === 'restore' ? '，请核对依赖后再启用。' : '')
    await props.reload()
  })
}
const related = computed(() => detail.value?.flows || [])
const filtered = computed(() =>
  directory.value.filter((r) => {
    const match =
      inTrash.value ||
      filter.value === 'all' ||
      (filter.value === 'visible'
        ? ['enabled', 'disabled'].includes(r.state)
        : filter.value === 'issues'
          ? r.issues.length > 0
          : r.state === filter.value)
    return (
      match &&
      (!scope.value || (r.project_id || 'personal') === scope.value) &&
      r.title.toLowerCase().includes(query.value.trim().toLowerCase())
    )
  }),
)
const editing = ref(false),
  base = ref(''),
  name = ref(''),
  text = ref(''),
  project = ref(''),
  profile = ref(''),
  skillIds = ref<string[]>([]),
  sourceKeys = ref<Source[]>([]),
  granted = ref<Tool[]>([])
const availableSkills = computed(() =>
  props.skills.filter((s) => !s.project_id || s.project_id === project.value),
)
const availableTools = computed(() => allTools.filter((t) => sourceKeys.value.includes(tools[t])))
function pruneTools() {
  granted.value = granted.value.filter((t) => availableTools.value.includes(t))
}
function pruneSkills() {
  skillIds.value = skillIds.value.filter((id) => availableSkills.value.some((s) => s.id === id))
}
function describe(r: Version) {
  const d = r.definition
  const c = props.connections.find((c) => c.profiles.some((p) => p.id === d.model_profile_id))
  return {
    名称: r.title,
    提示词: d.prompt,
    模型: !d.model_profile_id
      ? '沿用任务模型'
      : c
        ? c.name + ' · ' + modelTitle(c.profiles.find((p) => p.id === d.model_profile_id)!)
        : '模型已失效',
    技能:
      d.skill_ids
        ?.map((id) => {
          const item = props.skills.find((s) => s.id === id)
          return item ? item.title + ' v' + item.version : '技能已失效'
        })
        .join('、') || '未绑定',
    可读资料: (d.context_sources ?? allSources).map((s) => sources[s]).join('、') || '不附加',
    按需检索: d.tools?.map(toolLabel).join('、') || '关闭',
  }
}
const diff = computed(() =>
  current.value && other.value ? differences(describe(other.value), describe(current.value)) : [],
)
const signature = computed(() =>
  JSON.stringify([
    name.value,
    text.value,
    project.value,
    profile.value,
    skillIds.value,
    sourceKeys.value,
    granted.value,
  ]),
)
let original = ''
function allowLeave() {
  return (
    !busy.value &&
    (!editing.value || original === signature.value || confirm('放弃未保存的智能体修改？'))
  )
}
onBeforeRouteLeave(allowLeave)
defineExpose({ allowLeave })
function edit(row?: Version) {
  presetKey.value = ''
  base.value = row ? detail.value!.versions[0].id : ''
  name.value = row?.title || ''
  text.value = row?.definition.prompt || ''
  profile.value = row?.definition.model_profile_id || ''
  project.value = row?.project_id || ''
  skillIds.value = [...(row?.definition.skill_ids || [])]
  sourceKeys.value = [...(row?.definition.context_sources ?? allSources)]
  granted.value = [...(row?.definition.tools || [])]
  editing.value = true
  original = signature.value
  note.value = error.value = ''
}
function clearSelection() {
  pending.value = selected.value = version.value = compare.value = note.value = ''
  editing.value = false
  detail.value = undefined
}
async function open(id: string, retry = true): Promise<void> {
  let result: S['AgentDetail']
  try {
    result = await api<S['AgentDetail']>(root + '/' + id)
    const row = filtered.value.find((r) => r.definition_id === id)
    if (!row || row.state !== result.state || row.id !== result.versions[0].id) {
      throw new Problem(409, 'version_conflict', '智能体已更新，请刷新。')
    }
  } catch (e) {
    if (e instanceof Problem && (e.status === 404 || e.code === 'version_conflict')) {
      clearSelection()
      if (retry) return refresh(id, false)
    }
    throw e
  }
  selected.value = id
  detail.value = result
  version.value = result.versions[0].id
  compare.value = result.versions[1]?.id || ''
  editing.value = false
  note.value = ''
}
watch(version, (id) => {
  if (id === compare.value)
    compare.value = detail.value?.versions.find((r) => r.id !== id)?.id || ''
})
async function refresh(id?: string, retry = true): Promise<void> {
  const rows = await list<Entry>(root)
  clearSelection()
  catalog.value = rows
  if (inTrash.value && !trashCount.value) {
    await setTrash(false)
    resetFilters()
  }
  if (!directory.value.length) {
    resetFilters()
    edit()
    return
  }
  if (
    !inTrash.value &&
    filter.value === 'visible' &&
    directory.value.every((r) => r.state === 'archived')
  )
    filter.value = 'all'
  const row = filtered.value.find((r) => r.definition_id === id) ?? filtered.value[0]
  if (row) await open(row.definition_id, retry)
}
onMounted(() => {
  void loadRoles()
  void run(() => refresh())
})
let saveSignature = '',
  saveKey = ''
function save() {
  run(async () => {
    const snapshot = JSON.stringify([base.value, signature.value])
    if (snapshot !== saveSignature) {
      saveSignature = snapshot
      saveKey = crypto.randomUUID()
    }
    if (
      profile.value &&
      !props.connections.some((c) => c.profiles.some((m) => m.id === profile.value))
    )
      throw Error('原模型不可用，请重新选择角色模型。')
    if (skillIds.value.some((id) => !availableSkills.value.some((s) => s.id === id)))
      throw Error('原技能版本不可用，请重新选择技能。')
    const saved = await api<Version>(
      '/agents' + (base.value ? '/' + base.value + '/versions' : ''),
      'POST',
      {
        project_id: project.value || null,
        title: name.value,
        definition: {
          prompt: text.value,
          model_profile_id: profile.value || undefined,
          skill_ids: skillIds.value,
          tools: granted.value.filter((t) => availableTools.value.includes(t)),
          context_sources: sourceKeys.value,
        },
      },
      undefined,
      saveKey,
    )
    saveSignature = ''
    editing.value = false
    resetFilters()
    await refresh(saved.definition_id)
    note.value = '已保存'
    await props.reload()
  })
}
</script>
<template>
  <header class="row wrap agent-head">
    <h1>{{ inTrash ? '智能体回收站' : '智能体' }}</h1>
    <div class="row wrap commands">
      <button
        type="button"
        :disabled="busy"
        title="刷新智能体"
        aria-label="刷新"
        class="reload"
        @click="allowLeave() && run(reloadAll)"
      >
        <RefreshCw aria-hidden="true" />
      </button>
      <button v-if="inTrash" class="outline" :disabled="busy" @click="switchDirectory">
        <ArrowLeft aria-hidden="true" />返回智能体
      </button>
      <template v-else>
        <button
          v-if="trashCount"
          class="trash-link"
          aria-label="回收站"
          :title="'回收站 · ' + trashCount + ' 个智能体'"
          :disabled="busy"
          @click="switchDirectory"
        >
          <Trash2 aria-hidden="true" />回收站 <span class="badge">{{ trashCount }}</span>
        </button>
        <button class="outline" :disabled="busy" @click="templates = true">
          <LayoutGrid aria-hidden="true" />角色模板
        </button>
        <button
          v-if="editing && directory.length"
          :disabled="busy"
          @click="allowLeave() && (editing = false)"
        >
          取消
        </button>
        <button
          v-if="editing"
          type="submit"
          form="agent-editor"
          class="primary"
          :disabled="busy || !name || !text.trim()"
        >
          <Check aria-hidden="true" />{{ base ? '保存新版本' : '创建版本' }}
        </button>
        <button v-else class="primary" :disabled="busy" @click="edit()">
          <Plus aria-hidden="true" />新建智能体
        </button>
      </template>
    </div>
  </header>
  <p role="alert" v-if="error && !pending" class="error">{{ error }}</p>
  <p v-if="note" role="status" class="row notice"><CircleCheck aria-hidden="true" />{{ note }}</p>
  <AgentTemplates
    v-if="templates"
    :projects="projects"
    :connections="connections"
    :skills="skills"
    :reload="reload"
    :roles="roles"
    :loading="loadingRoles"
    :load-error="roleError"
    @retry="loadRoles"
    @close="templates = false"
    @apply="chooseTemplate"
    :allow-leave="allowLeave"
    @installed="showTeam"
  />
  <template v-if="editing">
    <div v-if="!base && roles.length" class="quick" role="group" aria-label="从模板开始">
      <button
        v-for="role in roles"
        :key="role.key"
        type="button"
        class="card row"
        :disabled="busy"
        :aria-label="'选用' + role.title"
        :aria-pressed="presetKey === role.key"
        @click="chooseTemplate(role)"
      >
        <span class="spot"><component :is="roleIcon(role.key)" aria-hidden="true" /></span>
        <span class="quick-label"
          ><strong>{{ role.title }}</strong
          ><small>{{ rolePurpose(role.key) }}</small></span
        >
        <Check v-if="presetKey === role.key" class="right" aria-hidden="true" /><ChevronRight
          v-else
          class="right"
          aria-hidden="true"
        />
      </button>
    </div>
    <form id="agent-editor" aria-label="角色配置" class="grid config" @submit.prevent="save">
      <fieldset :disabled="busy" class="stack card basics">
        <div>
          <div class="row between wrap">
            <h2>{{ base ? '基于 v' + current?.version + ' 编辑' : '新建角色' }}</h2>
            <button v-if="presetKey" type="button" @click="allowLeave() && edit()">
              <RotateCcw aria-hidden="true" />从空白开始
            </button>
          </div>
          <p v-if="base" class="hint">
            保存后将追加新版本，已有工作流仍使用原版本。{{
              detail?.state === 'disabled' ? '新版本保持停用，需单独启用。' : ''
            }}
          </p>
        </div>
        <div class="basics-grid">
          <label
            >显示名称<input
              v-model.trim="name"
              required
              maxlength="160"
              placeholder="例如，对白精修"
          /></label>
          <label
            >角色模型<select v-model="profile">
              <option value="">沿用任务模型</option>
              <option
                v-if="profile && !connections.some((c) => c.profiles.some((p) => p.id === profile))"
                disabled
                :value="profile"
              >
                原模型不可用，请重新选择
              </option>
              <optgroup v-for="c in connections" :key="c.id" :label="c.name">
                <option v-for="p in c.profiles" :key="p.id" :value="p.id">
                  {{ modelTitle(p) }}
                </option>
              </optgroup>
            </select></label
          >
          <label class="scope"
            >适用范围<select v-model="project" :disabled="!!base" @change="pruneSkills">
              <option value="">个人 · 所有作品</option>
              <option v-for="b in projects" :key="b.id" :value="b.id">{{ b.title }}</option>
            </select></label
          >
        </div>
        <div class="prompt-box">
          <label for="role-prompt">角色提示词</label>
          <textarea
            id="role-prompt"
            v-model="text"
            rows="6"
            required
            maxlength="100000"
            placeholder="说明这个角色要完成的任务、写作要求和输出格式。"
          />
        </div>
        <section class="skills">
          <div class="row between">
            <h3>绑定技能</h3>
            <small v-if="availableSkills.length">已选 {{ skillIds.length }} 项</small
            ><button v-else type="button" @click="emit('skills')">
              前往技能中心<ArrowUpRight aria-hidden="true" />
            </button>
          </div>
          <div class="skill-list" v-if="availableSkills.length">
            <label v-for="s in availableSkills" :key="s.id" class="row"
              ><input
                type="checkbox"
                v-model="skillIds"
                :value="s.id"
                :aria-label="'绑定技能 · ' + s.title + ' · v' + s.version"
              /><span>{{ s.title }} · v{{ s.version }}</span
              ><small class="right">{{ s.project_id ? '本书' : '个人' }}</small></label
            >
          </div>
          <p v-else class="row panel">
            <Feather aria-hidden="true" />{{
              skills.length
                ? '当前范围内暂无可用技能。'
                : '还没有技能。可以先保存角色，稍后再绑定。'
            }}
          </p>
          <button
            type="button"
            v-if="skillIds.some((id) => !availableSkills.some((s) => s.id === id))"
            @click="pruneSkills"
            class="danger"
          >
            移除失效技能
          </button>
        </section>
      </fieldset>
      <fieldset :disabled="busy" class="card permissions">
        <section aria-labelledby="read-sources">
          <div class="row between">
            <h2 id="read-sources">可读资料</h2>
            <small>已选 {{ sourceKeys.length }} / {{ allSources.length }}</small>
          </div>
          <p class="hint">仅使用本章已授权的资料。正文和写作要求仍会发送。</p>
          <div class="choices">
            <label class="row between" v-for="s in allSources" :key="s"
              >{{ sources[s]
              }}<input
                class="toggle"
                v-model="sourceKeys"
                type="checkbox"
                :value="s"
                @change="pruneTools"
            /></label>
          </div>
        </section>
        <section aria-labelledby="search-tools">
          <div class="row between">
            <h3 id="search-tools">按需检索</h3>
            <small>已选 {{ granted.length }} / {{ allTools.length }}</small>
          </div>
          <p class="hint">只检索上方勾选的资料，每次写作前还需单独授权。</p>
          <div class="choices">
            <label class="row between" v-for="t in allTools" :key="t"
              >{{ toolLabel(t)
              }}<input
                class="toggle"
                v-model="granted"
                type="checkbox"
                :value="t"
                :disabled="!availableTools.includes(t)"
            /></label>
          </div>
        </section>
      </fieldset>
    </form>
  </template>
  <div class="grid agents" v-else-if="directory.length">
    <aside class="card stack directory">
      <div class="row between">
        <h2>{{ inTrash ? '已回收的智能体' : '我的智能体' }}</h2>
        <small>{{ filtered.length }} 个</small>
      </div>
      <label class="field"
        ><input
          :disabled="busy"
          v-model="query"
          type="search"
          placeholder="搜索智能体"
          aria-label="搜索智能体" /><Search aria-hidden="true"
      /></label>
      <div class="filters" :class="{ 'trash-filters': inTrash }">
        <select :disabled="busy" aria-label="筛选适用范围" v-model="scope">
          <option value="">全部范围</option>
          <option value="personal">个人通用</option>
          <option v-for="b in projects" :key="b.id" :value="b.id">{{ b.title }}</option>
        </select>
        <select v-if="!inTrash" :disabled="busy" v-model="filter" aria-label="筛选状态">
          <option value="all">含已归档</option>
          <option value="visible">启用与停用</option>
          <option v-for="(v, k) in states" :key="k" :value="k">{{ v }}</option>
          <option value="issues">存在问题</option>
        </select>
      </div>
      <ul aria-label="智能体目录">
        <li v-for="r in filtered" :key="r.definition_id">
          <button
            class="item agent"
            :class="{ chosen: selected === r.definition_id }"
            :aria-pressed="selected === r.definition_id"
            :disabled="busy"
            @click="run(() => open(r.definition_id))"
          >
            <span class="spot"><Bot aria-hidden="true" /></span>
            <span class="agent-info">
              <strong>{{ r.title }} · v{{ r.version }}</strong>
              <small>{{ book(r.project_id) }} · 共 {{ r.version_count }} 版</small>
              <small
                >{{ stateLabel(r.state) }} · {{ r.flow_count }} 个流程版本{{
                  r.issues.length ? ' · 需检查' : ''
                }}</small
              >
              <small
                v-if="
                  r.task_counts.running ||
                  r.task_counts.awaiting_confirmation ||
                  r.task_counts.failed
                "
                >运行中 {{ r.task_counts.running || 0 }} · 待确认
                {{ r.task_counts.awaiting_confirmation || 0 }} · 失败
                {{ r.task_counts.failed || 0 }}</small
              >
            </span>
          </button>
        </li>
      </ul>
    </aside>
    <section v-if="current && entry && detail" class="stack agent-view">
      <div class="card stack">
        <div class="row wrap between">
          <div class="row wrap identity">
            <h2>{{ current.title }}</h2>
            <span class="badge" :class="{ paused: detail.state !== 'enabled' }">{{
              stateLabel(detail.state)
            }}</span>
          </div>
          <button
            v-if="['enabled', 'disabled'].includes(detail.state)"
            class="outline"
            @click="edit(current)"
            :disabled="busy"
          >
            <Pencil aria-hidden="true" />编辑此版本
          </button>
        </div>
        <p class="metadata">
          {{ book(current.project_id) }} · 最新 v{{ entry.version }} ·
          {{ new Date(entry.updated_at).toLocaleString() }} 更新
        </p>
        <div class="row wrap versions">
          <label
            >查看版本<select v-model="version">
              <option v-for="r in detail.versions" :key="r.id" :value="r.id">
                v{{ r.version }}
              </option>
            </select></label
          >
          <label v-if="detail.versions.length > 1"
            >对照版本<select v-model="compare">
              <option value="">不比较</option>
              <option
                v-for="r in detail.versions.filter((r) => r.id !== version)"
                :key="r.id"
                :value="r.id"
              >
                v{{ r.version }}
              </option>
            </select></label
          >
        </div>
        <table v-if="other && diff.length">
          <thead>
            <tr>
              <th>变更项</th>
              <th>对照 v{{ other.version }}</th>
              <th>当前 v{{ current.version }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in diff" :key="row[0]">
              <td v-for="(v, i) in row" :key="i">
                <div>{{ v }}</div>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else-if="other">两版配置一致。</p>
        <p
          class="error"
          v-if="detail.state === 'enabled' && detail.unavailable_versions.includes(current.version)"
        >
          此版本仍停用。请将相关工作流改绑至可用版本。
        </p>
        <p class="error" v-for="issue in detail.issues" :key="issue">{{ issue }}</p>
        <dl>
          <div v-for="(v, k) in describe(current)" :key="k">
            <dt>{{ k }}</dt>
            <dd>{{ v }}</dd>
          </div>
        </dl>
        <div class="row wrap actions">
          <button
            v-for="action in transitions[detail.state]"
            :key="action"
            :class="{ danger: action === 'delete' || action === 'purge' }"
            :disabled="busy"
            @click="previewAction(action)"
          >
            <component :is="actionIcons[action]" aria-hidden="true" />{{ actions[action] }}
          </button>
        </div>
      </div>
      <div class="card stack more">
        <details>
          <summary>关联工作流 · {{ related.length }} 处</summary>
          <ul>
            <li class="row wrap" v-for="r in related" :key="r.id + r.node">
              <span
                >{{ book(r.project_id) }} · {{ r.title }} v{{ r.version }} · {{ r.node }} → v{{
                  r.agent_version
                }}</span
              ><small v-if="detail.unavailable_versions.includes(r.agent_version)">绑定已停用</small
              ><small v-if="r.requires_binding">待重绑</small
              ><button class="outline" v-else :disabled="busy" @click="emit('flow', r.id)">
                查看流程
              </button>
            </li>
          </ul>
        </details>
        <Modal
          v-if="pending"
          :title="actions[pending] + '智能体'"
          @close="!busy && (pending = error = '')"
          ><form class="stack action-confirm" @submit.prevent="confirmAction">
            <strong>{{ entry.title }} · {{ book(current.project_id) }}</strong>
            <template v-if="pending === 'copy'"
              ><p>
                从 v{{ current.version }} 创建独立角色。保留可用的模型与技能绑定，写作前需单独授权。
              </p>
              <label>副本名称<input v-model.trim="copyName" maxlength="160" required /></label
              ><label v-if="!current.project_id"
                >副本适用范围<select v-model="destination">
                  <option value="">个人通用</option>
                  <option v-for="b in projects" :key="b.id" :value="b.id">{{ b.title }}</option>
                </select></label
              ></template
            >
            <template v-else>
              <template v-if="pending === 'purge'">
                <p class="danger">
                  将彻底删除「{{ entry.title }}」的{{
                    detail.versions.length === 1
                      ? '唯一版本'
                      : '全部 ' + detail.versions.length + ' 个版本'
                  }}，删除后无法恢复。
                </p>
                <p>
                  确认后，系统会立即移除这个角色，并在后台清理配置。历史任务、候选、稿件和技能都会保留。已有备份按原期限保留。
                </p>
              </template>
              <p v-else-if="pending === 'delete'">
                全部
                {{ detail.versions.length }}
                个版本会移入回收站，可恢复为停用状态。相关流程将暂停使用此角色，已发出的请求无法收回。
              </p>
              <p v-else>
                此操作涉及全部 {{ detail.versions.length }} 版。{{
                  pending === 'restore'
                    ? '恢复后保持停用，外发授权不变。'
                    : pending === 'enable'
                      ? '仅启用依赖有效的版本。旧任务不会自动恢复。'
                      : '后续派发会被阻止。已发出的请求无法收回。历史任务、稿件和技能均保留。'
                }}
              </p>
              <strong
                >工作流引用 {{ related.length }} 处 · 任务 {{ detail.tasks.length }} 项</strong
              >
              <div class="scroll">
                <p v-for="r in related" :key="r.id + r.node">
                  {{ book(r.project_id) }} · {{ r.title }} v{{ r.version }} · {{ r.node }} 使用 v{{
                    r.agent_version
                  }}
                </p>
                <p v-for="t in detail.tasks" :key="t.id">
                  {{ book(t.project_id) }} · {{ t.id.slice(0, 8) }} ·
                  {{ taskLabels[t.status] || t.status }}
                </p>
              </div>
              <details>
                <summary>各版绑定的技能</summary>
                <p v-for="v in detail.versions" :key="v.id">
                  v{{ v.version }} · {{ describe(v).技能 }}
                </p>
              </details>
              <label v-if="removing && hasRefs" class="row"
                ><input
                  v-model="retain"
                  type="checkbox"
                  required
                />保留历史引用，相关流程需重新绑定后才能运行。</label
              >
              <label v-if="pending === 'purge'" class="row danger"
                ><input
                  v-model="confirmed"
                  required
                  type="checkbox"
                />我已了解此操作无法恢复。</label
              >
            </template>
            <p role="alert" class="error" v-if="error">{{ error }}</p>
            <div class="row">
              <button
                class="primary"
                :class="{ 'purge-confirm': pending === 'purge' }"
                :disabled="
                  busy ||
                  (removing && hasRefs && !retain) ||
                  (pending === 'purge' && !confirmed) ||
                  (pending === 'copy' && !copyName)
                "
              >
                确认{{ actions[pending] }}</button
              ><button type="button" :disabled="busy" @click="pending = error = ''">取消</button>
            </div>
          </form></Modal
        >
        <AgentActivity
          :key="current.id + detail.basis"
          :version="current"
          :detail="detail"
          :projects="projects"
          :flows="flows"
        />
      </div>
    </section>
    <section v-else-if="!busy" class="card empty">
      <h2>{{ filtered.length ? '选择智能体' : '没有符合条件的智能体' }}</h2>
      <p v-if="filtered.length">从目录中选择一个角色，查看配置和历史版本。</p>
      <button v-else @click="clearFilters">清除筛选</button>
    </section>
  </div>
  <p v-else-if="busy" role="status">正在读取智能体…</p>
</template>
<style scoped>
.agent-head {
  gap: 12px;
}
.commands {
  margin-left: auto;
  gap: 16px;
}
.reload {
  height: 39px;
  width: 39px;
  border-radius: 50%;
}
.reload:hover {
  background: var(--soft);
}
.notice {
  color: var(--primary);
  margin-block: -10px;
}
.quick {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}
.quick button {
  min-width: 0;
  justify-content: flex-start;
  padding: 16px 18px;
  text-align: left;
  transition:
    background-color 0.3s,
    border-color 0.3s;
}
.quick-label,
.agent-info {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.quick-label strong {
  font: 700 19px/1.4 var(--serif);
  color: var(--ink);
}
.quick .right {
  color: var(--muted);
}
.quick button[aria-pressed='true'],
.quick button:hover {
  background: var(--soft);
  border-color: #8b9d83;
  color: var(--ink);
}
.quick button[aria-pressed='true'] .spot {
  background: var(--primary);
  color: var(--paper);
}
.quick .spot svg {
  width: 20px;
  height: 20px;
}
.quick button:nth-child(2n):not([aria-pressed='true']) .spot {
  background: #e8dcc7;
}
.config {
  grid-template-columns: minmax(0, 1.45fr) minmax(310px, 1fr);
}
.config,
.agents {
  overflow-wrap: anywhere;
  min-width: 0;
}
.config fieldset {
  margin: 0;
  min-inline-size: 0;
  align-self: stretch;
}
.basics {
  gap: 21px;
  container-type: inline-size;
}
.basics-grid,
.filters {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.scope {
  grid-column: 1/-1;
}
@container (min-width: 710px) {
  .basics-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .scope {
    grid-column: auto;
  }
}
@container (max-width: 385px) {
  .basics-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
.prompt-box {
  display: flex;
  flex-direction: column;
  gap: 9px;
  flex: 1;
}
.prompt-box textarea {
  display: block;
  min-height: 146px;
  flex: auto;
}
.skills .panel {
  margin-top: 12px;
  color: var(--ink);
  font-size: 13px;
  line-height: 1.7;
}
.skill-list {
  margin-top: 10px;
  max-height: 240px;
  overflow: auto;
}
.skill-list label,
.choices label {
  min-height: 42px;
  cursor: pointer;
  padding-block: 8px;
  font-weight: 500;
}
.skill-list label + label,
.choices label + label {
  border-top: 1px solid var(--line);
}
.skill-list small {
  flex: none;
}
.hint {
  font-size: 13px;
  line-height: 1.7;
  margin: 6px 0 9px;
}
.permissions section + section {
  margin-top: 21px;
}
.choices label:has(input:disabled) {
  color: var(--muted);
  cursor: default;
}
.choices input.toggle {
  appearance: none;
  position: relative;
  cursor: pointer;
  width: 36px;
  height: 21px;
  min-height: 21px;
  padding: 0;
  border: 1px solid transparent;
  background: #c2cabb;
  transition: background-color 0.3s;
}
.toggle:before {
  content: '';
  display: block;
  position: absolute;
  inset: 2px auto auto 2px;
  width: 15px;
  height: 15px;
  background: var(--paper);
  border-radius: 50%;
  transition: transform 0.3s;
}
.choices input:checked {
  background: var(--primary);
}
.toggle:checked:before {
  transform: translateX(15px);
}
.choices input:disabled {
  cursor: default;
  opacity: 0.5;
}
.choices input:focus-visible {
  outline: 2px solid #b65935;
  outline-offset: 3px;
}
@media (forced-colors: active) {
  .choices input.toggle {
    appearance: auto;
  }
  .toggle:before {
    display: none;
  }
}
@media (prefers-reduced-motion: reduce) {
  .quick button,
  .choices input.toggle,
  .toggle:before {
    transition: none;
  }
}
.agents {
  grid-template-columns: clamp(300px, 24vw, 360px) minmax(0, 1fr);
}
.directory {
  padding: 20px;
  gap: 14px;
}
.filters {
  gap: 8px;
}
.filters select {
  padding-inline: 10px;
  font-size: 13px;
  min-height: 36px;
}
.agents :is(ul, dl, dd) {
  margin: 0;
  padding: 0;
  list-style: none;
}
.directory ul,
.agent-view ul {
  overflow: auto;
  max-height: 60dvh;
  padding: 3px;
}
.directory .trash-filters {
  grid-template-columns: minmax(0, 1fr);
}
.trash-link {
  gap: 6px;
  min-height: 39px;
}
.trash-link .badge {
  padding: 1px 8px;
}
.action-confirm {
  overflow-wrap: anywhere;
}
.action-confirm .purge-confirm {
  background: #a13f2d;
}
.action-confirm .purge-confirm:hover {
  background: #853220;
}
.agent {
  align-items: flex-start;
  padding: 14px 12px;
}
li + li {
  margin-top: 5px;
}
.agent.chosen .spot {
  background: var(--paper);
}
.agent-info small {
  font-weight: 400;
}
.identity {
  min-width: 0;
  flex: 1 1 auto;
}
.paused {
  background: #e8dcc7;
  color: var(--ink);
}
.metadata {
  font-size: 13px;
  margin-top: -9px;
}
.versions {
  gap: 18px;
}
.versions label {
  flex-direction: row;
  align-items: center;
  white-space: nowrap;
  min-width: 0;
}
.versions select {
  min-height: 34px;
  padding: 5px 12px;
  width: auto;
}
.actions {
  padding-top: 14px;
  border-top: 1px solid var(--line);
  gap: 20px;
}
.actions .danger {
  margin-left: auto;
}
.agent-view dl > div {
  display: grid;
  grid-template-columns: 85px minmax(0, 1fr);
  padding-block: 12px;
  line-height: 1.8;
}
.agent-view dl > div + div {
  border-top: 1px solid var(--line);
}
.agent-view dt {
  color: var(--muted);
}
.agent-view dd,
td div {
  white-space: pre-wrap;
  max-height: 16rem;
  overflow: auto;
}
.agent-view table {
  width: 100%;
  table-layout: fixed;
  text-align: left;
  border-spacing: 0;
  border: 1px solid var(--line);
  border-radius: 16px;
  overflow: hidden;
}
.agent-view :is(td, th) {
  padding: 11px;
  vertical-align: top;
}
.agent-view th {
  background: var(--desk);
  color: var(--ink);
}
.agent-view th:first-child {
  width: 21%;
}
.agent-view th:last-child {
  background: var(--soft);
}
.agent-view td {
  border-top: 1px solid var(--line);
}
.more {
  gap: 0;
  padding-block: 8px;
}
.more :deep(summary) {
  cursor: pointer;
  color: var(--primary);
  font-weight: 500;
  padding-block: 15px;
}
.more :deep(details + details) {
  border-top: 1px solid var(--line);
}
.more :deep(details[open]) {
  padding-bottom: 14px;
}
@media (max-width: 1060px) {
  .quick {
    gap: 10px;
  }
  .quick button {
    padding: 12px;
    gap: 9px;
  }
  .quick .right {
    display: none;
  }
  .config {
    grid-template-columns: minmax(0, 1.3fr) minmax(280px, 1fr);
  }
  .config .card {
    padding: 20px;
  }
}
@media (max-width: 950px) {
  .agents {
    grid-template-columns: minmax(0, 1fr);
  }
  .directory ul {
    max-height: 13rem;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 4px;
  }
  .directory li {
    margin: 0;
  }
  .quick {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .config {
    grid-template-columns: minmax(0, 1fr);
  }
  .commands {
    gap: 8px;
  }
  .agent-head {
    gap: 8px;
  }
  .commands .primary,
  .commands .outline {
    padding: 7px 12px;
    font-size: 13px;
    gap: 5px;
  }
  .reload {
    width: 32px;
  }
  .quick button {
    border-radius: 16px;
  }
  .directory ul {
    grid-template-columns: minmax(0, 1fr);
  }
  .skills .panel {
    padding: 12px;
  }
  .quick-label strong {
    font-size: 17px;
  }
  .basics {
    gap: 16px;
  }
  .config .card,
  .directory {
    padding: 17px;
  }
  .versions {
    gap: 12px;
  }
  .versions label {
    font-size: 13px;
    gap: 5px;
  }
  .versions select {
    padding: 6px;
  }
  .agent-view dl > div {
    grid-template-columns: 72px minmax(0, 1fr);
  }
  .agent-view :is(th, td) {
    font-size: 13px;
    padding: 6px;
  }
  .actions {
    gap: 14px;
  }
}
@media (max-width: 520px) {
  .agent-head h1 {
    font-size: 25px;
  }
  .trash-link {
    font-size: 13px;
  }
  .trash-link svg,
  .trash-link .badge,
  .commands .outline svg,
  .commands .primary svg {
    display: none;
  }
  .quick .spot {
    height: 34px;
    width: 34px;
  }
  .quick button {
    padding: 11px 10px;
  }
  .quick-label small {
    font-size: 12px;
  }
  .actions .danger {
    margin-left: 0;
  }
}
@media (max-width: 410px) {
  .commands {
    gap: 6px;
  }
  .commands .primary,
  .commands .outline {
    padding: 7px 9px;
  }
  .reload {
    width: 25px;
  }
  .agent-head h1 {
    font-size: 23px;
  }
  .quick {
    gap: 8px;
  }
  .filters select {
    padding-inline: 7px;
  }
}
</style>
