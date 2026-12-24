<script setup lang="ts">
import { computed, ref, watch, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { Plus, Upload, FileText, BookOpen, Sparkles, PenLine } from '@lucide/vue'
import { api, list, upload, useAction, type Book, type S } from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import ResourceAnalysis from './ResourceAnalysis.vue'
import { resolveResourceBook } from './resourceContext'
const props = defineProps<{ books: Book[]; booksReady: boolean }>()
const route = useRoute()
const rows = ref<S['AssetInfo'][]>([]),
  chosen = ref(String(route.query.asset || '')),
  q = ref(''),
  name = ref(''),
  body = ref(''),
  tags = ref(''),
  editing = ref(false),
  creating = ref(false),
  analysis = ref(false),
  input = ref<HTMLInputElement>(),
  info = ref(''),
  bookId = ref('')
const book = computed(() => props.books.find((b) => b.id === bookId.value)),
  grants = ref<string[]>([]),
  loading = ref(false)
const { run, error, busy } = useAction()
const filtered = computed(() =>
  rows.value.filter((r) =>
    [r.title, r.body || '', ...r.tags].some((s) => s.toLowerCase().includes(q.value.toLowerCase())),
  ),
)
function syncBookSelection() {
  const next = resolveResourceBook(
    route.query.book,
    props.books.map((book) => book.id),
    bookId.value,
    props.booksReady,
  )
  bookId.value = next.id
  error.value = next.error
  if (!next.id) grants.value = []
}
watch(() => route.query.book, syncBookSelection)
const asset = computed(() => filtered.value.find((a) => a.id === chosen.value) || filtered.value[0])
const authorized = computed(() => !!asset.value && grants.value.includes(asset.value.id))
watch(() => [props.booksReady, props.books.map((book) => book.id).join(',')], syncBookSelection, { immediate: true })
let seq = 0
watch(
  bookId,
  async (id) => {
    const token = ++seq
    grants.value = []
    if (!id) return
    loading.value = true
    try {
      const items = await list<S['AssetInfo']>('/resources?project_id=' + id)
      if (seq === token) grants.value = items.map((a) => a.id)
    } catch {
      if (seq === token) error.value = '未能核对作品授权，请刷新。'
    } finally {
      if (seq === token) loading.value = false
    }
  },
  { immediate: true },
)
onMounted(() =>
  run(async () => {
    rows.value = await list('/resources')
  }),
)
function update(row: S['AssetInfo']) {
  rows.value = [row, ...rows.value.filter((r) => r.id !== row.id)]
  chosen.value = row.id
  q.value = ''
}
function select(id: string) {
  chosen.value = id
  info.value = error.value = ''
}
function open(a?: S['AssetInfo']) {
  creating.value = !a
  info.value = error.value = ''
  if (a) chosen.value = a.id
  name.value = a?.title || ''
  body.value = a?.body || ''
  tags.value = a?.tags.join('、') || ''
  editing.value = true
}
function save() {
  run(async () => {
    const original = creating.value ? undefined : asset.value
    const payload = {
      title: name.value,
      tags: [
        ...new Set(
          tags.value
            .split(/[,，、]/)
            .map((t) => t.trim())
            .filter(Boolean),
        ),
      ],
      body: original?.body === body.value ? undefined : body.value,
    }
    update(
      await api<S['AssetInfo']>(
        '/resources' + (original ? '/' + original.id : ''),
        original ? 'PATCH' : 'POST',
        payload,
      ),
    )
    editing.value = false
  })
}
function grant(remove: boolean) {
  run(async () => {
    const a = asset.value,
      id = bookId.value
    if (!a || !id || loading.value) return
    await api(
      '/resources/' + a.id + '/grants' + (remove ? '/' + id : ''),
      remove ? 'DELETE' : 'PUT',
      remove ? undefined : { project_id: id },
    )
    if (id === bookId.value) {
      grants.value = remove ? grants.value.filter((k) => k !== a.id) : [...grants.value, a.id]
    }
    editing.value = false
    info.value = remove ? '已撤销本书引用权限' : '已允许该作品引用此资料'
  })
}
function read() {
  const file = input.value?.files?.[0]
  if (!file || !input.value) return
  input.value.value = ''
  run(async () => {
    const created = await upload<S['DocumentInfo']>('/resources/upload', file)
    update({ ...created, kind: 'document', source_label: null, tags: [] })
    info.value = '已导入私人资料，尚未授权任何作品。'
  })
}
function remove() {
  const a = asset.value
  if (!a || !confirm('移除《' + a.title + '》并撤销全部作品引用权限？')) return
  run(async () => {
    await api('/resources/' + a.id, 'DELETE', undefined, '"' + a.lock_version + '"')
    rows.value = rows.value.filter((x) => x.id !== a.id)
    editing.value = false
    info.value = '已移除资料并撤销授权，可在回收站恢复。'
  })
}
</script>
<template>
  <main class="workspace">
    <aside class="rail stack">
      <h2>个人空间</h2>
      <nav class="stack">
        <RouterLink class="item" to="/">作品书架</RouterLink
        ><RouterLink class="item chosen" to="/library">创作资源</RouterLink
        ><RouterLink class="item" to="/stats">创作数据</RouterLink
        ><RouterLink class="item" to="/tasks">任务中心</RouterLink
        ><RouterLink class="item" to="/trash">回收站</RouterLink>
      </nav>
    </aside>
    <section class="stack">
      <header class="row between wrap">
        <h1>创作资源</h1>
        <div class="row wrap">
          <input
            v-if="!busy"
            type="file"
            hidden
            accept=".pdf,.docx,.md,.txt,.markdown"
            ref="input"
            @change="read"
          /><button class="outline" @click="input?.click()" :disabled="busy"><Upload />导入文档</button
          ><button class="primary" @click="open()" :disabled="busy"><Plus />新建手记</button>
        </div>
      </header>
      <nav class="tabs">
        <span class="active">个人素材</span><RouterLink to="/study"><BookOpen />拆书</RouterLink>
      </nav>
      <p v-if="info" aria-live="polite" role="status">{{ info }}</p>
      <p v-if="error && !editing" role="alert" class="error">{{ error }}</p>
      <div class="grid side">
        <aside class="card stack">
          <h3>资料 · {{ rows.length }}</h3>
          <input
            type="search"
            aria-label="搜索手记与资料"
            placeholder="搜索标题、原文或标签"
            v-model.trim="q"
          />
          <div class="items">
            <button
              v-for="a in filtered"
              :key="a.id"
              class="item"
              :class="{ chosen: asset?.id === a.id }"
              :disabled="busy"
              @click="select(a.id)"
            >
              <FileText /><span class="cut">{{ a.title }}</span>
            </button>
          </div>
          <small>支持文字 PDF、DOCX、Markdown 与 TXT。</small>
        </aside>
        <section class="card stack" v-if="asset">
          <header class="row between wrap">
            <h2>{{ asset.title }}</h2>
            <button @click="open(asset)" :disabled="busy"><PenLine />编辑资料</button>
          </header>
          <div class="row wrap">
            <small>{{ asset.kind === 'document' ? '导入文档' : '私人手记' }}</small
            ><span v-for="t in asset.tags" :key="t" class="badge">{{ t }}</span>
          </div>
          <article class="prose scroll">{{ asset.body }}</article>
          <div v-if="book" class="stack rule">
            <h3>作品授权</h3>
            <label
              >选择作品<select v-model="bookId" :disabled="busy">
                <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
              </select></label
            >
            <div class="row between wrap">
              <span>{{
                loading ? '正在核对授权' : authorized ? '该作品可以引用' : '尚未授权该作品'
              }}</span
              ><button :disabled="loading || busy" @click="grant(authorized)">
                {{ authorized ? '撤销引用' : '授权引用' }}
              </button>
            </div>
            <button v-if="authorized" class="primary right" :disabled="busy" @click="analysis = true">
              <Sparkles />整理资料与剧情候选
            </button>
          </div>
        </section>
        <p v-else-if="!busy" class="empty">
          {{ rows.length ? '没有找到相关资料。' : '导入资料或新建手记，之后可按作品授权引用。' }}
        </p>
      </div>
    </section>
  </main>
  <Modal v-if="editing" title="私有手记" @close="!busy && (editing = false)"
    ><form class="stack" @submit.prevent="save">
      <label>标题<input v-model.trim="name" required maxlength="200" /></label
      ><label>手记正文<textarea v-model="body" required rows="7" /></label
      ><label>标签<input v-model="tags" placeholder="用顿号分隔" /></label>
      <div class="row between">
        <button v-if="!creating" type="button" class="danger" @click="remove" :disabled="busy">
          移除资料</button
        ><button class="primary right" :disabled="busy">保存手记</button>
      </div>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
    </form></Modal
  >
  <ResourceAnalysis
    v-if="analysis && asset && book"
    :asset="asset"
    :book="book"
    @close="analysis = false"
    @updated="update"
  />
</template>
<style scoped>
.grid {
  align-items: start;
}
.items {
  overflow: auto;
  max-height: 55vh;
}
.items button {
  padding: 12px;
  max-width: 100%;
  width: 100%;
}
.item {
  gap: 6px;
}
.items .cut {
  display: block;
  text-align: left;
  min-width: 0;
  flex: 1;
}
h2,
.badge {
  overflow-wrap: anywhere;
}
.scroll {
  max-height: 42vh;
}
</style>
