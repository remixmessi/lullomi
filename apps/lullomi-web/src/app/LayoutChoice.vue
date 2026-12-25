<script setup lang="ts">
import { useNavigation } from './navigation'

const navigation = useNavigation()
</script>

<template>
  <label
    >导航布局
    <select
      :value="navigation.mode"
      @change="navigation.select(($event.target as HTMLSelectElement).value)"
    >
      <option value="side">全左侧栏</option>
      <option value="mixed">顶部 + 左侧栏</option>
    </select>
  </label>
</template>
