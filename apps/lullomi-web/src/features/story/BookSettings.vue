<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { Check, ChevronRight, ShieldCheck, BookOpen } from '@lucide/vue'
import { api, profiles, project, useAction, type S } from '../../shared/http'
import { session } from '../../shared/session'
import { languages, serialStates, coverData } from '../books/identity'
import CoverPicker from '../books/CoverPicker.vue'
import Automatic from '../ai/Automatic.vue'
import MemoryPolicy from './MemoryPolicy.vue'
const props = defineProps<{ book: S['BookSettings'] }>()
const emit = defineEmits<{ saved: [S['BookSettings']] }>()
const tabs = {
  basic: '基础信息',
  automatic: '自动调用',
  memory: '记忆策略',
  models: '模型绑定',
  privacy: '隐私',
}
const tab = ref<keyof typeof tabs>('basic')
const { busy, error, run } = useAction(),
  notice = ref(''),
  reading = ref(false)
const models = ref<Awaited<ReturnType<typeof profiles>>>([])
const mode = ref(''),
  policies: Record<string, string> = { strict: '严谨', balanced: '平衡', automatic: '自动' }
const consent = session().me?.preferences.external_allowed !== false
const title = ref(props.book.title),
  genre = ref(props.book.genre || ''),
  synopsis = ref(props.book.synopsis || '')
const cover = ref<string | null>(),
  language = ref(props.book.language),
  status = ref(props.book.status)
const target = ref<number | ''>(props.book.word_target ?? '')
const writer = ref(props.book.writer_model_id || ''),
  review = ref(props.book.review_model_id || '')
const allowed = ref(props.book.external_allowed)
const policyLabel = computed(() =>
  Object.values(props.book.auto_trigger.overrides).every((v) => v === 'inherit')
    ? '跟随个人设置'
    : '本书单独设置',
)
const unavailable = (id: string) => !!id && !models.value.some((m) => m.id === id)
function modelTitle(id: string) {
  return models.value.find((m) => m.id === id)?.title || (id ? '原连接不可用' : '跟随个人设置')
}
const changes = computed(() => {
  const b = props.book,
    fields: S['BookChanges'] = {}
  if (title.value.trim() !== b.title) fields.title = title.value.trim()
  if ((genre.value.trim() || null) !== b.genre) fields.genre = genre.value.trim() || null
  if ((synopsis.value.trim() || null) !== b.synopsis)
    fields.synopsis = synopsis.value.trim() || null
  if (language.value !== b.language) fields.language = language.value as keyof typeof languages
  if (status.value !== b.status) fields.status = status.value as keyof typeof serialStates
  if ((target.value === '' ? null : target.value) !== b.word_target)
    fields.word_target = target.value === '' ? null : target.value
  if (cover.value !== undefined && (cover.value || b.cover_id))
    fields.cover_base64 = coverData(cover.value)
  if ((writer.value || null) !== b.writer_model_id) fields.writer_model_id = writer.value || null
  if ((review.value || null) !== b.review_model_id) fields.review_model_id = review.value || null
  if (allowed.value !== b.external_allowed) fields.external_allowed = allowed.value
  return fields
})
const dirty = computed(() => !!Object.keys(changes.value).length)
const mayLeave = () => !dirty.value || confirm('作品设置还未保存，确定放弃修改？')
onBeforeRouteLeave(mayLeave)
onBeforeRouteUpdate((to) => to.query.tab === 'settings' || mayLeave())
watch(
  [title, genre, synopsis, status, language, target, cover, writer, review, allowed],
  () => {
    notice.value = ''
  },
  { flush: 'sync' },
)
async function loadPolicy() {
  const result = await api<S['MemoryPolicies']>(project(props.book) + '/memory-policy')
  mode.value = result.items.find((item) => item.fact_kind === 'general')?.mode || 'balanced'
}
onMounted(() =>
  run(async () => {
    models.value = await profiles()
    await loadPolicy()
  }),
)
function automaticSaved(next: S['BookSettings']) {
  emit('saved', next)
  notice.value = '自动调用设置已保存'
}
function save() {
  run(async () => {
    if (!dirty.value || reading.value) return
    if (
      !title.value.trim() ||
      (target.value !== '' && (!Number.isSafeInteger(target.value) || target.value < 1))
    )
      throw Error('请在基础信息中检查书名和完本目标。')
    const next = await api<S['BookSettings']>(
      project(props.book),
      'PATCH',
      changes.value,
      '"' + props.book.lock_version + '"',
    )
    cover.value = undefined
    title.value = next.title
    genre.value = next.genre || ''
    synopsis.value = next.synopsis || ''
    emit('saved', next)
    notice.value = '设置已保存'
  })
}
</script>
<template>
  <nav class="tabs" aria-label="作品设置栏目">
    <button
      v-for="(name, key) in tabs"
      :key="key"
      :class="{ active: key === tab }"
      :aria-pressed="tab === key"
      :disabled="busy || reading"
      @click="tab = key"
    >
      {{ name }}
    </button>
  </nav>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <p v-if="notice" role="status" class="panel">{{ notice }}</p>
  <form class="stack" @submit.prevent="save" v-if="!['automatic', 'memory'].includes(tab)">
    <div class="grid columns">
      <section v-if="tab === 'basic'" class="stack card">
        <h2>作品资料</h2>
        <div class="identity">
          <CoverPicker
            v-model="cover"
            :title="title"
            :cover-id="book.cover_id"
            :disabled="busy || reading"
            @reading="reading = $event"
          />
          <label>书名<input required maxlength="200" v-model="title" :disabled="busy" /></label>
        </div>
        <div class="grid">
          <label
            >题材<input
              v-model="genre"
              maxlength="100"
              placeholder="填写题材"
              :disabled="busy" /></label
          ><label
            >连载状态<select v-model="status" :disabled="busy">
              <option v-for="(name, key) in serialStates" :key="key" :value="key">
                {{ name }}
              </option>
            </select></label
          >
        </div>
        <label
          >简介<textarea
            v-model="synopsis"
            rows="4"
            :disabled="busy"
            placeholder="写下故事的起点…"
          />
        </label>
        <div class="grid">
          <label
            >完本目标<input
              v-model.number="target"
              type="number"
              step="1"
              min="1"
              placeholder="目标字数，留空取消"
              :disabled="busy"
          /></label>
          <label
            >创作语言<select v-model="language" :disabled="busy">
              <option v-for="(name, key) in languages" :key="key" :value="key">{{ name }}</option>
            </select></label
          >
        </div>
      </section>
      <section v-else-if="tab === 'models'" class="stack card">
        <h2>本书默认模型</h2>
        <label
          >默认主笔模型<select v-model="writer" :disabled="busy">
            <option value="">跟随个人设置</option>
            <option v-if="unavailable(writer)" :value="writer" disabled>原连接不可用</option>
            <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
          </select></label
        >
        <label
          >默认审稿模型<select v-model="review" :disabled="busy">
            <option value="">跟随个人设置</option>
            <option v-if="unavailable(review)" :value="review" disabled>原连接不可用</option>
            <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
          </select></label
        >
        <p>
          进入写作台时，手动生成和单章审稿会分别预选这里的模型。临时改选只在本次写作中生效。自动调用和工作流节点沿用各自的设置。
        </p>
        <RouterLink class="outline" to="/models">管理个人模型<ChevronRight /></RouterLink>
      </section>
      <section v-else class="stack card">
        <h2>作品隐私</h2>
        <label class="row"
          ><input type="checkbox" v-model="allowed" :disabled="busy" />允许本书使用外部模型</label
        >
        <p>
          开启后，模型可以接收获准的本章正文和资料。关闭后仍可手写、保存、检索和导出。已经发出的请求无法撤回。
        </p>
        <p v-if="!consent" class="panel">账号已禁止外发，作品授权不能覆盖账号限制。</p>
        <RouterLink to="/account" class="outline"><ShieldCheck />核对账号权限</RouterLink>
      </section>
      <aside class="stack card">
        <h2>本书当前策略</h2>
        <button class="policy" type="button" @click="tab = 'memory'">
          <strong>记忆审核</strong><span>{{ policies[mode] || '读取中' }}</span
          ><ChevronRight />
        </button>
        <button class="policy" type="button" @click="tab = 'automatic'">
          <strong>AI 自动调用</strong><span>{{ policyLabel }}</span
          ><ChevronRight />
        </button>
        <button class="policy" type="button" @click="tab = 'models'">
          <strong>主笔连接</strong><span>{{ modelTitle(book.writer_model_id || '') }}</span
          ><ChevronRight />
        </button>
        <button class="policy" type="button" @click="tab = 'privacy'">
          <strong>作品外发</strong
          ><span>{{ book.external_allowed && consent ? '已允许' : '已关闭' }}</span
          ><ChevronRight />
        </button>
        <RouterLink :to="'/book/' + book.id + '/write'"><BookOpen />返回写作台</RouterLink>
      </aside>
    </div>
  </form>
  <Automatic v-else-if="tab === 'automatic'" :book="book" @saved="automaticSaved" />
  <section class="stack card" v-else>
    <h2>记忆审核</h2>
    <MemoryPolicy :book="book" @saved="run(loadPolicy)" />
    <p>自动提取与审核方式分别设置。重大变化、冲突和依据不足的记忆都需要你逐条处理。</p>
  </section>
  <div v-if="dirty || !['automatic', 'memory'].includes(tab)" class="row wrap save">
    <small v-if="dirty">作品资料、模型与隐私修改将在保存后生效</small
    ><button
      type="button"
      class="primary right"
      :disabled="busy || reading || !dirty"
      @click="save"
    >
      <Check />保存修改
    </button>
  </div>
</template>
<style scoped>
.columns {
  grid-template-columns: minmax(0, 1.45fr) minmax(270px, 1fr);
  align-items: start;
}
.identity {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 18px;
}
.identity label {
  flex: 1 1 150px;
  min-width: 0;
}
.policy {
  border-bottom: 1px solid var(--line);
  border-radius: 0;
  padding: 14px 0;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) 18px;
  align-items: center;
  gap: 10px;
  text-align: left;
}
.policy span {
  color: var(--muted);
  text-align: right;
  overflow-wrap: anywhere;
  font-size: 13px;
}
.policy svg {
  width: 16px;
}
.card {
  min-width: 0;
}
.save {
  border-top: 1px solid var(--line);
  padding: 10px 0;
  background: var(--desk);
}
label {
  min-width: 0;
}
select {
  max-width: 100%;
}
.tabs {
  max-width: 100%;
}
@media (max-width: 1050px) {
  .columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
