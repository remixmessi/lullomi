<script setup lang="ts">
import { computed, ref, onMounted, watch } from 'vue'
import { ArrowDownToLine, Upload, Workflow, ShieldCheck, Share2, Sparkles, Plus } from '@lucide/vue'
import { api, list, upload, saveText, useAction, type Book, type S } from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import Preset from './Preset.vue'
import NodeDebug from './NodeDebug.vue'
import BindWorkflow from './BindWorkflow.vue'
import SkillEditor from './SkillEditor.vue'
import PackagePreview from './PackagePreview.vue'
import {
  newest,
  verdict,
  readWorkflow,
  downloadArchive,
  filesOf,
  nodesOf,
  type Bundle,
  type Kind,
  type Recipe,
} from './packages'
import { labels, stepsOf, writerCount } from './workflow'
const props = defineProps<{
  kind: Kind
  rows: Recipe[]
  agents: S['AgentVersionDetail'][]
  connections: S['ConnectionInfo'][]
  note: string
}>()
const emit = defineEmits<{ saved: [Recipe]; edit: [Recipe?] }>()
const editor = ref<InstanceType<typeof SkillEditor>>()
const skill = props.kind === 'skills',
  base = '/' + props.kind
const tabs = skill
  ? ['我的技能', '站内技能库', '分享审核']
  : ['我的工作流', '共享工作流', '分享审核', '预置模板']
const tab = ref(0),
  q = ref(''),
  books = ref<Book[]>([]),
  mine = ref<S['SubmissionHistory'][]>([]),
  publicRows = ref<S['PublicInfo'][]>([])
const { run, busy, error } = useAction(),
  modal = ref(''),
  item = ref<Recipe>(),
  data = ref<Bundle>(),
  chosen = ref<string[]>([]),
  excluded = ref<string[]>([]),
  selected = ref(''),
  notice = ref(''),
  key = ref(''),
  replace = ref(''),
  installing = ref('')
const debug = ref<Recipe>()
const heads = computed(() => newest(props.rows)),
  matches = computed(() => heads.value.filter((r) => r.title === data.value?.title && !r.project_id))
const title = skill ? '技能' : '工作流'
const filtered = computed(() => publicRows.value.filter((p) => p.title.includes(q.value)))
const preview = computed<Bundle | undefined>(() => {
  const p = data.value
  if (!p || !skill || installing.value) return p
  const files = filesOf(p.definition)
  return {
    ...p,
    definition: { ...p.definition, files: Object.fromEntries(chosen.value.map((k) => [k, files[k]])) },
  }
})
function reset() {
  modal.value = ''
  data.value = undefined
  item.value = undefined
  installing.value = ''
  replace.value = ''
  excluded.value = []
  chosen.value = []
  key.value = crypto.randomUUID()
  error.value = ''
}
watch(chosen, () => (key.value = crypto.randomUUID()))
function switchTab(n: number) {
  if (busy.value) return
  if (tab.value === 0 && skill && editor.value?.allowLeave() === false) return
  reset()
  q.value = notice.value = ''
  tab.value = n
  if (n === 1)
    run(async () => {
      publicRows.value = await list('/public' + base)
    })
  if (n === 2)
    run(async () => {
      mine.value = (await list<S['SubmissionHistory']>('/me/submissions')).filter(
        (r) => r.kind === (skill ? 'skill' : 'workflow'),
      )
    })
}
function allowLeave() {
  return !skill || editor.value?.allowLeave() !== false
}
defineExpose({ allowLeave })
onMounted(() => {
  notice.value = props.note
  list<Book>('/projects')
    .then((rows) => (books.value = rows))
    .catch(() => (error.value = '作品列表未能加载，请刷新。'))
})
function saved(row: Recipe) {
  reset()
  tab.value = 0
  selected.value = row.id
  notice.value = row.version === 1 ? '已保存' : '已保存第 ' + row.version + ' 版'
  emit('saved', row)
  if (row.definition.requires_binding) bind(row)
}
function bind(row: Recipe) {
  item.value = row
  modal.value = '绑定个人工作流'
}
function share(row: Recipe) {
  reset()
  notice.value = ''
  item.value = row
  run(async () => {
    data.value = await api<Bundle>(
      base + '/' + row.id + '/export',
      'POST',
      skill ? { files: Object.keys(filesOf(row.definition)) } : undefined,
    )
    modal.value = '分享' + title
  })
}
function send() {
  const row = item.value
  if (!row) return
  run(async () => {
    await api(
      base + '/' + row.id + '/submit',
      'POST',
      skill ? { files: chosen.value } : undefined,
      undefined,
      key.value,
    )
    reset()
    notice.value = '已提交站内审核，处理结果可在分享审核中查看。'
  })
}
function download() {
  const row = item.value
  if (!row) return
  run(async () => {
    if (skill) {
      const zip = await api<S['SkillArchive']>(base + '/' + row.id + '/zip', 'POST', {
        files: chosen.value,
      })
      downloadArchive(row.title, zip.archive)
    } else saveText(row.title + '.json', JSON.stringify(data.value, null, 2))
  })
}
function openImport() {
  reset()
  notice.value = ''
  modal.value = '导入' + (skill ? '技能包' : '工作流')
}
function read(e: Event) {
  const input = e.target as HTMLInputElement,
    file = input.files?.[0]
  input.value = ''
  if (!file) return
  data.value = undefined
  replace.value = ''
  chosen.value = []
  excluded.value = []
  run(async () => {
    if (file.size > 2097152) throw Error('请上传 2 MiB 以内的文件。')
    if (skill) {
      const p = await upload<S['SkillPreview']>('/skills/preview', file)
      excluded.value = p.excluded
      data.value = {
        title: file.name.replace(/\.(zip|txt|md)$/i, '').slice(0, 160),
        definition: p.definition,
      }
    } else {
      const p = readWorkflow(await file.text())
      await api('/workflows/validate', 'POST', { definition: p.definition })
      data.value = p
    }
  })
}
function install(row: S['PublicInfo']) {
  reset()
  installing.value = row.id
  data.value = row.package as Bundle
  modal.value = '安装' + title
}
function accept() {
  run(async () => {
    const source = matches.value.find((r) => r.id === replace.value)
    const url = installing.value
      ? '/public' + base + '/' + installing.value + '/install'
      : source
        ? base + '/' + source.id + '/versions'
        : base + '/import'
    const row = await api<Recipe>(url, 'POST', installing.value ? undefined : preview.value)
    saved(row)
  })
}
</script>
<template>
  <header class="row between wrap">
    <h1>{{ skill ? '技能中心' : '工作流' }}</h1>
    <div class="row wrap">
      <button class="outline" :disabled="busy" @click="openImport">
        <Upload />{{ skill ? '导入 ZIP' : '导入工作流' }}</button
      ><button v-if="!skill" class="primary" @click="emit('edit')"><Plus />新建工作流</button>
    </div>
  </header>
  <div class="tabs">
    <button
      v-for="(v, i) in tabs"
      :key="v"
      :class="{ active: i === tab }"
      @click="switchTab(i)"
      :disabled="busy"
    >
      {{ v }}
    </button>
  </div>
  <p v-if="error && !modal" role="alert" class="error">{{ error }}</p>
  <p v-if="notice" role="status">{{ notice }}</p>
  <SkillEditor
    v-if="tab === 0 && skill"
    ref="editor"
    :selected="selected"
    :rows="rows"
    :agents="agents"
    :connections="connections"
    :books="books"
    @saved="saved"
    @share="share"
  />
  <template v-else-if="tab === 0"
    ><input
      type="search"
      placeholder="搜索工作流"
      v-model.trim="q"
      aria-label="搜索工作流"
      class="search"
    />
    <div class="grid">
      <article class="stack card" v-for="r in heads.filter((r) => r.title.includes(q))" :key="r.id">
        <header class="row">
          <span class="spot"><Workflow /></span>
          <h2>{{ r.title }}</h2>
        </header>
        <p>
          {{
            nodesOf(r.definition)
              .map((n) => labels[n.type])
              .join('　·　')
          }}
        </p>
        <div class="row between wrap">
          <span>v{{ r.version }} · {{ nodesOf(r.definition).length }} 个节点{{writerCount(stepsOf(r.definition),rows)===0?' · 流程片段':''}}</span>
          <button v-if="r.definition.requires_binding" class="primary" @click="bind(r)">继续绑定</button>
          <template v-else
            ><button @click="debug = r">调试节点</button
            ><button @click="share(r)" :disabled="busy"><Share2 />分享与导出</button
            ><button class="outline" @click="emit('edit', r)">编辑流程</button></template
          >
        </div>
        <details v-if="r.version > 1">
          <summary>保留版本</summary>
          <div
            class="row between rule"
            v-for="old in rows.filter((a) => a.definition_id === r.definition_id && a.id !== r.id)"
            :key="old.id"
          >
            <span>{{ old.title }} · v{{ old.version }}</span
            ><template v-if="!old.definition.requires_binding"
              ><button @click="debug = old">调试节点</button
              ><button @click="share(old)">分享与导出</button></template
            ><small v-else>导入原件</small>
          </div>
        </details>
      </article>
    </div>
    <p v-if="!heads.length" class="panel">从预置模板开始，或在画布上编排一个单章流程。</p></template
  >
  <template v-else-if="tab === 1"
    ><input
      type="search"
      class="search"
      v-model.trim="q"
      :placeholder="'搜索' + title"
      :aria-label="'搜索' + title"
    />
    <section class="card stack">
      <div v-for="r in filtered" :key="r.id" class="row rule wrap">
        <span class="spot"><Sparkles v-if="skill" /><Workflow v-else /></span
        ><strong>{{ r.title }}</strong
        ><small>v{{ r.version }}　站内分享</small
        ><button class="outline right" @click="install(r)"><ArrowDownToLine />查看与安装</button>
      </div>
      <p v-if="!filtered.length && !busy">暂无匹配的{{ title }}。</p>
    </section>
    <p class="panel row"><ShieldCheck />安装后生成个人副本，后续更新需自行确认。</p></template
  >
  <section v-else-if="tab === 2" class="card stack">
    <div class="row between">
      <h3>我的提交</h3>
      <button @click="switchTab(2)" :disabled="busy">刷新</button>
    </div>
    <article class="rule" v-for="s in mine" :key="s.id">
      <div class="row between wrap">
        <strong
          >{{ s.title }} · v{{ rows.find((r) => r.id === s.source_version)?.version || '—' }}</strong
        ><span>{{ verdict[s.status] }}</span>
      </div>
      <small>{{ new Date(s.created_at).toLocaleString() }}</small>
      <p v-if="s.note" class="prose">{{ s.note }}</p>
    </article>
    <p v-if="!mine.length && !busy">还没有提交过{{ title }}。</p>
  </section>
  <Preset v-else :books="books" @saved="saved" />
  <Modal v-if="debug" wide title="调试单个节点" @close="debug = undefined"
    ><NodeDebug :row="debug" :books="books" :connections="connections"
  /></Modal>
  <BindWorkflow
    v-if="item && item.definition.requires_binding"
    :source="item"
    :flows="rows"
    :agents="agents"
    :connections="connections"
    @close="reset"
    @saved="saved"
  />
  <Modal wide v-else-if="modal" :title="modal" @close="!busy && reset()"
    ><div class="stack">
      <label v-if="!item && !installing"
        >{{ skill ? 'ZIP、Markdown 或 TXT 文件' : '工作流 JSON 文件'
        }}<input type="file" :accept="skill ? '.zip,.txt,.md' : '.json'" :disabled="busy" @change="read"
      /></label>
      <div class="grid" v-if="data && preview">
        <div class="stack">
          <template v-if="skill && !installing"
            ><h3>文件清单</h3>
            <p class="rule">SKILL.md　必选</p>
            <label class="row rule" v-for="(_, file) in filesOf(data.definition)" :key="file"
              ><input type="checkbox" :value="file" v-model="chosen" :disabled="busy" />{{ file }}</label
            >
            <p v-for="file in excluded" :key="file">{{ file }} · 已排除</p>
            <p>仅包含选中的文本，脚本不会运行。</p></template
          >
          <template v-if="item"
            ><p>将分享已保存的第 {{ item.version }} 版。请核对右侧全部内容，移除私稿和密钥后再提交。</p>
            <p class="panel">
              {{
                skill
                  ? '审核通过后，标题、简介、说明与勾选的附件将在本站公开。'
                  : '仅导出标题、节点结构与待绑定项。原有提示词、模型连接和私有条件不随模板分享。'
              }}
            </p></template
          >
          <template v-else-if="!installing"
            ><label
              >{{ title }}名称<input
                maxlength="160"
                v-model.trim="data.title"
                @input="replace = ''" /></label
            ><label v-if="matches.length && skill"
              >同名技能已存在<select v-model="replace">
                <option value="">另存为独立副本</option>
                <option v-for="s in matches" :key="s.id" :value="s.id">
                  追加为新版本 · v{{ s.version }} → v{{ s.version + 1 }}
                </option>
              </select></label
            ></template
          >
          <p v-if="!item" class="panel">
            {{
              skill
                ? '保存为个人技能，已有挂载保持不变。'
                : '先保存为待绑定的个人副本，完成绑定后才能使用。'
            }}
          </p>
        </div>
        <div class="stack">
          <h3>{{ item ? '提交预览' : '内容预览' }}</h3>
          <PackagePreview :data="preview" />
        </div>
      </div>
      <p class="error" role="alert" v-if="error">{{ error }}</p>
      <footer class="row wrap" v-if="data">
        <button class="outline" :disabled="busy" @click="reset">取消</button
        ><template v-if="item"
          ><button class="outline right" :disabled="busy" @click="download">
            {{ skill ? '导出 ZIP' : '导出工作流' }}</button
          ><button class="primary" :disabled="busy" @click="send">提交站内审核</button></template
        ><button v-else class="primary right" :disabled="busy || !data.title" @click="accept">
          {{ installing ? '安装到个人库' : skill ? '确认导入技能' : '导入个人工作流' }}
        </button>
      </footer>
    </div></Modal
  >
</template>
<style scoped>
.search {
  max-width: 310px;
  align-self: flex-end;
}
.rule label,
label.rule,
.rule span {
  overflow-wrap: anywhere;
}
.rule strong {
  flex: 1;
  min-width: 100px;
}
.card header h2 {
  flex: 1;
}
.card > p {
  overflow-wrap: anywhere;
}
footer {
  padding-top: 14px;
  border-top: 1px solid var(--line);
}
</style>
