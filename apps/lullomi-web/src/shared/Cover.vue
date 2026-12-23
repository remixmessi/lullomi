<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { prefix } from './http'
const props = defineProps<{ title: string; coverId?: string | null; preview?: string | null }>()
const src = computed(() =>
  props.preview === null
    ? ''
    : props.preview || (props.coverId ? prefix + '/files/' + props.coverId : ''),
)
const failed = ref(false)
watch(src, () => (failed.value = false))
const index = computed(() => Array.from(props.title).reduce((v, c) => v + c.codePointAt(0)!, 0) % 6)
</script>
<template>
  <div
    class="cover"
    aria-hidden="true"
    :class="'c' + index"
    :style="{ backgroundPosition: (index % 3) * 50 + '% ' + (index < 3 ? 0 : 100) + '%' }"
  >
    <img v-if="src && !failed" :src="src" alt="" @error="failed = true" /><span
      v-else
      :style="{ fontSize: title.length > 7 ? '12cqw' : title.length > 4 ? '14cqw' : '19cqw' }"
      >{{ title }}</span
    >
  </div>
</template>
<style scoped>
.cover img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: inherit;
}
.cover:before {
  z-index: 1;
}
</style>
