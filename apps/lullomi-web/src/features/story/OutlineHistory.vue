<script setup lang="ts">
import { ref } from 'vue'
import { History } from '@lucide/vue'
import { api, list, useAction, type S } from '../../shared/http'
import Modal from '../../shared/Modal.vue'
const props = defineProps<{ node: S['OutlineNodeInfo']; url: string }>(),
  emit = defineEmits<{ changed: [] }>()
const rows = ref<S['OutlineVersion'][]>([]),
  diff = ref<S['OutlineDiff']>(),
  show = ref(false),
  { busy, run, error } = useAction()
const path = props.url + '/' + props.node.id + '/versions'
function open() {
  show.value = true
  diff.value = undefined
  run(async () => {
    rows.value = await list(path)
  })
}
function compare(n: number) {
  run(async () => {
    diff.value = await api(path + '/' + n + '/compare?to=' + props.node.revision_no)
  })
}
function restore() {
  if (
    !diff.value ||
    props.node.locked ||
    !confirm('将选定版本恢复为新的大纲版本？当前内容会保留在历史中。')
  )
    return
  run(async () => {
    await api(path + '/' + diff.value!.before.revision_no + '/restore', 'POST', {
      lock_version: props.node.lock_version,
    })
    show.value = false
    emit('changed')
  })
}
</script>
<template>
  <button class="outline" @click="open"><History />版本历史</button>
  <Modal wide v-if="show" title="大纲版本历史" @close="!busy && (show = false)"
    ><div class="stack">
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <div class="grid side">
        <aside class="stack">
          <button
            v-for="r in rows"
            :key="r.revision_no"
            class="item"
            :class="{ chosen: r.revision_no === diff?.before.revision_no }"
            :disabled="busy || r.revision_no === node.revision_no"
            @click="compare(r.revision_no)"
          >
            第 {{ r.revision_no }} 版 · {{ r.title }}
          </button>
        </aside>
        <div v-if="diff" class="stack">
          <h3>第 {{ diff.before.revision_no }} 版与当前版本</h3>
          <div class="grid">
            <p class="prose">{{ diff.before.body }}</p>
            <p class="prose">{{ diff.after.body }}</p>
          </div>
          <pre>{{ diff.diff || '标题和内容相同' }}</pre>
          <p v-if="node.locked">请先解除锁定再恢复。</p>
          <button v-else class="primary right" :disabled="busy" @click="restore">恢复为新版本</button>
        </div>
        <p v-else>{{ rows.length > 1 ? '选择历史版本，对照当前大纲。' : '暂无更早的版本。' }}</p>
      </div>
    </div></Modal
  >
</template>
<style scoped>
pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
