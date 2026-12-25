<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  Check,
  Eye,
  Lock,
  Send,
  ArrowLeft,
  ArrowRight,
  MessageCircle,
  Settings2,
  Unlock,
} from '@lucide/vue'
import { modelTitle, api, branch, project, taskLabels, useAction, type Book, type S } from '../../shared/http'
import { useTask } from '../story/useTask'
import Modal from '../../shared/Modal.vue'
import type { Plan } from './planning'
import { usePlanningModels } from './usePlanningModels'
const props = defineProps<{
  book: Book
  items: Plan[]
  ready: boolean
  refresh: () => Promise<Plan[]>
}>()
const allowed = defineModel<boolean>('allowed', { required: true })
const emit = defineEmits<{ working: [value: boolean] }>()
const { run, busy, error } = useAction()
const {
  connections,
  model,
  target,
  issue: modelIssue,
  loading,
  reload,
  accountAllowed,
} = usePlanningModels()
const question = ref(''),
  showTools = ref(false),
  selected = ref(''),
  preview = ref(false),
  consent = ref(false),
  taskId = ref(''),
  info = ref('')
const choices = computed(() =>
  props.items.filter(
    (a) =>
      a.mode === 'dialogue' && a.proposal.direction && ['pending', 'accepted'].includes(a.status),
  ),
)
const rounds = computed(() => {
  const seen = new Map<string, Plan[]>()
  for (const item of choices.value) {
    const key = String(item.proposal.task_id ?? item.id)
    const group = seen.get(key) ?? []
    group.push(item)
    seen.set(key, group)
  }
  return Array.from(seen, ([id, items]) => ({
    id,
    question: items[0].proposal.question,
    items: items.sort((a, b) => Number(a.proposal.direction) - Number(b.proposal.direction)),
  }))
})
const sources = computed(() =>
  props.items.filter(
    (i) =>
      ['free', 'wizard', 'dialogue'].includes(i.mode) &&
      ['pending', 'accepted'].includes(i.status) &&
      i.proposal.body,
  ),
)
const source = computed(() => sources.value.find((i) => i.id === selected.value))
const { task, failure, monitor } = useTask(
  () => branch(props.book),
  async (t) => {
    if (t.status === 'completed') await props.refresh()
    return () => {}
  },
)
const running = computed(
  () => !!taskId.value && (!task.value || ['running', 'queued'].includes(task.value.status)),
)
const inactive = computed(
  () => busy.value || running.value || !!failure.value || task.value?.status === 'uncertain',
)
const dirty = computed(() => !!question.value.trim())
const canPreview = computed(() => props.ready && dirty.value && !inactive.value)
const canSend = computed(
  () => canPreview.value && !modelIssue.value && (allowed.value || consent.value),
)
defineExpose({ dirty })
async function models() {
  consent.value = false
  await reload()
  const settings = await api<S['BookSettings']>(project(props.book))
  allowed.value = settings.external_allowed
  await props.refresh()
}
function check() {
  if (!canPreview.value) return
  error.value = info.value = ''
  preview.value = true
}
function directSend(event?: KeyboardEvent) {
  if (preview.value || event?.isComposing || event?.repeat || event?.keyCode === 229) return
  send()
}
let pending: { signature: string; key: string } | undefined
function send() {
  const t = target.value
  if (!canSend.value || !t) return
  run(async () => {
    info.value = ''
    const body: S['Plan'] = {
      mode: 'dialogue',
      body: question.value.trim(),
      title: '策划讨论',
      model_profile_id: t.profile.id,
      discussion: {
        endpoint_version: t.connection.endpoint_version,
        profile_version: t.profile.lock_version,
        source: source.value
          ? { id: source.value.id, lock_version: source.value.lock_version }
          : null,
      },
    }
    emit('working', true)
    try {
      const book = props.book
      if (!allowed.value) {
        await api(project(book), 'PATCH', { external_allowed: true })
        allowed.value = true
        consent.value = false
      }
      // 回执丢失后，即使关闭再打开预览，同一轮手动核对仍使用原键。
      const signature = JSON.stringify(body)
      if (pending?.signature !== signature) pending = { signature, key: crypto.randomUUID() }
      const result = await api<S['PlanningResult']>(
        branch(book) + '/outline-proposals',
        'POST',
        body,
        undefined,
        pending.key,
      )
      if (!('task_id' in result)) throw Error('没有收到策划任务，请先核对任务记录。')
      pending = undefined
      taskId.value = result.task_id
      question.value = selected.value = ''
      preview.value = false
      await monitor(result.task_id)
    } finally {
      emit('working', false)
    }
  })
}
function decide(item: Plan, action: 'lock' | 'unlock' | 'accept') {
  run(async () => {
    info.value = ''
    await api(branch(props.book) + '/outline-proposals/' + item.id + '/decisions', 'POST', {
      action,
    })
    await props.refresh()
    info.value =
      action === 'accept' ? '已采纳至故事大纲' : action === 'lock' ? '已锁定备选' : '已解除锁定'
  })
}
</script>
<template>
  <div class="discussion" :class="{ tools: showTools }">
    <section class="card stack chat">
      <header class="row between">
        <h2 class="row"><MessageCircle />策划对话</h2>
        <RouterLink v-if="taskId" :to="'/tasks?book=' + book.id">查看任务</RouterLink>
        <button class="mobile" @click="showTools = true"><Settings2 />模型与草案</button>
      </header>
      <div class="rounds stack" tabindex="0" role="log" aria-label="对话内容">
        <p v-if="!rounds.length" class="intro">
          写下一句灵感，比较三种发展方向。只有你采纳的方案才会进入故事大纲。
        </p>
        <article v-for="round in rounds" :key="round.id" class="stack">
          <p class="question">{{ round.question }}</p>
          <div
            v-for="item in round.items"
            :key="item.id"
            class="choice stack"
            :class="{ picked: selected === item.id }"
          >
            <header class="row between">
              <h3>{{ item.proposal.title }}</h3>
              <small v-if="item.status === 'accepted'" class="badge">已采纳</small>
              <button
                v-else
                :aria-label="(item.locked ? '解锁' : '锁定') + item.proposal.title"
                :disabled="inactive"
                @click="decide(item, item.locked ? 'unlock' : 'lock')"
              >
                <Lock v-if="item.locked" /><Unlock v-else />
              </button>
            </header>
            <p class="prose">{{ item.proposal.body }}</p>
            <div class="row wrap">
              <button
                :disabled="inactive"
                :aria-label="(selected === item.id ? '取消引用' : '引用') + item.proposal.title"
                @click="selected = selected === item.id ? '' : item.id"
              >
                {{ selected === item.id ? '取消引用' : '引用并追问' }}
              </button>
              <button
                v-if="item.status === 'pending' && !item.locked"
                class="right"
                :aria-label="'采用' + item.proposal.title"
                @click="decide(item, 'accept')"
                :disabled="inactive"
              >
                <Check />采用此方向
              </button>
            </div>
          </div>
        </article>
      </div>
      <form class="stack" @submit.prevent="directSend()">
        <small role="status" v-if="info">{{ info }}</small>
        <div v-if="taskId && (failure || task?.status !== 'completed')" class="row wrap progress">
          <small role="status"
            >策划任务 ·
            {{ task ? taskLabels[task.status] : failure ? '进度读取失败' : '正在读取进度…' }}</small
          >
          <button type="button" :disabled="busy" @click="run(() => monitor(taskId))">
            刷新进度
          </button>
          <p v-if="task?.status === 'failed'">
            策划任务未完成。请检查模型连接及返回格式，已保存的备选不受影响。
          </p>
        </div>
        <p v-if="failure || (error && !preview)" class="error" role="alert">
          {{ failure || error }}
        </p>
        <label v-if="sources.length" class="row reference"
          >本轮参考<select v-model="selected" :disabled="inactive">
            <option value="">不附带历史内容</option>
            <option v-for="item in sources" :key="item.id" :value="item.id">
              {{ item.proposal.title }} · {{ String(item.proposal.body).slice(0, 22) }}
            </option>
          </select></label
        >
        <textarea
          aria-label="本轮问题"
          v-model="question"
          rows="2"
          maxlength="20000"
          placeholder="提出一个故事设想，或指定一个方向继续讨论"
          @keydown.ctrl.enter.prevent="directSend"
          @keydown.meta.enter.prevent="directSend"
          :disabled="busy"
        />
        <label v-if="!preview && !allowed && !modelIssue" class="row">
          <input type="checkbox" v-model="consent" :disabled="inactive" />允许本书使用外部模型
        </label>
        <small v-if="modelIssue" class="row wrap" role="status">
          {{ modelIssue }}
          <button v-if="!loading" class="mobile" @click="showTools = true" type="button">
            查看设置
          </button>
        </small>
        <div class="row between actions">
          <small class="send-hint">只发送本轮问题和指定参考。</small>
          <small v-if="target" class="mobile cut" :title="target.connection.endpoint"
            >{{ target.connection.name }} · {{ modelTitle(target.profile) }}</small
          >
          <div class="row right">
            <button type="button" :disabled="!canPreview" @click="check"><Eye />预览</button>
            <button
              type="submit"
              class="primary"
              :disabled="!canSend"
              title="发送（Ctrl / ⌘ + Enter）"
            >
              <Send />发送
            </button>
          </div>
        </div>
      </form>
    </section>
    <aside class="stack">
      <button class="mobile" @click="showTools = false"><ArrowLeft />返回对话</button>
      <section class="card stack">
        <header class="row between">
          <h2>策划模型</h2>
          <button @click="run(models)" :disabled="busy || running || loading">刷新模型</button>
        </header>
        <select
          v-if="connections.length"
          v-model="model"
          aria-label="策划模型"
          @change="consent = false"
          :disabled="inactive"
        >
          <option v-for="t in connections" :key="t.profile.id" :value="t.profile.id">
            {{ t.connection.name }} · {{ modelTitle(t.profile) }}
          </option>
        </select>
        <small v-if="target">{{ target.connection.endpoint }}</small>
        <RouterLink v-if="accountAllowed === false" to="/account" target="_blank" rel="noopener"
          >账号外发设置</RouterLink
        >
        <RouterLink v-else-if="modelIssue && !loading" to="/models" target="_blank" rel="noopener"
          >配置模型连接</RouterLink
        >
      </section>
      <slot />
    </aside>
  </div>
  <Modal v-if="preview" title="核对本轮发送内容" @close="!busy && (preview = false)"
    ><div class="stack">
      <strong v-if="target"
        >{{ target.connection.name }} · {{ modelTitle(target.profile) }} ·
        {{ target.connection.endpoint }}</strong
      >
      <div v-if="modelIssue" class="panel">
        <p role="status">{{ modelIssue }}</p>
        <div class="row between wrap">
          <RouterLink v-if="accountAllowed === false" to="/account" target="_blank" rel="noopener"
            >账号外发设置</RouterLink
          >
          <RouterLink v-else-if="accountAllowed" to="/models" target="_blank" rel="noopener"
            >配置模型连接</RouterLink
          >
          <button :disabled="busy || loading" @click="run(models)">刷新模型</button>
        </div>
      </div>
      <div class="scroll stack">
        <p class="prose">{{ question.trim() }}</p>
        <div v-if="source" class="panel">
          <small>仅引用此方案</small>
          <p class="prose">{{ source.proposal.body }}</p>
        </div>
      </div>
      <small>本次请求生成三套策划备选。不会自动采纳或生成章节，费用只统计。</small>
      <label v-if="!allowed && !modelIssue" class="row"
        ><input type="checkbox" v-model="consent" :disabled="busy" />允许本书使用外部模型</label
      >
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <button class="primary" @click="send" :disabled="!canSend">
        确认发送<ArrowRight />
      </button></div
  ></Modal>
</template>
<style scoped>
.discussion {
  display: grid;
  grid-template-columns: minmax(0, 1fr) clamp(270px, 24vw, 348px);
  grid-template-rows: minmax(0, 1fr);
  gap: 16px;
  flex: 1;
  min-height: 0;
}
.mobile {
  display: none;
}
.chat {
  min-width: 0;
  padding: 0;
  gap: 0;
  background: var(--paper);
  overflow: hidden;
}
.chat > header {
  padding: 12px 20px;
  border-bottom: 1px solid var(--line);
}
.chat h2 {
  font-size: 20px;
}
.rounds {
  min-height: 0;
  flex: 1;
  padding: 18px 22px;
  overflow: auto;
  overscroll-behavior: contain;
}
.intro {
  margin: auto;
  max-width: 28em;
  text-align: center;
  line-height: 1.9;
  font-size: 16px;
}
.rounds article {
  gap: 12px;
}
.question {
  padding: 14px 20px;
  background: #e1e7d8;
  color: var(--ink);
  border-radius: 18px 18px 3px 18px;
  align-self: end;
  max-width: 91%;
  white-space: pre-wrap;
}
.choice {
  padding: 16px 22px;
  border: 1px solid var(--line);
  border-radius: 16px;
  gap: 7px;
}
.choice h3 {
  font-size: 18px;
}
.choice .prose {
  line-height: 1.65;
  font-size: 16px;
}
.choice.picked {
  background: #dde7d7;
  border-color: var(--primary);
}
.discussion form {
  padding: 12px 22px;
  border-top: 1px solid var(--line);
  gap: 8px;
  max-height: 48dvh;
  overflow: auto;
}
.reference {
  white-space: nowrap;
  font-size: 13px;
}
.reference select {
  min-height: 34px;
  padding: 5px 10px;
  text-overflow: ellipsis;
}
.discussion textarea {
  font-size: 16px;
  line-height: 1.6;
  max-height: min(16dvh, 150px);
  field-sizing: content;
  resize: none;
  flex: none;
}
.actions .right {
  flex: none;
}
.actions .primary {
  padding: 6px 16px;
  min-height: 34px;
}
.actions .cut {
  display: none;
}
.discussion aside {
  min-width: 0;
  overflow: auto;
  overscroll-behavior: contain;
}
.discussion label {
  min-width: 0;
}
.discussion aside > .card {
  gap: 10px;
  padding: 18px;
}
@media (max-width: 1020px) {
  .discussion {
    grid-template-columns: minmax(0, 1fr);
  }
  .discussion:not(.tools) aside,
  .discussion.tools .chat,
  .send-hint {
    display: none;
  }
  .actions .cut {
    display: block;
  }
  .mobile {
    display: inline-flex;
  }
  aside > button {
    align-self: start;
  }
}
@media (max-width: 640px) {
  .chat > header,
  .discussion form {
    padding: 8px 12px;
    gap: 6px;
  }
  .chat h2 {
    font-size: 17px;
  }
  .chat > header svg,
  .actions button:not(.primary) svg {
    display: none;
  }
  .rounds,
  .choice {
    padding: 12px;
  }
  .discussion textarea {
    padding: 7px 10px;
  }
}
</style>
