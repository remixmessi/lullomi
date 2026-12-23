<script setup lang="ts">
import { ref } from 'vue'
import { Eye, EyeOff } from '@lucide/vue'
defineProps<{ label: string; current?: boolean }>()
const value = defineModel<string>({ required: true })
const visible = ref(false)
</script>

<template>
  <div class="stack password">
    <label :for="current ? 'current-password' : label">{{ label }}</label>
    <div class="field">
      <input
        :id="current ? 'current-password' : label"
        v-model="value"
        :type="visible ? 'text' : 'password'"
        :autocomplete="current ? 'current-password' : 'new-password'"
        :minlength="current ? 1 : 8"
        maxlength="200"
        :placeholder="current ? '输入密码' : '至少 8 位'"
        required
      />
      <button
        type="button"
        :aria-label="(visible ? '隐藏' : '显示') + label"
        :aria-pressed="visible"
        @click="visible = !visible"
      >
        <Eye v-if="visible" /><EyeOff v-else />
      </button>
    </div>
  </div>
</template>
<style scoped>
.password {
  gap: 9px;
}
.field button {
  padding: 10px;
  right: 5px;
}
</style>
