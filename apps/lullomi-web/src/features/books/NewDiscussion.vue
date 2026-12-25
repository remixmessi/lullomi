<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight,
  Check,
  Lock,
  MessageCircle,
  ArrowDown,
  Eye,
  PanelLeft,
  Maximize2,
  Minimize,
  NotebookPen,
  Search,
  Settings2,
  X,
  Send,
  Unlock,
  Square,
  GitBranch,
  Copy,
  ListPlus,
  Minimize2,
  RotateCcw,
  Trash2,
} from '@lucide/vue'
import { modelTitle, api, message, Problem, taskLabels, useAction, type Book, type S } from '../../shared/http'
import { follow } from '../../shared/events'
import DiscussionSessions from './DiscussionSessions.vue'
import DiscussionChoices from './DiscussionChoices.vue'
import Modal from '../../shared/Modal.vue'
import { checkpoint, steps, type Guide } from './planning'
import { languages } from './identity'
import { usePlanningModels } from './usePlanningModels'

const props = defineProps<{
  metadata: {
    title: string
    genre?: string
    synopsis?: string
    language: string
    cover_base64?: string
  }
  guide: Guide
}>()
const emit = defineEmits<{
  working: [value: boolean]
  created: [book: Book]
}>()
const path = '/me/book-discussions'
const route = useRoute(),
  router = useRouter()
const { model, connections, target, issue, loading, reload, accountAllowed } = usePlanningModels()
const { busy, error, run } = useAction()
const wideScreen = window.matchMedia('(min-width: 1021px)')
const wide = ref(wideScreen.matches)
function changeWidth() {
  wide.value = wideScreen.matches
  if (wide.value && panel.value === 'sessions' && !focused.value) panel.value = ''
}
const sidebar = ref(true)
const removed = ref<string[]>([])
const removal = ref<S['ConversationSummary']>()
const removeError = ref('')
const mustRefresh = ref(false)
const stopping = computed(() =>
  ['queued', 'running', 'paused'].includes(removal.value?.status || ''),
)
let removalKey = ''
const sessionProps = computed(() => ({
  current: forkOrigin.value ? '' : id.value,
  busy: busy.value,
  status: status.value,
  removed: removed.value,
  queueVersion: detail.value?.queue_version,
  unsent: Array.from(scratch.value.keys()),
}))
const panel = ref<'sessions' | 'settings' | 'draft' | ''>('')
const focused = ref(false)
const finding = ref(false)
const picking = ref('')
const searchInput = ref<HTMLInputElement>()
const behind = ref(false)
const canJumpToOptions = ref(false)
function locateChoices() {
  const el = transcript.value
  const choices = el?.querySelector<HTMLElement>('[data-current-options]')
  if (el && choices) {
    el.scrollTop = choices.offsetTop - 16
    choices.querySelector('button')?.focus({ preventScroll: true })
  }
}
const scratch = ref(new Map<string, { text: string; queue?: { index: number; version: number } }>())
function toggleSessions() {
  if (focused.value || !wide.value) panel.value = 'sessions'
  else sidebar.value = !sidebar.value
}
function toggleSearch() {
  finding.value = !finding.value
  search.value = ''
  if (finding.value) void nextTick(() => searchInput.value?.focus())
}
function escapeFocus(e: KeyboardEvent) {
  if (e.key !== 'Escape' || document.querySelector('dialog[open]')) return
  if (finding.value) toggleSearch()
  else focused.value = false
}
function trackReading() {
  const el = transcript.value
  behind.value = !!el && el.scrollHeight - el.scrollTop - el.clientHeight > 64
  const choices = el?.querySelector<HTMLElement>('[data-current-options]')
  canJumpToOptions.value = !!el && !!choices && choices.offsetTop >= el.scrollTop + el.clientHeight
}
function latest() {
  const el = transcript.value
  if (el) el.scrollTop = el.scrollHeight
  trackReading()
}
const id = ref(String(route.query.discussion || ''))
const detail = shallowRef<S['Conversation']>()
const question = ref(''),
  preview = ref(false),
  reviewing = ref(false),
  failure = ref('')
const draft = ref<Record<string, string>>({}),
  locked = ref<string[]>([])
const transcript = ref<HTMLElement>(),
  composer = ref<HTMLTextAreaElement>()
const reading = new ResizeObserver(trackReading)
watch(transcript, (el) => {
  reading.disconnect()
  if (el) {
    reading.observe(el)
    const messages = el.querySelector('.messages')
    if (messages) reading.observe(messages)
  }
})
const turns = computed(() => detail.value?.turns ?? [])
const status = computed(() => detail.value?.status)
const pending = computed(
  () => !!id.value && (!status.value || status.value === 'queued' || status.value === 'running'),
)
const forkOrigin = ref('')
const closed = computed(
  () => !forkOrigin.value && (!!detail.value?.next_id || !!detail.value?.project_id),
)
const partial = ref(''),
  lookup = ref(false),
  compact = ref(false)
const modelSettings = computed(() => target.value?.profile.settings)
const thinkingLevel = computed(() => {
  const level = modelSettings.value?.default_thinking_level
  return level && level !== 'omit' ? level : '不指定'
})
const refreshRequired = ref(false)
const selected = ref<{ index: number; version: number }>()
const redirecting = ref(false)
const memo = ref<string>(),
  editingMemo = ref(false),
  memoInput = ref('')
const context = shallowRef<S['DiscussionContext']>()
const runningTime = ref(0)
const search = ref('')
watch(
  search,
  () => {
    if (transcript.value && search.value) transcript.value.scrollTop = 0
  },
  { flush: 'post' },
)
const matches = computed(() => {
  const term = search.value.trim().toLocaleLowerCase()
  return turns.value
    .map((turn, index) => ({ turn, index }))
    .filter(
      ({ turn }) =>
        !term ||
        [
          turn.question,
          turn.reply,
          turn.follow_up?.prompt || '',
          ...(turn.follow_up?.options || []),
          ...turn.directions.flatMap((d) => [d.title, d.body]),
        ].some((text) => text.toLocaleLowerCase().includes(term)),
    )
})
const clock = window.setInterval(() => {
  if (pending.value && detail.value)
    runningTime.value = Math.max(
      0,
      Math.floor((Date.now() - Date.parse(detail.value.created_at)) / 1000),
    )
}, 1000)
const reasons: Record<string, string> = {
  waiting_for_worker: '正在等待后台接单',
  worker_limit: '站点执行位已满，空出后自动开始',
  author_worker_limit: '你有两项任务正在运行，空出后自动开始',
  model_error: '模型拒绝请求。请核对模型配置或关闭检索后重试。',
  ValidationError: '回复格式不完整，未改动草案。',
  invalid_response: '回复格式无效，未改动草案。',
  empty_response: '模型没有返回正文。',
  required_context_too_long: '工具结果超出预算。请压缩上下文或关闭检索。',
  tool_round_limit: '已达到三轮检索上限。',
  tool_repeated: '模型重复查询，已停止。',
  tool_not_allowed: '模型请求了未授权的工具。',
  TimeoutError: '等待超时，已断开连接。',
  ReadTimeout: '等待模型数据超时。',
  EOFError: '模型输出中断。',
  lease_expired: '后台执行中断。',
}
const phase = computed(() => {
  if (failure.value) return '进度读取失败'
  if (status.value === 'running')
    return partial.value
      ? '正在回复'
      : detail.value?.tools.length
        ? '正在整理检索结果'
        : '等待模型回复'
  if (status.value === 'cancelled') return '已停止生成'
  return taskLabels[status.value || ''] || '正在读取进度…'
})
const blocked = computed(
  () =>
    busy.value ||
    !!failure.value ||
    closed.value ||
    (!!id.value && !['completed', 'failed', 'cancelled'].includes(status.value || '')),
)
const canRedirect = computed(
  () => pending.value && !!detail.value && !busy.value && !failure.value && !!question.value.trim(),
)
const canPreview = computed(() =>
  redirecting.value ? canRedirect.value : !blocked.value && !!question.value.trim(),
)
const canSend = computed(
  () => canPreview.value && !preview.value && !issue.value && !redirecting.value,
)
const outbound = computed(() =>
  redirecting.value
    ? [detail.value?.question, '补充指令：' + question.value.trim()].join('\n')
    : question.value.trim(),
)
const keys = ['书名', '题材', '作品简介', '创作语言', '目标字数', ...steps.flatMap((s) => s.fields)]
const visibleFields = computed(() => keys.filter((k) => k in draft.value))
const changed = computed(
  () =>
    JSON.stringify(draft.value) !== JSON.stringify(detail.value?.draft ?? {}) ||
    JSON.stringify(locked.value) !== JSON.stringify(detail.value?.locked ?? []),
)
const dirty = computed(
  () =>
    !!scratch.value.size ||
    !!question.value.trim() ||
    changed.value ||
    reviewing.value ||
    edited.value,
)
defineExpose({ dirty })
let stop: (() => void) | undefined,
  version = 0
onBeforeUnmount(() => {
  version++
  reading.disconnect()
  wideScreen.removeEventListener('change', changeWidth)
  window.removeEventListener('keydown', escapeFocus)
  clearInterval(clock)
  stop?.()
})
async function load(taskId: string) {
  stop?.()
  const token = ++version
  let cursor = 0
  behind.value = false
  runningTime.value = 0
  partial.value = ''
  failure.value = ''
  id.value = taskId
  const url = path + '/' + encodeURIComponent(taskId)
  const via = forkOrigin.value && forkOrigin.value !== taskId ? forkOrigin.value : ''
  async function refresh() {
    try {
      const row = await api<S['Conversation']>(
        via ? url + '?via_id=' + encodeURIComponent(via) : url,
      )
      if (token !== version) return false
      const first = !cursor
      const followEnd = !behind.value
      if (first) {
        lookup.value = row.lookup
        if (connections.value.some((t) => t.profile.id === row.model_profile_id))
          model.value = row.model_profile_id
      }
      cursor = row.last_seq
      partial.value = row.partial
      detail.value = row
      draft.value = { ...row.draft }
      locked.value = [...row.locked]
      failure.value = ''
      await nextTick()
      const panel = transcript.value
      const latestTurn = panel?.querySelector('article:last-of-type') as HTMLElement | null
      // 最新一轮较长时先展示回复开头，避免直接跳到最后一个备选。
      if (panel && token === version) {
        if ((first || followEnd) && latestTurn && row.status === 'completed')
          panel.scrollTop = Math.min(
            latestTurn.offsetTop - 16,
            panel.scrollHeight - panel.clientHeight,
          )
        else if (first || followEnd) latest()
        trackReading()
      }
      return pending.value
    } catch (e) {
      if (token === version && e instanceof Problem && e.status === 404) {
        if (removal.value?.id !== taskId) {
          await clearConversation()
          error.value = '这段对话已删除或无法访问，可以开始新对话。'
        }
        return false
      }
      if (token === version) failure.value = message(e)
      return token === version && cursor > 0 && pending.value
    }
  }
  if ((await refresh()) && version === token)
    stop = follow(
      url,
      refresh,
      (event) => {
        if (
          token !== version ||
          event.payload.generation !== detail.value?.generation ||
          event.id <= cursor
        )
          return
        cursor = event.id
        if (event.type === 'tool_completed') partial.value = ''
        if (event.type !== 'delta' || typeof event.payload.data.text !== 'string') return
        const panel = transcript.value
        const pinned = panel && panel.scrollHeight - panel.scrollTop - panel.clientHeight < 64
        partial.value += event.payload.data.text
        failure.value = ''
        void nextTick(() => {
          if (token !== version) return
          if (pinned) latest()
          else trackReading()
        })
      },
      () => cursor,
    )
}
async function open(taskId: string) {
  partial.value = ''
  behind.value = false
  canJumpToOptions.value = false
  picking.value = ''
  finding.value = false
  panel.value = ''
  selected.value = undefined
  search.value = ''
  compact.value = false
  memo.value = undefined
  forkOrigin.value = ''
  redirecting.value = false
  stop?.()
  version++
  if (taskId !== id.value || String(route.query.discussion || '') !== taskId) {
    id.value = taskId
    detail.value = undefined
    draft.value = {}
    locked.value = []
    await router.replace({
      path: '/new',
      query: { mode: 'dialogue', discussion: taskId || undefined },
    })
  }
  if (taskId) await load(taskId)
  else {
    failure.value = ''
    lookup.value = false
  }
}
function switchConversation(taskId: string) {
  if (busy.value) return
  if (taskId === id.value && !forkOrigin.value && (taskId || !question.value)) {
    panel.value = ''
    return
  }
  if (
    (changed.value ||
      edited.value ||
      (forkOrigin.value && question.value) ||
      (!taskId && !id.value && question.value)) &&
    !confirm('未保存的草案、核对修改或新对话内容将被放弃，确定切换吗？')
  )
    return
  if (!forkOrigin.value && taskId !== id.value && question.value) {
    scratch.value.set(id.value, { text: question.value, queue: selected.value })
  }
  const saved = scratch.value.get(taskId)
  scratch.value.delete(taskId)
  question.value = saved?.text ?? ''
  review.value = {}
  baseline.value = {}
  lastRequest = lastCreation = ''
  run(async () => {
    await open(taskId)
    selected.value = saved?.queue
  })
}
async function clearConversation() {
  question.value = scratch.value.get('')?.text ?? ''
  scratch.value.delete('')
  review.value = {}
  baseline.value = {}
  lastRequest = lastCreation = ''
  error.value = ''
  await open('')
}
function askRemoval(row: S['ConversationSummary']) {
  if (busy.value) return
  removalKey = crypto.randomUUID()
  mustRefresh.value = false
  removeError.value = ''
  removal.value = row
}
function cancelRemoval() {
  if (busy.value) return
  const targetId = removal.value?.id
  removal.value = undefined
  if (removeError.value) {
    removed.value = []
    if (id.value === targetId && !forkOrigin.value) {
      run(async () => {
        try {
          await api<S['Conversation']>(path + '/' + encodeURIComponent(id.value))
          if (pending.value) await load(id.value)
        } catch (e) {
          if (!(e instanceof Problem && e.status === 404)) throw e
          await clearConversation()
        }
      })
    }
  }
}
function removeConversation() {
  const row = removal.value
  if (!row || busy.value || mustRefresh.value) return
  run(async () => {
    removeError.value = ''
    emit('working', true)
    try {
      const result = await api<S['DiscussionRemoval']>(
        path + '/' + encodeURIComponent(row.id),
        'DELETE',
        undefined,
        '"' + row.lock_version + '"',
        removalKey,
      )
      removed.value = result.removed_ids
      for (const key of removed.value) scratch.value.delete(key)
      removal.value = undefined
      if (removed.value.includes(forkOrigin.value || id.value)) await clearConversation()
      else if (panel.value === 'sessions') panel.value = ''
    } catch (e) {
      mustRefresh.value = e instanceof Problem && [404, 409, 412].includes(e.status)
      removeError.value = mustRefresh.value
        ? '对话已变化或已删除，请返回列表重新核对。'
        : message(e)
    } finally {
      emit('working', false)
    }
  })
}
onMounted(() => {
  wideScreen.addEventListener('change', changeWidth)
  window.addEventListener('keydown', escapeFocus)
  void run(() => open(id.value))
})
watch(connections, (rows, old) => {
  if (
    !old.length &&
    detail.value &&
    rows.some((t) => t.profile.id === detail.value?.model_profile_id)
  )
    model.value = detail.value.model_profile_id
})
function toggle(k: string) {
  locked.value = locked.value.includes(k)
    ? locked.value.filter((v) => v !== k)
    : [...locked.value, k]
}
const choiceScope = computed(() => {
  const t = target.value
  if (issue.value || !t) return issue.value
  const tools = lookup.value ? '，允许检索本段问答与草案，最多调用四次' : ''
  return (
    '发送所选回答、本段问答或纪要及草案至 ' +
    t.connection.name +
    ' · ' +
    modelTitle(t.profile) +
    tools +
    '。不发送输入框内容。'
  )
})
function choose(answer: string) {
  if (blocked.value || issue.value || preview.value || status.value !== 'completed') return
  if (answer.length > 20000) {
    error.value = '选项超过两万字，请摘选需要讨论的内容。'
    return
  }
  const body = input(answer)
  if (body) {
    picking.value = answer
    submit(body, 'choice')
  }
}
function cancelGeneration() {
  if (!id.value || busy.value) return
  run(async () => {
    try {
      await api(path + '/' + encodeURIComponent(id.value) + '/stop', 'POST', {
        expected_generation: detail.value?.generation ?? 1,
      })
    } catch (e) {
      if (!(e instanceof Problem && e.code === 'invalid_transition')) throw e
    }
    await load(id.value)
  })
}
function queue(index?: number) {
  const row = detail.value
  if (!row || busy.value || forkOrigin.value) return
  const questions = [...row.questions]
  if (index == null) questions.push(question.value.trim())
  else questions.splice(index, 1)
  run(async () => {
    const result = await api<S['PendingQuestions']>(path + '/' + row.id + '/queue', 'POST', {
      questions,
      expected_version: row.queue_version,
    })
    if (detail.value?.id === row.id && result.queue_version >= detail.value.queue_version)
      detail.value = { ...detail.value, ...result }
    if (index == null) question.value = ''
    selected.value = undefined
  })
}
function take(index: number) {
  const row = detail.value
  if (!row || !replaceQuestion(row.questions[index])) return
  selected.value = { index, version: row.queue_version }
}
function replaceQuestion(value: string) {
  if (question.value.trim() && !confirm('替换输入框中的问题吗？')) return false
  selected.value = undefined
  question.value = value
  composer.value?.focus()
  return true
}
function fork(taskId: string, retryQuestion = '') {
  if (
    busy.value ||
    ((question.value.trim() || changed.value || edited.value) &&
      !confirm('放弃本页修改，从这轮结束时的草案另聊吗？'))
  )
    return
  partial.value = ''
  forkOrigin.value = id.value
  search.value = ''
  finding.value = false
  picking.value = ''
  selected.value = undefined
  review.value = {}
  baseline.value = {}
  question.value = ''
  compact.value = false
  run(async () => {
    if (taskId) await load(taskId)
    else {
      stop?.()
      version++
      id.value = ''
      detail.value = undefined
      failure.value = ''
      draft.value = {}
      locked.value = []
    }
    question.value = retryQuestion
    await nextTick()
    composer.value?.focus()
  })
}
const copied = ref('')
async function copyReply(turn: S['ConversationTurn']) {
  try {
    await navigator.clipboard.writeText(turn.reply)
    copied.value = turn.id
  } catch {
    error.value = '无法访问剪贴板，请选中文字复制。'
  }
}
function input(choice?: string): S['ConversationInput'] | undefined {
  const t = target.value
  if (!t) return
  return {
    question: choice ?? outbound.value,
    previous_id: id.value || null,
    via_id:
      forkOrigin.value && id.value && forkOrigin.value !== id.value ? forkOrigin.value : undefined,
    model_profile_id: t.profile.id,
    endpoint_version: t.connection.endpoint_version,
    profile_version: t.profile.lock_version,
    draft: draft.value,
    locked: locked.value,
    tools: lookup.value,
    mode: forkOrigin.value && id.value ? 'fork' : redirecting.value ? 'steer' : 'continue',
    compact: compact.value,
    summary: choice ? undefined : memo.value,
    queued_index: choice ? undefined : selected.value?.index,
    queue_version: choice ? undefined : selected.value?.version,
  }
}
let previewVersion = 0
watch([preview, target, issue, outbound, lookup, compact, memo], updatePreview)
async function updatePreview() {
  const token = ++previewVersion
  context.value = undefined
  refreshRequired.value = false
  const data = input()
  if (!preview.value || !data || issue.value) return
  error.value = ''
  try {
    const result = await api<S['DiscussionContext']>(path + '/context/preview', 'POST', data)
    if (token === previewVersion) context.value = result
  } catch (e) {
    if (token !== previewVersion) return
    refreshRequired.value = e instanceof Problem && ['target_changed', 'authorization_required', 'not_found'].includes(e.code)
    error.value = message(e)
  }
}
function editMemo(summary: string) {
  memoInput.value = summary
  editingMemo.value = true
}
function applyMemo() {
  editingMemo.value = false
  if (memo.value !== memoInput.value) memo.value = memoInput.value
  else void updatePreview()
}
function check(steer = false) {
  redirecting.value = steer
  if (!canPreview.value) return
  error.value = ''
  memo.value = undefined
  editingMemo.value = false
  preview.value = true
}
function closePreview() {
  if (!busy.value) {
    memo.value = undefined
    editingMemo.value = false
    preview.value = false
    redirecting.value = false
  }
}
let lastRequest = '',
  key = ''
function directSend(event?: KeyboardEvent) {
  if (!canSend.value || event?.isComposing || event?.repeat || event?.keyCode === 229) return
  const body = input()
  if (body) submit(body, 'message')
}
function send() {
  const body = input()
  if (
    !preview.value ||
    !canPreview.value ||
    !body ||
    issue.value ||
    !context.value ||
    editingMemo.value
  )
    return
  body.context_hash = context.value.context_hash
  submit(body, 'preview')
}
function submit(body: S['ConversationInput'], source: 'choice' | 'message' | 'preview') {
  const token = version
  run(async () => {
    emit('working', true)
    try {
      if (source !== 'preview') {
        const view = await api<S['DiscussionContext']>(path + '/context/preview', 'POST', body)
        if (token !== version) return
        if (issue.value || target.value?.profile.id !== body.model_profile_id)
          throw Error('模型已变化，请核对后重新选择。')
        body.context_hash = view.context_hash
      }
      const signature = JSON.stringify(body)
      if (signature !== lastRequest) {
        key = crypto.randomUUID()
        lastRequest = signature
      }
      const result = await api<S['DiscussionReceipt']>(path, 'POST', body, undefined, key)
      if (token !== version) return
      lastRequest = ''
      preview.value = false
      if (source !== 'choice') question.value = ''
      const queued = source === 'choice' ? selected.value : undefined
      await open(result.task_id)
      if (queued && question.value === detail.value?.questions[queued.index])
        selected.value = { index: queued.index, version: detail.value.queue_version }
    } catch (e) {
      if (
        e instanceof Problem &&
        ['external_forbidden', 'authorization_required', 'target_changed'].includes(e.code)
      ) {
        await reload()
        throw Error('外发设置或模型已变化，请重新核对。')
      }
      if (e instanceof Problem && e.code === 'discussion_changed') {
        preview.value = false
        redirecting.value = false
        await load(id.value)
      }
      throw e
    } finally {
      emit('working', false)
    }
  })
}

// 其他入口的手填资料只在最后核对时合并，不作为对话输入。
const review = ref<Record<string, string>>({})
const baseline = ref<Record<string, string>>({})
const edited = computed(() => keys.some((k) => review.value[k] !== baseline.value[k]))
const reviewLocks = ref<string[]>([])
const validGoal = computed(() => {
  const value = review.value.目标字数?.trim()
  return !value || (/^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)))
})
const validTitle = computed(() => !!review.value.书名?.trim() && review.value.书名.length <= 200)
function reviewBook() {
  if (status.value !== 'completed' || blocked.value || forkOrigin.value) return
  panel.value = ''
  const m = props.metadata
  const next: Record<string, string> = {
    书名: m.title,
    题材: m.genre || '',
    作品简介: m.synopsis || '',
    创作语言: m.language,
    ...props.guide.fields,
    ...draft.value,
  }
  reviewLocks.value = [...new Set([...locked.value, ...props.guide.locked])]
  for (const k of props.guide.locked) next[k] = props.guide.fields[k]
  if (!Object.hasOwn(languages, next.创作语言)) next.创作语言 = m.language
  // 保留作者在核对框写下的修改，草案有新内容时只更新相应字段。
  for (const k of keys) {
    if (next[k] !== baseline.value[k] || reviewLocks.value.includes(k)) review.value[k] = next[k]
  }
  baseline.value = next
  error.value = ''
  reviewing.value = true
}
let lastCreation = '',
  creationKey = ''
function create() {
  if (!reviewing.value || blocked.value || status.value !== 'completed') return
  const d = review.value
  if (!validTitle.value || !validGoal.value) return
  const body: S['ConfirmBook'] = {
    title: d.书名.trim(),
    genre: d.题材?.trim() || null,
    synopsis: d.作品简介?.trim() || null,
    language: d.创作语言 as keyof typeof languages,
    word_target: d.目标字数?.trim() ? Number(d.目标字数) : null,
    cover_base64: props.metadata.cover_base64,
    guide: checkpoint({ step: 4, fields: d, locked: reviewLocks.value }),
  }
  const signature = JSON.stringify(body)
  if (lastCreation !== signature) {
    creationKey = crypto.randomUUID()
    lastCreation = signature
  }
  run(async () => {
    emit('working', true)
    try {
      const book = await api<Book>(
        path + '/' + id.value + '/confirm',
        'POST',
        body,
        undefined,
        creationKey,
      )
      reviewing.value = false
      emit('created', book)
    } finally {
      emit('working', false)
    }
  })
}
</script>
<template>
  <div class="discussion" :class="{ focused }">
    <aside v-if="wide && sidebar && !focused" class="session-pane">
      <DiscussionSessions v-bind="sessionProps" @select="switchConversation" @remove="askRemoval" />
    </aside>
    <section class="chat" aria-label="策划对话">
      <header class="toolbar row">
        <button class="icon" aria-label="对话列表" title="对话列表" @click="toggleSessions">
          <PanelLeft />
        </button>
        <h2>策划对话</h2>
        <small v-if="turns.length" class="count">已讨论 {{ turns.length }} 轮</small>
        <div class="row right">
          <button
            v-if="id && behind"
            class="icon jump"
            aria-label="回到最新"
            title="回到最新"
            @click="latest"
          >
            <ArrowDown /><span>回到最新</span>
          </button>
          <button
            v-if="turns.length"
            class="icon"
            aria-label="查找问答"
            title="查找问答"
            :aria-expanded="finding"
            @click="toggleSearch"
          >
            <Search />
          </button>
          <button
            class="icon"
            :aria-label="focused ? '退出专注阅读' : '专注阅读'"
            :title="focused ? '退出专注阅读' : '专注阅读'"
            @click="focused = !focused"
          >
            <Minimize v-if="focused" /><Maximize2 v-else />
          </button>
          <button class="draft" aria-label="策划草案" title="策划草案" @click="panel = 'draft'">
            <NotebookPen /><span>策划草案</span>
          </button>
          <button
            v-if="!closed && !forkOrigin && status === 'completed'"
            class="primary tiny review"
            :disabled="blocked"
            @click="reviewBook"
            aria-label="核对作品信息"
          >
            核对<span>作品</span>信息<ArrowRight />
          </button>
        </div>
      </header>
      <div v-if="finding" class="row find">
        <input
          ref="searchInput"
          v-model="search"
          type="search"
          aria-label="查找本段对话"
          placeholder="查找问题、回复或备选…"
        />
        <button aria-label="关闭查找" @click="toggleSearch"><X /></button>
      </div>
      <div v-if="forkOrigin" class="row wrap panel between">
        从这一轮另开对话，原记录保留。<button
          :disabled="busy"
          @click="switchConversation(forkOrigin)"
        >
          返回原对话
        </button>
      </div>
      <div class="reading">
        <div
          ref="transcript"
          class="rounds"
          tabindex="0"
          role="log"
          aria-label="对话内容"
          @scroll="trackReading"
        >
          <div v-if="!id" class="welcome stack">
            <MessageCircle />
            <h3>从一句灵感开始</h3>
            <p>聊聊你想写的人物、世界或情节。随时查看策划草案，确认后再创建作品。</p>
          </div>
          <div class="messages stack">
            <details v-if="!forkOrigin && detail?.interrupted.length">
              <summary>未完成的问答（{{ detail.interrupted.length }}）</summary>
              <button
                v-for="item in detail.interrupted"
                :key="item.id"
                class="item"
                @click="switchConversation(item.id)"
              >
                {{ taskLabels[item.status] }} · {{ item.question }}
              </button>
            </details>
            <small v-if="search && !matches.length">未找到相关问答。</small>
            <article v-for="{ turn, index } in matches" :key="turn.id" class="stack">
              <div class="question-line row">
                <button
                  v-if="turn.id === id && canJumpToOptions"
                  class="locate"
                  @click="locateChoices"
                >
                  <ArrowDown />定位选项
                </button>
                <p class="question">{{ turn.question }}</p>
              </div>
              <p class="prose">{{ turn.reply }}</p>
              <DiscussionChoices
                :turn="turn"
                :active="turn.id === id && !closed && status === 'completed'"
                :disabled="blocked || !!issue"
                :scope="choiceScope"
                :picking="picking"
                :answer="
                  turns[index + 1]?.question ??
                  (status !== 'completed' ? detail?.question : undefined)
                "
                @choose="choose"
                @write="composer?.focus()"
              />
              <div class="row wrap turn-actions">
                <button type="button" @click="copyReply(turn)">
                  <Copy />{{ copied === turn.id ? '已复制' : '复制回复' }}
                </button>
                <button
                  v-if="!forkOrigin && !pending"
                  type="button"
                  :disabled="busy"
                  @click="fork(turns[index - 1]?.id || '', turn.question)"
                >
                  <RotateCcw />重新生成第 {{ index + 1 }} 轮
                </button>
                <button
                  v-if="!forkOrigin && !pending"
                  type="button"
                  :disabled="busy"
                  @click="fork(turn.id)"
                >
                  <GitBranch />从第 {{ index + 1 }} 轮另聊
                </button>
              </div>
            </article>
            <p v-if="detail && status !== 'completed'" class="question">
              {{ detail.question }}
            </p>
            <p v-if="partial" class="prose" :class="{ streaming: pending }">
              {{ partial }}
            </p>
            <div
              v-if="detail && (detail.tools.length || detail.usage.length)"
              class="stack activity"
            >
              <small v-for="(tool, i) in detail.tools" :key="i"
                >{{ tool.tool === 'search_draft' ? '检索草案' : '检索问答' }} ·
                {{ tool.matches }} 条</small
              >
              <details v-if="detail.usage.length">
                <summary>本轮调用 {{ detail.usage.length }} 次 · 查看用量</summary>
                <small v-for="(call, i) in detail.usage" :key="i"
                  >{{ call.model }} · 输入 {{ call.input_tokens ?? '未知' }} / 输出
                  {{ call.output_tokens ?? '未知' }} Token ·
                  {{
                    call.amount == null
                      ? '费用未知'
                      : (call.basis === 'estimated' ? '估算 ' : '') +
                        Number(call.amount) +
                        ' ' +
                        call.currency
                  }}</small
                >
              </details>
            </div>
          </div>
        </div>
      </div>
      <div class="bottom stack">
        <div v-if="id && (failure || status !== 'completed')" class="progress stack">
          <div class="row between wrap">
            <strong role="status"
              >{{ phase }} <small v-if="pending">{{ runningTime }} 秒</small></strong
            >
            <div class="row wrap">
              <button :disabled="busy" @click="run(() => load(id))">刷新进度</button>
              <button
                v-if="pending || status === 'paused'"
                class="stop"
                :disabled="busy"
                @click="cancelGeneration"
              >
                <Square />停止生成
              </button>
            </div>
          </div>
          <small v-if="detail?.reason && reasons[detail.reason]">{{
            reasons[detail.reason]
          }}</small>
          <small v-if="pending && runningTime >= 20"
            >仍在等待，可以停止生成。关闭页面不会停止任务。</small
          >
          <p v-if="status === 'failed' || status === 'cancelled'">
            本轮没有写入草案。可继续讨论，或编辑原问题后重新发送。
          </p>
          <button
            v-if="detail && !closed && (status === 'failed' || status === 'cancelled')"
            :disabled="busy"
            @click="replaceQuestion(detail.question)"
          >
            <RotateCcw />重新提问
          </button>
          <template v-if="status === 'uncertain'"
            ><p>请先核对服务商的调用记录。系统不会自动重发。</p>
            <button :disabled="busy" @click="cancelGeneration">已核对，结束本轮</button></template
          >
          <p v-if="status === 'stale'">模型或授权已变化，请核对设置后另开对话。</p>
        </div>
        <p v-if="failure || (error && !preview && !reviewing)" role="alert" class="error">
          {{ failure || error }}
        </p>
        <RouterLink v-if="!forkOrigin && detail?.project_id" :to="'/book/' + detail.project_id"
          >查看已创建的作品<ArrowRight
        /></RouterLink>
        <button
          v-else-if="!forkOrigin && detail?.next_id"
          @click="switchConversation(detail.next_id)"
        >
          查看下一轮<ArrowRight />
        </button>
        <form v-else class="compose" @submit.prevent="directSend()">
          <div v-if="!forkOrigin && detail?.questions.length" class="panel stack queue">
            <strong>待发追问 · 逐条确认后发送</strong>
            <div v-for="(q, i) in detail.questions" :key="i" class="row between wrap">
              <span>{{ q }}</span>
              <div class="row">
                <button type="button" :disabled="busy" @click="take(i)">
                  {{ selected?.index === i ? '已取出' : '取出追问' }}</button><button
                  type="button"
                  :disabled="busy"
                  @click="queue(i)"
                >
                  移除
                </button>
              </div>
            </div>
          </div>
          <textarea
            aria-label="本轮问题"
            ref="composer"
            v-model="question"
            rows="2"
            maxlength="20000"
            @keydown.ctrl.enter.prevent="directSend"
            @keydown.meta.enter.prevent="directSend"
            :disabled="busy"
            :placeholder="id ? '继续聊，或直接点选上面的回答…' : '写下一句灵感…'"
          />
          <div class="row compose-actions">
            <button
              type="button"
              aria-label="模型与上下文"
              :title="target ? target.connection.endpoint : '模型与上下文'"
              class="settings"
              :disabled="busy"
              @click="panel = 'settings'"
            >
              <Settings2 /><span class="cut">{{
                target ? target.connection.name + ' · ' + modelTitle(target.profile) : '设置模型'
              }}</span>
            </button>
            <small v-if="!issue && !pending" class="range">{{
              id ? (compact ? '压缩问答并附草案' : '本段问答与草案') : '仅本轮灵感'
            }}</small>
            <small v-if="lookup">允许检索</small>
            <div class="row right">
              <template v-if="pending && detail">
                <button
                  type="button"
                  :disabled="!canRedirect || detail.questions.length >= 5 || !!selected"
                  @click="queue()"
                >
                  <ListPlus />加入待发
                </button>
                <button type="button" :disabled="!canRedirect" @click="check(true)">
                  补充指令并改问
                </button>
              </template>
              <template v-else>
                <button
                  type="button"
                  class="inspect"
                  :disabled="!canPreview"
                  @click="check()"
                  title="查看发送内容与上下文"
                >
                  <Eye />预览
                </button>
                <button
                  type="submit"
                  class="primary"
                  :disabled="!canSend"
                  title="发送（Ctrl / ⌘ + Enter）"
                >
                  <Send />发送
                </button>
              </template>
            </div>
          </div>
        </form>
        <small v-if="issue && !closed && !loading && !preview && !panel" class="row wrap issue">
          {{ issue }}
          <RouterLink v-if="!accountAllowed" to="/account" target="_blank" rel="noopener"
            >账号外发设置</RouterLink
          >
          <RouterLink v-else to="/models" target="_blank" rel="noopener">配置模型连接</RouterLink>
          <button :disabled="busy" @click="reload">刷新模型</button>
        </small>
      </div>
    </section>
  </div>
  <Modal v-if="panel === 'sessions'" title="对话列表" @close="panel = ''">
    <DiscussionSessions v-bind="sessionProps" @select="switchConversation" @remove="askRemoval" />
  </Modal>
  <Modal v-if="removal" title="删除对话" @close="cancelRemoval">
    <div class="stack">
      <strong>确定删除「{{ removal.title || removal.question }}」吗？</strong>
      <p>这段对话的问答、草案和未发送内容将无法恢复。其他对话和已创建的作品会保留。</p>
      <p v-if="stopping">删除时会停止本轮生成，已经发出的请求可能仍会计费。</p>
      <p v-if="removal.status === 'uncertain'">
        本轮调用结果不明，请先核对服务商记录。删除不会撤回已发出的请求。
      </p>
      <p v-if="removeError" class="error" role="alert">{{ removeError }}</p>
      <div class="row right">
        <button :disabled="busy" @click="cancelRemoval">
          {{ mustRefresh ? '返回列表' : '取消' }}
        </button>
        <button
          v-if="!mustRefresh"
          class="primary confirm-remove"
          :disabled="busy"
          @click="removeConversation"
        >
          <Trash2 />{{ busy ? '正在删除…' : stopping ? '停止并删除' : '确认删除' }}
        </button>
      </div>
    </div>
  </Modal>
  <Modal v-if="panel === 'settings'" title="模型与上下文" @close="panel = ''">
    <div class="stack">
      <header class="row between wrap">
        <h2>策划模型</h2>
        <button :disabled="busy || loading" @click="reload">刷新模型</button>
      </header>
      <select
        v-if="connections.length"
        v-model="model"
        aria-label="策划模型"
        :disabled="busy || loading"
      >
        <option v-for="t in connections" :key="t.profile.id" :value="t.profile.id">
          {{ t.connection.name }} · {{ modelTitle(t.profile) }}
        </option>
      </select>
      <small v-if="target">{{ target.connection.endpoint }}</small>
      <div class="stack context-panel">
        <div class="row wrap between">
          <strong>对话上下文</strong>
          <button
            v-if="turns.length && !closed"
            type="button"
            :disabled="blocked"
            @click="compact = !compact"
          >
            <Minimize2 />{{ compact ? '取消本次压缩' : '压缩上下文' }}
          </button>
        </div>
        <small v-if="compact">下一轮将压缩早期问答，保留原记录和锁定项。可在预览里编辑纪要。</small>
        <details v-if="detail?.context?.covered">
          <summary>查看已压缩的 {{ detail.context.covered }} 轮纪要</summary>
          <p class="prose">{{ detail.context.summary }}</p>
        </details>
        <template v-if="modelSettings">
          <dl class="model-limits">
            <div><dt>上下文窗口</dt><dd>{{ modelSettings.context_window?.toLocaleString() ?? '未设置' }}</dd></div>
            <div><dt>最大输出</dt><dd>{{ modelSettings.max_tokens?.toLocaleString() ?? '默认' }}</dd></div>
            <div><dt>默认思考</dt><dd>{{ thinkingLevel }}</dd></div>
          </dl>
          <small v-if="!modelSettings.context_window">未设窗口时，按 64,000 字符整理对话。</small>
          <small v-if="modelSettings.native_web_search || modelSettings.fast_mode" class="row wrap">
            <span v-if="modelSettings.native_web_search">已开启原生联网搜索</span>
            <span v-if="modelSettings.fast_mode">已开启 Fast 模式</span>
          </small>
          <RouterLink v-if="!issue" class="manage-model" to="/models" target="_blank" rel="noopener">在模型管理中修改</RouterLink>
        </template>
        <label class="row"
          ><input
            v-model="lookup"
            type="checkbox"
            :disabled="blocked"
          />允许检索本段问答和草案</label
        >
        <small>{{
          lookup ? '最多三轮只读检索，可能增加模型费用。' : '接近模型可用输入上限时自动压缩早期问答。'
        }}</small>
      </div>
      <RouterLink v-if="!accountAllowed" to="/account" target="_blank" rel="noopener"
        >账号外发设置</RouterLink
      >
      <RouterLink v-else-if="issue && !loading" to="/models" target="_blank" rel="noopener"
        >配置模型连接</RouterLink
      >
    </div>
  </Modal>
  <Modal v-if="panel === 'draft'" title="策划草案" wide @close="panel = ''">
    <div class="stack">
      <p v-if="!visibleFields.length">
        聊到的作品信息会整理在这里。可以修改草案，锁定想保留的内容。
      </p>
      <template v-if="!closed && !forkOrigin && status === 'completed'">
        <button class="primary" :disabled="blocked" @click="reviewBook">
          核对作品信息<ArrowRight />
        </button>
        <small>随下一轮保存修改。锁定的内容不会被 AI 改写。</small>
      </template>
      <div v-if="visibleFields.length" class="draft-fields stack">
        <div v-for="k in visibleFields" :key="k" class="field stack">
          <div class="row between">
            <label :for="'chat-' + k">{{ k }}</label>
            <button
              v-if="!closed"
              :aria-label="(locked.includes(k) ? '解锁' : '锁定') + k"
              :disabled="blocked"
              @click="toggle(k)"
            >
              <Lock v-if="locked.includes(k)" /><Unlock v-else />
            </button>
          </div>
          <textarea
            :id="'chat-' + k"
            v-model="draft[k]"
            :rows="['书名', '题材', '创作语言', '目标字数'].includes(k) ? 1 : 2"
            maxlength="10000"
            :readonly="blocked || locked.includes(k)"
          />
        </div>
      </div>
    </div>
  </Modal>
  <Modal v-if="preview" title="核对本轮发送内容" @close="closePreview">
    <div class="stack">
      <strong v-if="target"
        >{{ target.connection.name }} · {{ modelTitle(target.profile) }} ·
        {{ target.connection.endpoint }}</strong
      >
      <div v-if="issue" class="panel">
        <p role="status">{{ issue }}</p>
        <div class="row between wrap">
          <RouterLink v-if="!accountAllowed" to="/account" target="_blank" rel="noopener"
            >账号外发设置</RouterLink
          >
          <RouterLink v-else-if="!loading" to="/models" target="_blank" rel="noopener"
            >配置模型连接</RouterLink
          >
          <button :disabled="loading" @click="reload">刷新模型</button>
        </div>
      </div>
      <div class="scroll stack">
        <strong v-if="redirecting"
          >确认后将停止当前生成，按下方完整问题重新调用模型。之前的调用可能仍会计费。</strong
        >
        <p class="prose">{{ outbound }}</p>
        <small v-if="context">本次输入约 {{ context.after_chars.toLocaleString() }} / {{ context.limit.toLocaleString() }} 字符</small>
        <div v-if="context?.covered" class="panel stack">
          <strong>已压缩 {{ context.covered }} 轮 · 原输入 {{ context.before_chars }} 字符</strong>
          <template v-if="editingMemo">
            <label>本次发送的纪要<textarea v-model="memoInput" rows="5" maxlength="4800" /></label>
            <button :disabled="!memoInput.trim()" @click="applyMemo">更新预览</button>
          </template>
          <template v-else>
            <p class="prose">{{ context.summary }}</p>
            <button :disabled="busy" @click="editMemo(context.summary)">编辑纪要</button>
          </template>
        </div>
        <div v-if="turns.length > (context?.covered ?? 0)" class="stack panel">
          <strong>一并发送的问答</strong>
          <div v-for="(turn, i) in turns.slice(context?.covered ?? 0)" :key="i">
            <p>{{ turn.question }}</p>
            <p>{{ turn.reply }}</p>
            <p v-if="turn.follow_up && !turn.reply.includes(turn.follow_up.prompt)">
              {{ turn.follow_up.prompt }}
            </p>
          </div>
        </div>
        <div v-if="visibleFields.length" class="stack panel">
          <strong>一并发送的草案</strong>
          <p v-for="k in visibleFields" :key="k">
            {{ k }}{{ locked.includes(k) ? '（锁定）' : '' }}　{{ draft[k] }}
          </p>
        </div>
      </div>
      <small v-if="lookup"
        >允许模型按关键词检索本段全部已完成问答（含压缩前原文）和草案，最多三轮检索、四次模型调用。</small
      >
      <small>仅授权本轮调用。未引用的备选、其他作品和手填表单不会发送。</small>
      <p v-if="redirecting && !pending" role="alert" class="error">
        原回复已结束，请关闭预览后按新一轮发送。
      </p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <button v-if="refreshRequired" :disabled="loading" @click="reload">刷新模型</button>
      <button
        class="primary"
        :disabled="!canPreview || !!issue || !context || editingMemo"
        @click="send"
      >
        确认发送<ArrowRight />
      </button>
    </div>
  </Modal>
  <Modal v-if="reviewing" title="核对作品信息" wide @close="!busy && (reviewing = false)">
    <form class="stack" @submit.prevent="create">
      <p>
        只在建书时需要书名。确认后保存作品信息与策划资料，将填写的大纲写入故事大纲。不会生成章节或开启作品外发。
      </p>
      <small v-if="question.trim() || detail?.questions.length || scratch.size"
        >还有未发送的问题。建书离开时，会丢弃本页各段对话中未发送的输入。</small
      >
      <div class="scroll stack">
        <div class="grid">
          <label
            >书名<input
              required
              maxlength="200"
              v-model="review.书名"
              :disabled="busy"
              placeholder="确认建书时必填"
          /></label>
          <label>题材<input v-model="review.题材" :disabled="busy" /></label>
          <label
            >创作语言<select v-model="review.创作语言" :disabled="busy">
              <option v-for="(name, key) in languages" :key="key" :value="key">
                {{ name }}
              </option>
            </select></label
          >
          <label
            >目标字数<input v-model="review.目标字数" inputmode="numeric" :disabled="busy"
          /></label>
        </div>
        <small v-if="metadata.cover_base64">将沿用自由创作中选择的封面。</small>
        <label>作品简介<textarea rows="3" v-model="review.作品简介" :disabled="busy" /></label>
        <div v-for="step in steps" :key="step.name" class="stack">
          <h3>{{ step.name }}</h3>
          <label v-for="key in step.fields" :key="key"
            >{{ key
            }}<textarea
              v-model="review[key]"
              :readonly="reviewLocks.includes(key)"
              :disabled="busy"
              rows="2"
              maxlength="10000"
            />
          </label>
        </div>
      </div>
      <p v-if="review.书名?.length > 200" role="alert" class="error">书名最多 200 字。</p>
      <p v-if="!validGoal" role="alert" class="error">目标字数请填写有效的正整数，或留空。</p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <div class="row between wrap">
        <button type="button" :disabled="busy" @click="reviewing = false">返回讨论</button>
        <button class="primary" :disabled="busy || !validTitle || !validGoal">
          <Check />确认创建作品
        </button>
      </div>
    </form>
  </Modal>
</template>
<style scoped>
.confirm-remove {
  background: #9a402e;
}
.confirm-remove:hover {
  background: #7e3022;
}
.context-panel {
  border-top: 1px solid var(--line);
  padding-top: 14px;
  gap: 10px;
}
.model-limits {
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 16px;
  margin: 0;
}
.model-limits dt {
  font-size: 0.85rem;
  color: var(--muted);
}
.model-limits dd {
  margin: 3px 0 0;
  font-variant-numeric: tabular-nums;
}
.manage-model {
  justify-self: start;
  align-self: flex-start;
}
.context-panel input[type='checkbox'] {
  width: auto;
  flex: none;
}
.turn-actions button,
.activity,
.queue button {
  font-size: 0.85rem;
}
.turn-actions button,
.queue button {
  padding: 4px 8px;
}
.turn-actions svg {
  width: 15px;
}
.activity,
.queue {
  gap: 6px;
}
.activity small {
  display: block;
}
.stop {
  min-height: 40px;
  padding: 6px 16px;
  border: 1px solid currentColor;
  border-radius: 999px;
  background: var(--soft);
}
.stop svg {
  fill: currentColor;
  width: 13px;
}
.streaming::after {
  content: '';
  display: inline-block;
  height: 1em;
  width: 2px;
  background: var(--primary);
  margin-left: 3px;
  vertical-align: middle;
}
.queue span {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.discussion {
  --reading-width: 960px;
  --inset: clamp(16px, 3vw, 44px);
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border-radius: 24px;
  background: #e5e8dc;
  border: 1px solid var(--line);
}
.discussion.focused {
  position: fixed;
  inset: 0;
  z-index: 12;
  border-radius: 0;
  border: 0;
}
.session-pane {
  flex: 0 0 clamp(212px, 16vw, 264px);
  min-width: 0;
  padding: 20px 14px;
  border-right: 1px solid var(--line);
}
.chat {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
  background: var(--paper);
}
.toolbar {
  flex: none;
  padding: 10px 20px;
  border-bottom: 1px solid var(--line);
  gap: 10px;
}
.toolbar h2 {
  font-size: 20px;
  white-space: nowrap;
}
.icon,
.draft {
  padding: 7px;
  border-radius: 12px;
}
.icon:hover,
.draft:hover {
  background: var(--soft);
}
.toolbar .right {
  gap: 6px;
}
.toolbar .review {
  gap: 0;
  margin-left: 4px;
}
.review svg {
  margin-left: 6px;
}
.find {
  padding: 6px var(--inset);
}
.reading {
  flex: 1;
  min-height: 0;
  position: relative;
}
.rounds {
  position: absolute;
  inset: 0;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable both-edges;
  padding: 0 var(--inset);
}
.rounds:focus-visible {
  outline: 2px solid #8b9d83;
  outline-offset: -2px;
}
.messages,
.bottom {
  width: min(100%, var(--reading-width));
  margin-inline: auto;
}
.messages {
  gap: 24px;
  padding: 24px 0;
}
.messages:empty {
  display: none;
}
.messages article {
  gap: 14px;
}
.messages article + article {
  border-top: 1px solid var(--line);
  padding-top: 24px;
}
.messages .prose {
  font-family: inherit;
  font-size: 16px;
  line-height: 1.95;
}
.messages .turn-actions {
  gap: 6px;
}
.turn-actions button {
  color: var(--muted);
  gap: 5px;
}
.turn-actions button:hover {
  color: var(--primary);
  background: var(--soft);
  border-radius: 12px;
}
.question {
  align-self: flex-end;
  max-width: 88%;
  padding: 11px 17px;
  background: var(--soft);
  color: var(--ink);
  border-radius: 18px 18px 3px 18px;
  white-space: pre-wrap;
  font-size: 15px;
}
.question-line {
  justify-content: flex-end;
}
.question-line .question {
  min-width: 0;
}
.locate {
  flex: none;
  margin-right: auto;
  font-size: 13px;
}
.jump {
  font-size: 13px;
  background: var(--soft);
}
@media (max-width: 1120px) {
  .jump span {
    display: none;
  }
}
@media (max-width: 370px) {
  .toolbar h2 {
    display: none;
  }
}
.welcome {
  min-height: 100%;
  justify-content: center;
  align-items: center;
  text-align: center;
  max-width: 34em;
  margin-inline: auto;
  padding: 22px 0;
  gap: 12px;
}
.welcome svg {
  width: 34px;
  height: 34px;
  color: var(--primary);
  stroke-width: 1.4;
}
.welcome h3 {
  font-size: clamp(23px, 2vw, 32px);
}
.welcome p {
  line-height: 1.9;
}
.bottom {
  width: min(calc(100% - 2 * var(--inset)), var(--reading-width));
  padding: 8px 0 18px;
  gap: 8px;
}
.progress {
  gap: 4px;
}
.progress > .row {
  gap: 6px;
}
.progress > button {
  align-self: start;
}
.compose {
  border: 1px solid #bdc9b8;
  border-radius: 21px;
  padding: 6px 12px 10px;
  background: var(--paper);
  box-shadow: 0 4px 16px #234c400a;
}
.compose:focus-within {
  border-color: #8b9d83;
  box-shadow: 0 0 0 2px #8b9d8326;
}
.compose textarea {
  line-height: 1.6;
  font-size: 15px;
  padding: 7px 5px;
  display: block;
  border: 0;
  border-radius: 12px;
  resize: none;
  min-height: 40px;
  max-height: min(160px, 22dvh);
  field-sizing: content;
}
.compose textarea:focus {
  outline: 0;
}
.compose-actions {
  gap: 8px;
  margin-top: 4px;
}
.compose-actions .right {
  flex: none;
}
.inspect {
  color: var(--muted);
  font-size: 13px;
  gap: 5px;
  padding: 5px;
}
.issue {
  gap: 4px 12px;
}
@media (max-width: 1120px) {
  .range {
    display: none;
  }
}
.compose-actions .primary {
  padding: 6px 16px;
  min-height: 34px;
}
.settings {
  min-width: 30px;
  max-width: 40%;
  padding: 5px 9px;
  border-radius: 12px;
  gap: 6px;
}
.settings:hover {
  background: var(--soft);
}
.settings span {
  font-size: 13px;
}
.queue {
  padding: 8px 12px;
  max-height: 16dvh;
  overflow: auto;
}
.queue span {
  flex: 1 1 120px;
  min-width: 0;
}
.field {
  gap: 6px;
}
.panel p {
  white-space: pre-wrap;
}
textarea[readonly] {
  background: var(--soft);
}
@media (max-width: 640px) {
  .discussion {
    --inset: 12px;
    border-radius: 18px;
  }
  .toolbar {
    padding: 8px;
    gap: 4px;
  }
  .toolbar h2 {
    font-size: 17px;
  }
  .toolbar .right {
    gap: 0;
  }
  .toolbar .review {
    padding: 4px 10px;
  }
  .draft span,
  .review span,
  .review svg {
    display: none;
  }
  .count {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .rounds {
    scrollbar-gutter: auto;
  }
  .messages {
    gap: 16px;
    padding-block: 16px;
  }
  .messages .prose {
    line-height: 1.8;
  }
  .turn-actions button {
    font-size: 12px;
    padding-inline: 2px;
  }
  .compose {
    padding: 4px 8px 7px;
    border-radius: 16px;
  }
  .compose textarea {
    font-size: 16px;
  }
  .compose-actions .settings {
    max-width: calc(100% - 150px);
  }
  .compose-actions {
    gap: 3px;
    flex-wrap: wrap;
  }
  .compose-actions .right {
    gap: 8px;
    font-size: 13px;
  }
  .compose-actions:has(.right > button:not(.inspect) + button) .settings span,
  .inspect svg {
    display: none;
  }
  .bottom {
    padding-block: 4px 10px;
  }
  .progress {
    font-size: 13px;
  }
  .progress .row {
    gap: 6px;
  }
  .stop {
    padding: 4px 10px;
    min-height: 34px;
  }
}
@media (max-height: 580px) {
  .bottom {
    max-height: 45dvh;
    overflow: auto;
    padding-block: 4px;
  }
  .toolbar {
    padding-block: 3px;
  }
  .compose textarea {
    max-height: 52px;
  }
}
</style>
