<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import type { Editor } from '@tiptap/vue-3'
import { Plugin, PluginKey, TextSelection } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import { closeHistory } from '@tiptap/pm/history'
import { ChevronUp, ChevronDown, PanelRightClose, Undo2 } from '@lucide/vue'
import { api, list, useAction, type Draft, type S } from '../../shared/http'
import { paragraphs } from './document'
import { findRanges, protectedChange } from './find'
const props = defineProps<{
  editor: Editor
  draft: Draft
  flush: () => Promise<boolean>
  path: string
  base: string
  composing: boolean
}>()
const emit = defineEmits<{ close: [] }>()
const needle = ref(''),
  replacement = ref(''),
  write = ref(false),
  input = ref<HTMLInputElement>(),
  index = ref(0),
  revision = ref(0),
  notice = ref(''),
  canUndo = ref(false)
const { busy, error, run } = useAction()
const hits = computed(() => {
  void revision.value
  return findRanges(paragraphs(props.editor.getJSON()), needle.value)
})
const page = computed(() => Math.floor(index.value / 40) * 40)
const key = new PluginKey('chapter-find')
const highlighter = new Plugin({
  key,
  props: {
    decorations(state) {
      if (!needle.value || props.composing) return null
      return DecorationSet.create(
        state.doc,
        findRanges(paragraphs(state.doc.toJSON()), needle.value).map((hit, i) =>
          Decoration.inline(hit.from, hit.to, { class: i === index.value ? 'found current' : 'found' }),
        ),
      )
    },
  },
})
function locate(n: number) {
  const e = props.editor
  if (e.isDestroyed || props.composing || e.view.composing) return
  const length = hits.value.length
  index.value = length ? (n + length) % length : 0
  const hit = hits.value[index.value]
  const tr = e.state.tr.setMeta('addToHistory', false)
  if (hit) tr.setSelection(TextSelection.create(tr.doc, hit.from, hit.to)).scrollIntoView()
  e.view.dispatch(tr)
}
function update() {
  revision.value++
  canUndo.value = false
  notice.value = ''
  if (index.value >= hits.value.length) index.value = 0
}
function focus() {
  input.value?.focus()
  input.value?.select()
}
defineExpose({ focus })
onMounted(() => {
  const e = props.editor
  e.registerPlugin(highlighter)
  e.on('update', update)
  focus()
})
onBeforeUnmount(() => {
  const e = props.editor
  e.off('update', update)
  if (!e.isDestroyed) e.unregisterPlugin(key)
})
watch(needle, () => {
  error.value = notice.value = ''
  locate(0)
})
function replace(all = false) {
  run(async () => {
    const e = props.editor,
      doc = e.state.doc,
      word = needle.value,
      value = replacement.value,
      at = index.value
    const ranges = all ? [...hits.value] : hits.value.slice(at, at + 1)
    if (!word || !ranges.length || props.composing || e.view.composing || word === value) return
    if (all && !confirm('确认替换本章全部 ' + ranges.length + ' 处匹配文字？')) return
    if (!(await props.flush())) throw Error('请先核对并同步本章稿件。')
    await nextTick()
    const draft = props.draft
    const [latest, locks] = await Promise.all([
      api<Draft>(props.path + '/draft'),
      list<S['ProtectedText']>(props.path + '/protected-ranges'),
    ])
    if (
      e.isDestroyed ||
      props.editor !== e ||
      e.state.doc !== doc ||
      props.composing ||
      e.view.composing ||
      latest.etag !== draft.etag ||
      locks.some((l) => l.revision_id !== draft.revision_id) ||
      word !== needle.value ||
      value !== replacement.value
    )
      throw Error('本章或查找条件已变化，请重新核对。')
    const tr = closeHistory(e.state.tr)
    for (const hit of ranges.reverse()) tr.insertText(value, hit.from, hit.to)
    if (protectedChange(paragraphs(doc.toJSON()), paragraphs(tr.doc.toJSON()), locks))
      throw Error('本次替换会改动受保护文字，请先核对保护范围。')
    e.view.dispatch(tr)
    e.view.dispatch(closeHistory(e.state.tr))
    canUndo.value = true
    const next = hits.value.findIndex((hit) => hit.from >= ranges[0].from + value.length)
    locate(all || next < 0 ? 0 : next)
    if (await props.flush()) notice.value = '已替换 ' + ranges.length + ' 处'
  })
}
function undo() {
  if (canUndo.value && !props.composing) {
    props.editor.commands.undo()
    canUndo.value = false
    void props.flush()
  }
}
</script>
<template>
  <div class="tabs">
    <button :class="{ active: !write }" @click="write = false">查找</button
    ><button :class="{ active: write }" @click="write = true">替换</button
    ><button class="right" title="返回助手" @click="emit('close')"><PanelRightClose /></button>
  </div>
  <section class="stack flexScroll find">
    <header class="row between">
      <h3>当前章节</h3>
      <RouterLink :to="base + '?tab=directory&operation=replace'">跨章替换</RouterLink>
    </header>
    <label
      >查找内容<input
        ref="input"
        v-model="needle"
        type="search"
        :disabled="busy"
        @keydown.enter.prevent="!$event.isComposing && locate(index + ($event.shiftKey ? -1 : 1))"
    /></label>
    <label v-if="write"
      >替换为<input v-model="replacement" placeholder="留空将删除匹配文字" :disabled="busy"
    /></label>
    <div class="row">
      <small role="status">{{
        hits.length
          ? '第 ' + (index + 1) + ' 处，共 ' + hits.length + ' 处'
          : needle
            ? '本章未找到匹配文字'
            : '输入要查找的文字'
      }}</small>
      <button class="right" :disabled="!hits.length || busy" aria-label="上一处" @click="locate(index - 1)">
        <ChevronUp />
      </button>
      <button :disabled="!hits.length || busy" aria-label="下一处" @click="locate(index + 1)">
        <ChevronDown />
      </button>
    </div>
    <div class="row wrap" v-if="write">
      <button
        class="outline"
        :disabled="busy || composing || !hits.length || needle === replacement"
        @click="replace()"
      >
        替换此处</button
      ><button
        class="primary"
        :disabled="busy || composing || !hits.length || needle === replacement"
        @click="replace(true)"
      >
        全部替换
      </button>
    </div>
    <p class="error" role="alert" v-if="error">{{ error }}</p>
    <div class="row" v-if="canUndo">
      <small>{{ notice }}</small
      ><button class="right" :disabled="busy || composing" @click="undo"><Undo2 />撤销替换</button>
    </div>
    <h3 v-if="hits.length">匹配段落</h3>
    <div>
      <button
        class="match stack"
        :class="{ chosen: page + i === index }"
        v-for="(hit, i) in hits.slice(page, page + 40)"
        :key="hit.from"
        :disabled="busy"
        @click="locate(page + i)"
      >
        <strong>第 {{ hit.index + 1 }} 段</strong
        ><span
          >{{ hit.before }}<mark>{{ needle }}</mark
          >{{ hit.after }}</span
        >
      </button>
    </div>
  </section>
</template>
<style scoped>
.match {
  width: 100%;
  padding: 12px;
  border-radius: 14px;
  gap: 4px;
  overflow-wrap: anywhere;
}
.match.chosen {
  background: var(--soft);
}
.match span {
  color: var(--muted);
}
mark {
  background: #ebcea0;
}
.find .row.wrap button {
  flex: 1;
}
.find .row.wrap {
  gap: 8px;
}
.find .row.wrap button {
  padding-inline: 12px;
}
</style>
