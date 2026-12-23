<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import type { Editor } from '@tiptap/vue-3'
import { api, branch, chapter, type Draft, type S } from '../../shared/http'
import { follow } from '../../shared/events'
import { offset } from '../writing/document'
import { canRequest, type Trigger } from './automatic'
const props = defineProps<{
  book: S['BookSettings']
  editor: Editor
  draft: Draft
  dirty: boolean
  composing: boolean
  blocked: boolean
  author: boolean
  flush: () => Promise<boolean>
}>()
const emit = defineEmits<{ view: [string]; apply: [Draft] }>()
const warning = ref(''),
  review = ref(''),
  inline = ref<S['ChapterCandidate']>(),
  busy = ref(false),
  waiting = ref(false)
let timer = 0,
  generation = 0,
  stop: (() => void) | undefined
const currentCursor = () => offset(props.editor.getJSON(), props.editor.state.selection.from)
const path = () => chapter(props.book, props.draft.chapter_id)
function reset() {
  generation++
  window.clearTimeout(timer)
  stop?.()
  inline.value = undefined
  review.value = warning.value = ''
  waiting.value = false
}
function input() {
  reset()
  if (
    props.author ||
    props.blocked ||
    !props.book.external_allowed ||
    !props.book.auto_trigger.model_profile_id
  )
    return
  const editor = props.editor
  const cursor = offset(editor.getJSON(), editor.state.selection.from)
  const isBreak = editor.state.selection.$from.parentOffset === 0 && cursor > 0

  timer = window.setTimeout(() => void idle(cursor, isBreak), 1500)
}
function onCursor() {
  if (inline.value && inline.value.selection?.[0] !== currentCursor()) inline.value = undefined
}
watch(
  () => props.editor,
  (editor, _, cleanup) => {
    reset()
    editor.on('update', input)
    editor.on('selectionUpdate', onCursor)
    cleanup(() => {
      editor.off('update', input)
      editor.off('selectionUpdate', onCursor)
    })
  },
  { immediate: true },
)
watch(
  () => [props.book, props.author, props.blocked, props.composing],
  () => {
    if (props.composing || props.blocked || props.author || !props.book.external_allowed) reset()
  },
)
onBeforeUnmount(reset)
async function request(event: Trigger, revision: string, cursor?: number) {
  if (
    !canRequest(props.book, event) ||
    props.dirty ||
    props.composing ||
    props.editor.view.composing ||
    !navigator.onLine ||
    props.draft.revision_id !== revision
  )
    return
  const data: S['AssistanceEvent'] = { event, base_revision_id: revision, cursor, composing: false }
  const result = await api<S['AssistanceResult']>(path() + '/assistance', 'POST', data)
  return result.task_id || undefined
}
async function idle(cursor: number, isBreak: boolean) {
  const seq = generation,
    rev = props.draft.revision_id
  if (
    props.dirty ||
    props.blocked ||
    props.composing ||
    props.author ||
    !props.editor.isFocused ||
    !props.editor.state.selection.empty ||
    cursor !== currentCursor() ||
    !cursor
  )
    return
  const event = isBreak ? 'paragraph' : 'idle'
  if (!canRequest(props.book, event)) return
  try {
    const id = await request(event, rev, isBreak ? cursor - 1 : cursor)
    if (seq !== generation || !id) return
    if (isBreak) {
      review.value = id
      return
    }
    const url = branch(props.book) + '/tasks/' + id
    async function refresh() {
      if (seq !== generation) return false
      try {
        const task = await api<S['TaskDetail']>(url)
        if (
          seq !== generation ||
          rev !== props.draft.revision_id ||
          props.dirty ||
          props.composing ||
          currentCursor() !== cursor
        )
          return false
        if (task.status === 'completed')
          inline.value = task.candidates.find(
            (c) =>
              c.status === 'pending' &&
              c.base_revision === rev &&
              c.selection?.[0] === cursor &&
              c.selection?.[1] === cursor,
          )
        return ['queued', 'running'].includes(task.status)
      } catch {
        if (seq === generation) warning.value = '补全结果暂不可用，请到任务中心查看。'
        return false
      }
    }
    if ((await refresh()) && seq === generation) stop = follow(url, refresh)
  } catch {
    if (seq === generation) warning.value = '辅助请求未确认，请在任务中心核对。'
  }
}
async function accept() {
  const row = inline.value,
    e = props.editor
  if (
    !row ||
    busy.value ||
    props.dirty ||
    props.composing ||
    !row.selection ||
    row.base_revision !== props.draft.revision_id ||
    currentCursor() !== row.selection[0] ||
    !e.state.selection.empty
  )
    return
  busy.value = true
  e.setEditable(false, false)
  try {
    const merged = await api<S['MergedDraft']>(
      path() + '/suggestions/merge',
      'POST',
      {
        base_revision_id: row.base_revision,
        target: row.selection,
        parts: [{ suggestion_id: row.id, start: 0 }],
        separator: '',
        finalize: false,
      },
      props.draft.etag,
    )
    reset()
    emit('apply', merged.draft)
  } catch {
    warning.value = '无法插入，请核对最新稿件。'
  } finally {
    busy.value = false
    if (!e.isDestroyed) e.setEditable(true, false)
  }
}
async function beforeFinal() {
  if (!canRequest(props.book, 'before_final') && !canRequest(props.book, 'chapter')) return
  reset()
  const seq = generation
  waiting.value = true
  try {
    if (!(await props.flush()) || seq !== generation) return
    const event = canRequest(props.book, 'before_final') ? 'before_final' : 'chapter'
    const id = await request(event, props.draft.revision_id)
    if (seq === generation && id) review.value = id
  } catch {
    if (seq === generation) warning.value = '自动检查未确认，请在任务中心核对。'
  } finally {
    if (seq === generation) waiting.value = false
  }
}
function openReview() {
  if (review.value) emit('view', review.value)
}
defineExpose({ beforeFinal, review, warning, waiting, openReview })
</script>
<template>
  <div v-if="!blocked && (inline || review || warning)" class="hint row wrap" aria-live="polite">
    <template v-if="inline"
      ><span>{{ inline.candidate_ref }}</span
      ><button @mousedown.prevent @click="accept" :disabled="busy">插入补全</button></template
    ><button v-if="review" @click="openReview">查看自动检查</button
    ><small v-if="warning">{{ warning }}</small
    ><button :disabled="busy" @click="reset">收起提示</button>
  </div>
</template>
<style scoped>
.hint {
  padding: 10px 22px;
  background: #dfead96e;
  border-block: 1px solid var(--line);
  font-size: 14px;
}
.hint span {
  flex: 1 1 180px;
  overflow-wrap: anywhere;
  font-family: var(--serif);
}
.hint button {
  font-weight: 600;
}
</style>
