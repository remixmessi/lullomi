<script setup lang="ts">
import { nodesOf, filesOf, bindings, type Bundle } from './packages'
import { labels } from './workflow'
defineProps<{ data: Bundle }>()
</script>
<template>
  <article class="stack package">
    <h3>{{ data.title }}</h3>
    <template v-if="typeof data.definition.text === 'string'"
      ><p v-if="data.definition.description">{{ data.definition.description }}</p>
      <strong>SKILL.md</strong>
      <p class="panel prose scroll">{{ data.definition.text }}</p>
      <details v-for="(text, name) in filesOf(data.definition)" :key="name">
        <summary>{{ name }}</summary>
        <p class="scroll prose">{{ text }}</p>
      </details></template
    >
    <template v-else
      ><p>共 {{ nodesOf(data.definition).length }} 个节点</p>
      <div class="rule" v-for="node in nodesOf(data.definition)" :key="node.id">
        <strong>{{ labels[node.type] || node.type }} · {{ node.id }}</strong>
        <p v-if="node.bindings?.length">
          需要绑定{{ node.bindings.map((k) => bindings[k]).join('、') }}
        </p>
        <p v-if="node.inputs">输入来自 {{ Object.values(node.inputs).join('、') }}</p>
      </div>
      <details>
        <summary>核对完整流程结构</summary>
        <pre class="scroll">{{ JSON.stringify(data.definition, null, 2) }}</pre>
      </details></template
    >
  </article>
</template>
<style scoped>
.package {
  overflow-wrap: anywhere;
  min-width: 0;
  gap: 10px;
}
.package pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.package .rule {
  padding: 6px 0;
}
</style>
