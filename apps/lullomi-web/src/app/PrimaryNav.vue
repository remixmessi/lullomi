<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { currentSection, sections } from './navigation'

defineProps<{ vertical?: boolean }>()
const route = useRoute()
const active = computed(() => currentSection(route))
</script>

<template>
  <nav aria-label="主导航" :class="vertical ? 'primary-list' : 'row'">
    <RouterLink
      v-for="item in sections"
      :key="item.key"
      :to="item.to"
      :aria-current="active === item.key ? 'location' : undefined"
      :class="{ item: vertical, active: active === item.key }"
    >
      <component v-if="vertical" :is="item.icon" />{{ item.label }}
    </RouterLink>
  </nav>
</template>
