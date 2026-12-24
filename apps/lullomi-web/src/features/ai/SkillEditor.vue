<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { Sparkles, Plus, History, Share2, Trash2 } from '@lucide/vue'
import { api, useAction, type S, type Book } from '../../shared/http'
import { newest, filesOf, type Recipe } from './packages'
import SkillTest from './SkillTest.vue'
const props = defineProps<{
  rows: Recipe[]
  agents: S['AgentVersionDetail'][]
  books: Book[]
  connections: S['ConnectionInfo'][]
  selected?: string
}>()
const emit = defineEmits<{ share: [Recipe]; saved: [Recipe] }>()
const { run, busy, error } = useAction(),
  query = ref(''),
  tab = ref('技能说明'),
  current = ref<Recipe>(),
  title = ref(''),
  text = ref(''),
  scope = ref(''),
  files = ref<Record<string, string>>({}),
  description = ref('')
const lastSaved = ref<Recipe>()
const heads = computed(() => newest(lastSaved.value ? [...props.rows, lastSaved.value] : props.rows)),
  filtered = computed(() => heads.value.filter((r) => r.title.includes(query.value))),
  versions = computed(() =>
    props.rows
      .filter((r) => r.definition_id === current.value?.definition_id)
      .sort((a, b) => b.version - a.version),
  )
const links = computed(() =>
  props.agents.filter((a) => a.definition.skill_ids?.includes(current.value!.id)),
)
const baseline = ref('')
const signature = computed(() => JSON.stringify([current.value?.id, title.value, text.value, description.value, scope.value, files.value]))
const dirty = computed(() => !!baseline.value && signature.value !== baseline.value)
onBeforeRouteLeave(() => !dirty.value || confirm('技能有未保存的修改，确定离开吗？'))
function allowLeave() {
  return !dirty.value || confirm('技能有未保存的修改，确定离开吗？')
}
defineExpose({ allowLeave })
function select(row?: Recipe, savedNow = false) {
  if (!savedNow && dirty.value && !confirm('技能有未保存的修改，确定切换吗？')) return
  current.value = row
  tab.value = '技能说明'
  title.value = row?.title || ''
  text.value = String(row?.definition.text || '')
  description.value = String(row?.definition.description || '')
  scope.value = row?.project_id || ''
  files.value = { ...filesOf(row?.definition || {}) }
  error.value = ''
  baseline.value = signature.value
}
watch(
  () => props.selected,
  () => select(props.rows.find((r) => r.id === props.selected) || heads.value[0]),
  { immediate: true },
)
function save() {
  run(async () => {
    if (!text.value.trim() || !title.value) throw Error('请填写名称和技能正文。')
    const base = versions.value[0] || (lastSaved.value?.definition_id === current.value?.definition_id ? lastSaved.value : undefined)
    const row = await api<Recipe>('/skills' + (base ? '/' + base.id + '/versions' : ''), 'POST', {
      title: title.value,
      project_id: scope.value || null,
      definition: { text: text.value, description: description.value, files: files.value },
    })
    lastSaved.value = row
    select(row, true)
    emit('saved', row)
  })
}
function attach(e: Event) {
  const input = e.target as HTMLInputElement,
    file = input.files?.[0]
  input.value = ''
  if (!file) return
  run(async () => {
    if (!/\.(md|txt)$/i.test(file.name) || file.size > 256 * 1024 || !file.size)
      throw Error('请添加不超过 256 KiB 的 Markdown 或 TXT 文本。')
    const name = 'references/' + file.name
    if (Object.hasOwn(files.value, name)) throw Error('同名文件已存在，请先改名。')
    const data = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
    files.value[name] = data
  })
}
</script>
<template>
  <div class="grid side">
    <aside class="stack card">
      <header class="row between">
        <h3>技能</h3>
        <button class="outline" @click="select()"><Plus />新建技能</button>
      </header>
      <input type="search" v-model.trim="query" placeholder="搜索技能" aria-label="搜索技能" />
      <div class="stack choices">
        <button
          type="button"
          v-for="r in filtered"
          :key="r.id"
          class="item"
          :class="{ chosen: r.definition_id === current?.definition_id }"
          @click="select(r)"
        >
          <span class="spot"><Sparkles /></span>
          <div>
            <strong>{{ r.title }}</strong>
            <p>{{ r.project_id ? '作品' : '个人' }} · v{{ r.version }}</p>
          </div>
        </button>
      </div>
      <p v-if="!filtered.length">{{ query ? '没有匹配的技能。' : '写下第一条可复用的创作方法。' }}</p>
    </aside>
    <section class="stack card">
      <header class="row between wrap">
        <h2>{{ current?.title || '新建技能' }}</h2>
        <div class="row wrap" v-if="current">
          <button class="outline" @click="tab = '版本历史'"><History />版本历史</button
          ><button class="outline" @click="emit('share', current)"><Share2 />分享与导出</button>
        </div>
      </header>
      <nav class="tabs">
        <button
          v-for="s in ['技能说明', '参考资料', '测试与对比', '挂载记录']"
          :key="s"
          :class="{ active: s === tab }"
          @click="tab = s"
        >
          {{ s }}
        </button>
      </nav>
      <template v-if="tab === '版本历史'"
        ><div v-for="r in versions" :key="r.id" class="rule stack">
          <div class="row between wrap">
            <strong>{{ r.title }} · v{{ r.version }}</strong
            ><button type="button" class="outline" @click="select(r)">读取第 {{ r.version }} 版</button>
          </div>
          <p class="prose scroll">{{ r.definition.text }}</p>
        </div></template
      >
      <template v-else-if="tab === '测试与对比'"
        ><SkillTest
          v-if="current"
          :key="current.id"
          :skill="current"
          :books="books"
          :connections="connections"
          :versions="versions"
        />
        <p v-else>请先保存技能。</p></template
      >
      <template v-else-if="tab === '挂载记录'"
        ><template v-if="current"
          ><p>固定使用 v{{ current.version }} 的智能体</p>
          <p v-for="a in links" :key="a.id">{{ a.title }} · v{{ a.version }}</p>
          <p v-if="!links.length">暂未绑定此版本。</p></template
        >
        <p v-else>请先保存技能。</p></template
      >
      <form class="stack" @submit.prevent="save" v-else>
        <template v-if="tab === '技能说明'"
          ><div class="grid">
            <label>显示名称<input required maxlength="160" v-model.trim="title" /></label
            ><label
              >可用范围<select v-model="scope" :disabled="!!current">
                <option value="">个人技能</option>
                <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
              </select></label
            >
          </div>
          <label
            >简介<input maxlength="500" v-model.trim="description" placeholder="适用的场景或写作目标"
          /></label>
          <label
            >技能正文 · SKILL.md<textarea
              v-model="text"
              rows="9"
              required
              placeholder="写下具体要求，例如用声音和动作表现人物之间的距离。"
            /></label
        ></template>
        <template v-else
          ><p>参考文本会随本版本一同用于测试和模型调用。导出与分享时另行选择。</p>
          <label
            >添加参考文件<input type="file" accept=".md,.txt" @change="attach" :disabled="busy"
          /></label>
          <div class="stack" v-for="(_, name) in files" :key="name">
            <div class="row between">
              <strong>{{ name }}</strong
              ><button type="button" class="danger" @click="delete files[name]"><Trash2 />移除</button>
            </div>
            <textarea required rows="4" :aria-label="String(name)" v-model="files[name]" /></div
        ></template>
        <div class="row between wrap">
          <small>{{
            current
              ? '基于 v' + current.version + ' 编辑，已挂载的版本保持不变。'
              : '保存后可绑定到智能体。'
          }}</small
          ><button class="primary" :disabled="busy">{{ current ? '保存新版本' : '创建版本' }}</button>
        </div>
      </form>
      <p class="error" role="alert" v-if="error">{{ error }}</p>
    </section>
  </div>
</template>
<style scoped>
.choices {
  gap: 10px;
  max-height: 65vh;
  overflow: auto;
}
.choices .item {
  border: 1px solid var(--line);
  padding: 14px;
}
.choices .chosen {
  border-color: var(--primary);
  background: #e0e8d8;
}
.choices .chosen .spot {
  background: #f5f5ee;
}
.choices .item div {
  min-width: 0;
}
textarea {
  font: 16px/1.9 var(--serif);
}
@media (max-width: 820px) {
  .choices {
    max-height: 190px;
  }
}
</style>
