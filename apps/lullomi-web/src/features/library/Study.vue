<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
  type RouteLocationNormalized,
} from 'vue-router'
import { Lock, FileUp, ArrowRight, Trash2, Plus, History, BookOpen } from '@lucide/vue'
import { api, list, profiles, upload, useAction, message, type S } from '../../shared/http'
import Manifest from './Manifest.vue'
import Templates from './Templates.vue'
import StudyHistory from './StudyHistory.vue'
import StudyRun from './StudyRun.vue'
import { hints } from './study'
import Cover from '../../shared/Cover.vue'
import Modal from '../../shared/Modal.vue'

const runView = ref<InstanceType<typeof StudyRun>>()
const dims = Object.keys(hints),
  dimensions = ref([...dims]),
  scope = ref('all'),
  selected = ref<string[]>([])
const model = ref(''),
  models = ref<Awaited<ReturnType<typeof profiles>>>([]),
  route = useRoute(),
  router = useRouter(),
  pagePath = route.path,
  id = route.params.id,
  base = '/studies/' + id
const items = ref<S['StudyInfo'][]>([]),
  detail = ref<S['StudyDetail']>(),
  runs = ref<S['StudyRunInfo'][]>([]),
  preview = ref<S['StudyPreview']>()
const file = ref<HTMLInputElement>(),
  q = ref(''),
  info = ref(''),
  { error, busy, run } = useAction()
const encoding = ref('utf-8'),
  templates = ref<S['TemplateWithDimensions'][]>([]),
  template = ref(''),
  editing = ref('')
const view = ref<'setup' | 'history' | 'reading'>('setup'),
  runId = ref('')
let historyRequest: Promise<S['StudyRunInfo'][]> | undefined
let disposed = false
function isCurrentPage() {
  return !disposed && route.path === pagePath
}

// 目标页加载时原页仍有效。只暂缓异步回执发起的跳转，等最后一次导航落定。
let leavingFor: RouteLocationNormalized | undefined
let resume: (() => void) | undefined
function trackLeave(to: RouteLocationNormalized) {
  if (to.path !== pagePath) leavingFor = to
}
onBeforeRouteLeave(trackLeave)
onBeforeRouteUpdate(trackLeave)
function navigationFinished(to: RouteLocationNormalized) {
  if (to !== leavingFor) return
  leavingFor = undefined
  resume?.()
  resume = undefined
}
const stopAfter = router.afterEach(navigationFinished)
const stopError = router.onError((_, to) => {
  if (to === leavingFor) info.value = '目标页面加载失败，请重试。'
  navigationFinished(to)
})
onBeforeUnmount(() => {
  disposed = true
  historyRequest = undefined
  stopAfter()
  stopError()
  resume?.()
})
async function canRedirect() {
  // useAction 串行执行加载、上传、开始分析和删除，同一时刻只有一个回执等待。
  if (leavingFor && !disposed) {
    await new Promise<void>((resolve) => {
      resume = resolve
    })
  }
  return isCurrentPage()
}

const current = computed(() => runs.value.find((r) => r.id === runId.value))
const titles = computed(
  () => new Map(detail.value?.chapters.map((ch) => [ch.chapter_key, ch.title])),
)
const count = computed(() =>
  scope.value === 'all' ? detail.value?.chapters.length : selected.value.length,
)
const connection = computed(() => models.value.find((m) => m.id === model.value))
const prompt = computed(() =>
  !count.value
    ? '请至少选择一章。'
    : !dimensions.value.length && !template.value
      ? '请选择分析维度或模板。'
      : '',
)
function formatRequirement(value: unknown): string {
  if (value == null) return ''
  if (typeof value === 'object')
    return Object.entries(value)
      .map(([key, v]) => (key === 'format' ? '' : key + '　') + formatRequirement(v))
      .join('、')
  return String(value)
}
const requirements = computed(() =>
  Object.entries(preview.value?.templates ?? {}).map(([name, spec]) => {
    const item = spec as { output_schema: unknown; example?: string }
    return { name, format: formatRequirement(item.output_schema), example: item.example }
  }),
)
function useTemplate(id: string) {
  template.value = id
  dimensions.value = id ? [] : [...dims]
}
function templateSaved(id: string) {
  run(async () => {
    templates.value = await list('/study-templates')
    useTemplate(id)
    editing.value = ''
  })
}
function changed() {
  run(async () => {
    selected.value = []
    await load()
    editing.value = ''
    info.value = '新目录已保存，分析前请核对范围。'
  })
}
function navigate(next: typeof view.value, rid = '') {
  historyRequest = undefined
  view.value = next
  runId.value = rid
  error.value = ''
  info.value = ''
  // 刷新同一报告时保留代次、维度和条目位置。离开报告后清掉旧定位。
  if (next === 'reading') {
    if (route.query.run !== rid) void router.replace({ query: { run: rid } })
  } else if (next === 'setup') {
    void router.replace({ query: { view: 'setup' } })
  } else if (Object.keys(route.query).length) {
    void router.replace({ query: {} })
  }
  window.scrollTo(0, 0)
}
function begin() {
  if (runView.value?.allowLeave() !== false) navigate('setup')
}
async function history() {
  if (runView.value?.allowLeave() === false) return
  navigate('history')
  const request = list<S['StudyRunInfo']>(base + '/runs')
  historyRequest = request
  try {
    const rows = await request
    if (historyRequest === request) runs.value = rows
  } catch (e) {
    if (historyRequest === request) error.value = message(e)
  }
}
function openRun(rid: string) {
  navigate('reading', rid)
}
let key = ''
async function load() {
  ;[detail.value, runs.value, models.value, templates.value] = await Promise.all([
    api<S['StudyDetail']>(base),
    list<S['StudyRunInfo']>(base + '/runs'),
    profiles(),
    list<S['TemplateWithDimensions']>('/study-templates'),
  ])
  if (!connection.value) model.value = models.value[0]?.id || ''
}
const loadingShelf = ref(!id)
onMounted(() => {
  if (!id) {
    list<S['StudyInfo']>('/studies')
      .then((rows) => (items.value = rows))
      .catch((e) => (error.value = message(e)))
      .finally(() => (loadingShelf.value = false))
    return
  }
  run(async () => {
    await load()
    if (!isCurrentPage()) return
    if (route.query.task) {
      const row = runs.value.find((r) => r.task_id === route.query.task)
      if (!row) throw Error('该拆书记录已不可用。')
      if (await canRedirect()) openRun(row.id)
    } else if (route.query.run) {
      runId.value = String(route.query.run)
      view.value = 'reading'
    } else if (runs.value.length && route.query.view !== 'setup') view.value = 'history'
  })
})
function choose(f?: File) {
  if (!f || busy.value) return
  run(async () => {
    const study = await upload<S['StudyUpload']>(
      '/studies?encoding=' + (/\.(md|markdown|txt)$/i.test(f.name) ? encoding.value : 'utf-8'),
      f,
    )
    if (await canRedirect()) await router.push('/study/' + study.study_id)
  })
}
function check() {
  run(async () => {
    const result = await api<S['StudyPreview']>(base + '/preview', 'POST', {
      scope: scope.value,
      chapter_ids: scope.value === 'selected' ? selected.value : [],
      dimensions: dimensions.value,
      template_version_id: template.value || null,
      model_profile_id: model.value,
    })
    if (result.version_id !== detail.value?.version_id)
      throw Error('目录已变化，请刷新后重新选择。')
    preview.value = result
    key = crypto.randomUUID()
  })
}
function start() {
  run(async () => {
    const result = await api<S['StudyStarted']>(
      base + '/runs',
      'POST',
      { preview_id: preview.value!.preview_id },
      undefined,
      key,
    )
    if (!isCurrentPage()) return
    preview.value = undefined
    runs.value = await list(base + '/runs')
    if (await canRedirect()) openRun(result.run_id)
  })
}
function remove() {
  if (confirm('删除这本拆书及原文、报告和站内导出副本？任务将停止，独立笔记保留。此操作不可撤销。'))
    run(async () => {
      historyRequest = undefined
      await api(base, 'DELETE')
      detail.value = undefined
      runs.value = []
      runId.value = ''
      if (await canRedirect()) await router.replace('/study')
    })
}
</script>
<template>
  <main class="page stack">
    <header class="row between wrap">
      <div class="row wrap">
        <RouterLink v-if="id" to="/study">返回拆书列表</RouterLink>
        <small v-if="detail">/　{{ detail.title }}</small>
      </div>
      <div class="row wrap">
        <small class="row" v-if="!detail"><Lock />仅自己可见</small>
        <template v-else>
          <button v-if="runs.length && view !== 'history'" @click="history" :disabled="busy">
            <History />历次报告
          </button>
          <button v-if="view !== 'reading'" class="danger" @click="remove" :disabled="busy">
            <Trash2 />删除拆书
          </button>
          <button
            v-if="view !== 'setup' && detail.source_available"
            class="primary"
            @click="begin"
            :disabled="busy"
          >
            <Plus />新建分析
          </button>
        </template>
      </div>
    </header>
    <p v-if="error && !preview" class="error" role="alert">{{ error }}</p>
    <p v-if="info" role="status">{{ info }}</p>
    <template v-if="!id"
      ><section class="landscape stack">
        <p>阅读与研究</p>
        <h1>拆书</h1>
        <p>从一段原文，读懂作者怎样写出一个世界。</p>
      </section>
      <div class="grid">
        <section
          class="card stack drop"
          @dragover.prevent
          @drop.prevent="choose($event.dataTransfer?.files[0])"
        >
          <FileUp />
          <h2>把小说拖到这里</h2>
          <p>支持 TXT、Markdown、DOCX 和文字版 PDF</p>
          <label class="row"
            >文本编码<select v-model="encoding">
              <option v-for="enc in ['utf-8', 'gb18030', 'big5', 'utf-16']" :value="enc" :key="enc">
                {{ enc.toUpperCase() }}
              </option>
            </select></label
          ><input
            type="file"
            hidden
            ref="file"
            accept=".txt,.md,.markdown,.docx,.pdf"
            @change="choose(file?.files?.[0])"
          /><button class="primary" @click="file?.click()" :disabled="busy">选择小说</button
          ><small>请使用有权分析的文本。先核对章节，确认前不调用模型。</small>
        </section>
        <section class="card stack">
          <header class="row between">
            <h2>我的拆书</h2>
            <input type="search" v-model="q" style="width: 48%" placeholder="按书名查找" />
          </header>
          <RouterLink
            class="item"
            v-for="item in items.filter((x) => x.title.includes(q))"
            :key="item.id"
            :to="'/study/' + item.id"
            ><Cover style="width: 76px" :title="item.title" />
            <div class="stack">
              <h3>{{ item.title }}</h3>
              <span class="row">查看章节与报告<ArrowRight /></span></div
          ></RouterLink>
          <p v-if="loadingShelf">正在读取拆书记录…</p>
          <p v-else-if="!items.length && !busy">还没有拆书记录。上传的小说与书架作品分开保存。</p>
        </section>
      </div></template
    >
    <template v-else-if="detail">
      <template v-if="view === 'reading' && current"
        ><StudyRun
          ref="runView"
          :key="current.id"
          :entry="current"
          :detail="detail"
          :base="base"
          @updated="runs = $event"
      /></template>
      <template v-else>
        <header class="row study-heading">
          <Cover :title="detail.title" />
          <div>
            <small>{{ detail.title }} · 当前目录共 {{ detail.chapters.length }} 章</small>
            <h1>{{ view === 'history' ? '历次报告' : '确认分析范围' }}</h1>
          </div>
        </header>
        <p class="panel" v-if="!detail.source_available">当前副本没有原文，仅可回看已有报告。</p>
        <StudyHistory
          v-if="view === 'history'"
          :runs="runs"
          :templates="templates"
          :disabled="busy"
          @open="openRun"
        />
        <div v-else class="grid two">
          <section class="card stack scope">
            <header class="row between wrap">
              <h2>核对分章 · 共 {{ detail.chapters.length }} 章</h2>
              <button :disabled="busy || !detail.source_available" @click="editing = 'manifest'">
                重新分章
              </button>
            </header>
            <div class="row wrap">
              <label class="row"><input v-model="scope" type="radio" value="all" />全书</label
              ><label class="row"
                ><input v-model="scope" type="radio" value="selected" />手动选章</label
              ><button
                v-if="scope === 'selected'"
                class="right"
                @click="
                  selected =
                    selected.length === detail.chapters.length
                      ? []
                      : detail.chapters.map((c) => c.chapter_key)
                "
              >
                {{ selected.length === detail.chapters.length ? '清空选章' : '全选章节' }}
              </button>
            </div>
            <div class="chapters scroll">
              <label v-for="ch in detail.chapters" :key="ch.id" class="row"
                ><input
                  v-if="scope === 'selected'"
                  type="checkbox"
                  v-model="selected"
                  :value="ch.chapter_key"
                /><BookOpen v-else /><small>{{ String(ch.ordinal).padStart(2, '0') }}</small
                ><span>{{ ch.title }}</span></label
              >
            </div>
            <header class="row between wrap">
              <h2>分析维度</h2>
              <div class="row">
                <button @click="editing = 'template'">自定义分析模板</button
                ><button @click="dimensions = dimensions.length === dims.length ? [] : [...dims]">
                  {{ dimensions.length === dims.length ? '清空维度' : '全选维度' }}
                </button>
              </div>
            </header>
            <label v-if="templates.length"
              >分析模板<select
                :value="template"
                @change="useTemplate(($event.target as HTMLSelectElement).value)"
              >
                <option value="">六项基础分析</option>
                <option v-for="t in templates" :key="t.id" :value="t.id">
                  {{ t.title }} · 第 {{ t.version }} 版
                </option>
              </select></label
            >
            <small v-if="template">已选自定义模板，可额外勾选基础维度。</small>
            <div class="grid dimensions">
              <label class="row" v-for="d in dims" :key="d"
                ><input type="checkbox" v-model="dimensions" :value="d" /><span
                  ><strong>{{ d }}</strong
                  ><small>{{ hints[d] }}</small></span
                ></label
              >
            </div>
          </section>
          <aside class="card stack send">
            <h2>发送前确认</h2>
            <label v-if="models.length"
              >分析模型<select v-model="model">
                <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
              </select></label
            >
            <RouterLink v-else class="outline" to="/models">配置个人模型</RouterLink
            ><small>{{ connection?.endpoint }}</small>
            <div class="row between rule">
              将发送<strong>{{ scope === 'all' ? '全书' : '选章' }} {{ count }} 章</strong>
            </div>
            <p>按章发送原文、分析要求及所选模板，仅分析勾选的范围。费用按实际用量统计。</p>
            <small class="row"><Lock />报告仅自己可见</small>
            <p v-if="prompt" role="status">{{ prompt }}</p>
            <button
              class="primary"
              @click="check"
              :disabled="busy || !detail.source_available || !model || !!prompt"
            >
              <BookOpen />预览拆书范围
            </button>
          </aside>
        </div></template
      ></template
    >
    <Manifest
      v-if="editing === 'manifest'"
      :base="base"
      @close="editing = ''"
      @saved="changed"
    /><Templates
      v-if="editing === 'template'"
      :templates="templates"
      :initial="template"
      @close="editing = ''"
      @saved="templateSaved"
    />
    <Modal v-if="preview" title="确认拆书" @close="!busy && (preview = undefined)"
      ><div class="stack">
        <p>{{ preview.keys.length }} 章 · {{ Object.keys(preview.dims).join('、') }}</p>
        <strong>原文 {{ preview.source_characters }} 个字符</strong>
        <div class="scroll">
          <p v-for="k in preview.keys" :key="k">{{ titles.get(k) }}</p>
          <div v-for="item in requirements" :key="item.name" class="panel">
            <strong>{{ item.name }}</strong>
            <p>{{ preview.dims[item.name] }}</p>
            <p v-if="item.format">输出格式　{{ item.format }}</p>
            <p v-if="item.example">回答示例　{{ item.example }}</p>
          </div>
        </div>
        <p>
          所选章节将发送至 {{ preview.endpoint }} 的 {{ preview.model_name }}，费用按实际用量统计。
        </p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="primary" :disabled="busy" @click="start">确认并开始拆书</button>
      </div></Modal
    >
  </main>
</template>
<style scoped>
.landscape {
  gap: 12px;
}
.landscape h1 {
  font-size: 46px;
}
.landscape p {
  color: var(--ink);
  max-width: 65%;
}
.drop {
  border: 1px dashed #a5b59e;
  min-height: 360px;
  align-items: center;
  justify-content: center;
  background: #e5e9d888;
  text-align: center;
}
.drop svg {
  width: 38px;
  height: 38px;
  color: var(--primary);
}
.drop h2 {
  font-size: 26px;
}
</style>
<style scoped>
.study-heading .cover {
  width: 61px;
  flex: none;
}
.study-heading {
  gap: 19px;
}
.study-heading small {
  display: block;
  margin-bottom: 5px;
}
.scope,
.send {
  padding: clamp(20px, 3vw, 36px);
  gap: 26px;
}
.send {
  align-self: start;
}
.chapters {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(205px, 100%), 1fr));
  gap: 18px;
  border-bottom: 1px solid var(--line);
  padding-bottom: 26px;
  max-height: 38vh;
}
.chapters label {
  overflow-wrap: anywhere;
}
.chapters svg {
  color: var(--primary);
}
.dimensions strong,
.dimensions small {
  display: block;
}
.dimensions strong {
  font-size: 16px;
  color: var(--ink);
}
.dimensions {
  gap: 25px;
}
.dimensions label {
  align-items: start;
}
.dimensions input {
  margin-top: 4px;
}
@media (max-width: 820px) {
  .dimensions,
  .chapters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px 10px;
  }
  .chapters label {
    gap: 5px;
  }
  .chapters small {
    display: none;
  }
  .scope,
  .send {
    gap: 18px;
  }
  .dimensions small {
    font-size: 11px;
  }
  .dimensions label {
    gap: 7px;
  }
  .study-heading h1 {
    font-size: 25px;
  }
}
</style>
