<script setup lang="ts">
import { ref } from 'vue'
import { Search, X } from '@lucide/vue'

const props = defineProps<{ compact?: boolean; disabled?: boolean; placeholder: string }>()
const emit = defineEmits<{ search: [keyword: string]; close: [] }>()
const term = defineModel<string>({ required: true })
const field = ref<HTMLInputElement>()
const composing = ref(false)
function focus() {
  field.value?.focus()
}
defineExpose({ focus })
function submit() {
  const keyword = term.value.trim()
  if (props.disabled || composing.value || !keyword) return
  emit('search', keyword)
}
function clear() {
  term.value = ''
  focus()
}
</script>
<template>
  <form
    role="search"
    :aria-label="compact ? '顶栏搜索' : '作品搜索'"
    :class="{ compact }"
    @submit.prevent="submit"
  >
    <Search v-if="!compact" aria-hidden="true" />
    <div class="entry">
      <input
        ref="field"
        v-model="term"
        type="search"
        enterkeyhint="search"
        autocomplete="off"
        required
        maxlength="200"
        :aria-label="compact ? '顶栏关键词' : '搜索关键词'"
        :placeholder="placeholder"
        :disabled="disabled"
        @compositionstart="composing = true"
        @compositionend="composing = false"
      />
      <button
        v-if="compact || term"
        type="button"
        :title="compact ? '取消搜索' : '清空搜索'"
        :aria-label="compact ? '取消搜索' : '清空搜索'"
        :disabled="disabled"
        @click="compact ? emit('close') : clear()"
      >
        <X />
      </button>
    </div>
    <button
      type="submit"
      :class="{ primary: !compact }"
      aria-label="搜索"
      :disabled="disabled || !term.trim() || composing"
    >
      <Search v-if="compact" aria-hidden="true" /><span>搜索</span>
    </button>
  </form>
</template>
<style scoped>
form {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 7px 6px 20px;
  background: var(--paper);
  border: 1px solid #acbda9;
  border-radius: 32px;
  color: var(--primary);
  min-width: 0;
  transition:
    box-shadow 300ms,
    border-color 300ms;
}
form:not(.compact):focus-within {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px #28594718;
}
.entry {
  display: contents;
}
form > svg {
  width: 21px;
  height: 21px;
}
input {
  flex: 1;
  border: 0;
  padding: 5px 6px;
  font-size: 17px;
  min-height: 40px;
  background: transparent;
  color: var(--ink);
}
input:focus {
  outline: none;
}
input::placeholder {
  color: var(--muted);
}
input::-webkit-search-cancel-button {
  display: none;
}
button[type='button'] {
  flex: none;
  width: 32px;
  height: 34px;
}
.primary {
  min-width: 96px;
  font-size: 15px;
  min-height: 42px;
}
@media (max-width: 620px) {
  form {
    padding: 5px 6px 5px 14px;
    gap: 3px;
  }
  input {
    font-size: 16px;
  }
  .primary {
    padding-inline: 16px;
    min-width: 68px;
    min-height: 38px;
  }
  form > svg {
    width: 18px;
    height: 18px;
  }
}
.compact {
  gap: 18px;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: #445848;
}
.compact .entry {
  display: flex;
  flex: 1;
  min-width: 0;
  align-items: center;
  padding-top: 1px;
  border-bottom: 1px solid var(--line);
}
.compact .entry:focus-within {
  border-color: #718b76;
}
.compact input {
  padding-inline: 2px;
  min-height: 38px;
  font: inherit;
  border-radius: 0;
}
.compact button {
  color: inherit;
  min-width: 28px;
  min-height: 38px;
  white-space: nowrap;
}
.compact button[type='button'] {
  color: var(--muted);
}
.compact button:disabled {
  opacity: 0.72;
}
.compact button:enabled:hover {
  color: var(--primary);
  text-decoration: underline;
  text-underline-offset: 4px;
}
@media (min-width: 821px) and (max-width: 1080px) {
  .compact {
    gap: 10px;
  }
  .compact button span {
    display: none;
  }
  .compact button[type='button'] {
    width: 28px;
  }
}
@media (max-width: 820px) {
  .compact input {
    font-size: 16px;
  }
  .compact button[type='button'] {
    width: 40px;
  }
}
@media (prefers-reduced-motion: no-preference) {
  .compact .entry {
    animation: reveal 200ms ease-out;
    transition: border-color 180ms;
  }
  @keyframes reveal {
    from {
      clip-path: inset(0 0 0 100%);
    }
    to {
      clip-path: inset(0);
    }
  }
}
@media (prefers-reduced-motion: reduce) {
  form {
    transition: none;
  }
}
</style>
