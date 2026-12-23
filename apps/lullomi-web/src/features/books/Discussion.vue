<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { Check, Lock, Send, ArrowRight, MessageCircle, Unlock } from '@lucide/vue'
import { api, branch, project, taskLabels, useAction, type Book, type S } from '../../shared/http'
import { useTask } from '../story/useTask'
import Modal from '../../shared/Modal.vue'
import type { Plan } from './planning'
const props = defineProps<{
  book?: Book
  items: Plan[]
  allowed: boolean
  ready: boolean
  prepare: () => Promise<Book>
  refresh: () => Promise<Plan[]>
}>()
const emit = defineEmits<{ authorized: []; working: [value: boolean] }>()
const { run, busy, error } = useAction()
const links = ref<S['ConnectionInfo'][]>([]),
  model = ref(''),
  question = ref(''),
  selected = ref(''),
  preview = ref(false),
  consent = ref(false),
  info = ref('')
const connections = computed(() =>
  links.value.flatMap((c) => c.profiles.map((p) => ({ profile: p, connection: c }))),
)
const target = computed(() => connections.value.find((t) => t.profile.id === model.value))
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
  () => branch(props.book!),
  async (t) => {
    if (t.status === 'completed') await props.refresh()
    return () => {}
  },
)
const running = computed(() => ['running', 'queued'].includes(task.value?.status || ''))
const inactive = computed(
  () => busy.value || running.value || !!failure.value || task.value?.status === 'uncertain',
)
const dirty = computed(() => !!question.value.trim())
defineExpose({ dirty })
async function models() {
  const data = await api<S['ConnectionInfoPage']>('/connections')
  links.value = data.items
  if (!target.value) model.value = connections.value[0]?.profile.id || ''
  if (props.book) await props.refresh()
}
onMounted(() => run(models))
let key = ''
function check() {
  if (!target.value || !question.value.trim() || inactive.value || !props.ready) return
  key = crypto.randomUUID()
  consent.value = false
  error.value = info.value = ''
  preview.value = true
}
function send() {
  run(async () => {
    const t = target.value!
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
    if (!props.allowed && !consent.value) throw Error('请确认本书外发权限。')
    emit('working', true)
    try {
      const book = await props.prepare()
      if (!props.allowed) {
        await api(project(book), 'PATCH', { external_allowed: true })
        emit('authorized')
      }
      const result = await api<S['PlanningResult']>(
        branch(book) + '/outline-proposals',
        'POST',
        body,
        undefined,
        key,
      )
      if (!('task_id' in result)) throw Error('没有收到策划任务，请先核对任务记录。')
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
    await api(branch(props.book!) + '/outline-proposals/' + item.id + '/decisions', 'POST', {
      action,
    })
    await props.refresh()
    info.value =
      action === 'accept' ? '已采纳至故事大纲' : action === 'lock' ? '已锁定备选' : '已解除锁定'
  })
}
</script>
<template>
  <div class="grid two discussion">
    <section class="card stack">
      <header class="row between wrap">
        <h2 class="row"><MessageCircle />策划对话</h2>
        <button @click="run(models)" :disabled="busy || running">刷新模型</button>
      </header>
      <p role="status" v-if="info">{{ info }}</p>
      <div class="rounds stack scroll" v-if="rounds.length">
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
      <p v-else>写下一句灵感，比较三种发展方向。只有你采纳的方案才会进入故事大纲。</p>
      <div v-if="task" class="row wrap panel">
        <small>策划任务 · {{ taskLabels[task.status] }}</small
        ><button :disabled="busy" @click="monitor(task.id)">刷新进度</button>
        <RouterLink v-if="book" :to="'/tasks?book=' + book.id">查看任务</RouterLink>
        <p v-if="task.status === 'failed'">
          策划任务未完成。请检查模型连接及返回格式，已保存的备选不受影响。
        </p>
      </div>
      <p v-if="failure || (error && !preview)" class="error" role="alert">{{ failure || error }}</p>
      <form class="stack" @submit.prevent="check">
        <label v-if="sources.length"
          >本轮参考<select v-model="selected" :disabled="inactive">
            <option value="">不附带历史内容</option>
            <option v-for="item in sources" :key="item.id" :value="item.id">
              {{ item.proposal.title }} · {{ String(item.proposal.body).slice(0, 22) }}
            </option>
          </select></label
        >
        <label
          >本轮问题<textarea
            v-model="question"
            rows="3"
            maxlength="20000"
            placeholder="提出一个故事设想，或指定一个方向继续讨论"
            :disabled="busy"
          />
        </label>
        <div class="row between wrap">
          <small>只发送本轮问题和指定参考。</small
          ><button class="primary" :disabled="inactive || !ready || !question.trim() || !target">
            <Send />预览发送
          </button>
        </div>
      </form>
    </section>
    <aside class="stack">
      <section class="card stack">
        <h2>策划模型</h2>
        <select
          v-if="connections.length"
          v-model="model"
          aria-label="策划模型"
          :disabled="inactive"
        >
          <option v-for="t in connections" :key="t.profile.id" :value="t.profile.id">
            {{ t.connection.name }} · {{ t.profile.model_name }}
          </option>
        </select>
        <small v-if="target">{{ target.connection.endpoint }}</small><RouterLink v-else to="/models"
          >配置模型连接</RouterLink
        >
      </section>
      <slot />
    </aside>
  </div>
  <Modal v-if="preview && target" title="核对本轮发送内容" @close="!busy && (preview = false)"
    ><div class="stack">
      <strong>{{ target.profile.model_name }} · {{ target.connection.endpoint }}</strong>
      <div class="scroll stack">
        <p class="prose">{{ question }}</p>
        <div v-if="source" class="panel">
          <small>仅引用此方案</small>
          <p class="prose">{{ source.proposal.body }}</p>
        </div>
      </div>
      <small>本次请求生成三套策划备选。不会自动采纳或生成章节，费用只统计。</small>
      <label v-if="!allowed" class="row"
        ><input type="checkbox" v-model="consent" :disabled="busy" />允许本书使用外部模型</label
      >
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <button class="primary" @click="send" :disabled="busy || (!allowed && !consent)">
        确认发送<ArrowRight />
      </button></div
  ></Modal>
</template>
<style scoped>
.discussion {
  align-items: start;
}
.rounds {
  padding-right: 5px;
  max-height: 51vh;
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
  padding-top: 16px;
  border-top: 1px solid var(--line);
}
.discussion label {
  min-width: 0;
}
.discussion aside > .card {
  gap: 10px;
}
@media (max-width: 640px) {
  .choice {
    padding: 13px;
  }
  .discussion .card {
    padding: 16px;
  }
}
</style>
