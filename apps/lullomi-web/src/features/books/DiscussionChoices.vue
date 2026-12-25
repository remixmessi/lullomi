<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUpRight, Check, PencilLine, Layers, Send } from '@lucide/vue'
import type { S } from '../../shared/http'

const props = defineProps<{
  turn: S['ConversationTurn']
  active: boolean
  disabled: boolean
  answer?: string
  picking: string
  scope: string
}>()
const emit = defineEmits<{ choose: [answer: string]; write: [] }>()
const choices = computed(() => [
  ...props.turn.directions.map(({ title, body }) => ({
    title,
    body,
    text: '我选' + title + '：' + body,
  })),
  ...(props.turn.follow_up?.options ?? []).map((title) => ({
    title,
    body: '',
    text: props.turn.follow_up!.prompt + '\n我选' + title,
  })),
])
const combining = ref(false)
const selected = ref<string[]>([])
const picked = computed(() => {
  const single = choices.value.find((c) => c.text === props.answer)
  if (single) return [single]
  if (!props.answer?.startsWith('组合以下方向：\n')) return []
  return choices.value.filter((c) => c.body && props.answer?.includes(c.text))
})
function marked(text: string) {
  if (!props.active) return picked.value.some((c) => c.text === text)
  return combining.value ? selected.value.includes(text) : props.picking === text
}
function choose(text: string) {
  if (!combining.value) return emit('choose', text)
  if (selected.value.includes(text)) selected.value = selected.value.filter((item) => item !== text)
  else selected.value.push(text)
}
function toggleGroup() {
  combining.value = !combining.value
  selected.value = []
}
function sendGroup() {
  if (selected.value.length > 1) emit('choose', '组合以下方向：\n' + selected.value.join('\n'))
}
const expanded = ref(false)
</script>
<template>
  <div
    v-if="choices.length"
    class="answers stack"
    :data-current-options="active ? true : undefined"
  >
    <button v-if="!active" class="summary" :aria-expanded="expanded" @click="expanded = !expanded">
      <Check v-if="picked.length" />{{
        picked.length ? '已选' + picked.map((c) => c.title).join('、') : '本轮备选'
      }}
      <small>{{ expanded ? '收起' : '查看选项' }}</small>
    </button>
    <template v-if="active || expanded">
      <strong v-if="turn.follow_up && !turn.reply.includes(turn.follow_up.prompt)">{{
        turn.follow_up.prompt
      }}</strong>
      <small v-if="active"
        >{{ disabled ? '' : combining ? '选好后点击「发送组合」，' : '点击即' }}{{ scope }}</small
      >
      <div class="options">
        <button
          v-for="(item, i) in choices"
          :key="i"
          type="button"
          class="choice"
          :aria-label="'选择' + item.title"
          :disabled="!active || disabled"
          :class="{ picked: marked(item.text) }"
          :aria-pressed="combining && active ? marked(item.text) : undefined"
          @click="choose(item.text)"
        >
          <span class="index">{{ i + 1 }}</span>
          <span
            ><strong>{{ item.title }}</strong
            ><span v-if="item.body" class="body">{{ item.body }}</span></span
          >
          <Check v-if="marked(item.text)" /><ArrowUpRight v-else-if="active && !combining" />
        </button>
      </div>
      <div v-if="active" class="row wrap write">
        <button v-if="!combining" type="button" @click="emit('write')">
          <PencilLine />自己回答
        </button>
        <button
          v-if="turn.directions.length > 1 && !turn.follow_up"
          :disabled="disabled"
          @click="toggleGroup"
        >
          <Layers />{{ combining ? '取消组合' : '组合方向' }}
        </button>
        <button
          v-if="combining"
          class="outline tiny"
          :disabled="disabled || selected.length < 2"
          @click="sendGroup"
        >
          <Send />发送组合
        </button>
      </div>
    </template>
  </div>
</template>
<style scoped>
.answers {
  gap: 9px;
  align-items: start;
}
.options {
  display: grid;
  gap: 8px;
  width: 100%;
}
.choice {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  text-align: left;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--paper);
  padding: 12px 16px;
  transition: background-color 0.3s;
}
.choice:hover:not(:disabled),
.choice.picked {
  background: var(--soft);
  border-color: #8b9d83;
  color: var(--ink);
}
.choice:disabled {
  opacity: 0.85;
}
.index {
  border-radius: 50%;
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  font-size: 13px;
  background: var(--soft);
}
.body {
  display: block;
  white-space: pre-wrap;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.write,
.summary {
  font-size: 13px;
}
.summary {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.summary small {
  flex: none;
  font-weight: 400;
}
</style>
