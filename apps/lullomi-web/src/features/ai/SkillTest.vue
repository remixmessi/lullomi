<script setup lang="ts">
import { computed, ref, onUnmounted } from 'vue'
import { modelTitle, api, branch, useAction, taskLabels, type S, type Book } from '../../shared/http'
import { follow } from '../../shared/events'
import type { Recipe } from './packages'
const props = defineProps<{
  skill: Recipe
  books: Book[]
  connections: S['ConnectionInfo'][]
  versions: Recipe[]
}>()
const book = ref(props.skill.project_id || props.books[0]?.id),
  model = ref(''),
  sample = ref(''),
  { run, error, busy } = useAction()
const target = computed(() => props.books.find((b) => b.id === book.value))
const version = ref(props.skill.id),
  results = ref<{ version: number; sample: string; task?: S['TaskDetail'] }[]>([]),
  running = ref(false)
let stop: (() => void) | undefined,
  alive = true
onUnmounted(() => {
  alive = false
  stop?.()
})
function test() {
  run(async () => {
    const b = target.value,
      v = props.versions.find((s) => s.id === version.value)
    if (!v || !b || running.value) return
    const input = sample.value
    const job = await api<S['SampleTask']>('/skills/' + v.id + '/test', 'POST', {
      project_id: b.id,
      branch_id: b.main_branch_id,
      model_profile_id: model.value,
      sample: input,
    })
    if (!alive) return
    const path = branch(b) + '/tasks/' + job.task_id
    results.value.unshift({ version: v.version, sample: input })
    const row = results.value[0]
    running.value = true
    async function refresh() {
      if (!alive) return false
      try {
        row.task = await api<S['TaskDetail']>(path)
        running.value = ['queued', 'running'].includes(row.task.status)
        return running.value
      } catch {
        running.value = false
        error.value = '暂时无法读取任务，请到任务中心核对。'
        return false
      }
    }
    if ((await refresh()) && alive) stop = follow(path, refresh)
  })
}
</script>
<template>
  <form class="stack" @submit.prevent="test">
    <p>仅使用已保存版本和下方样例，测试结果不会写入正文。请先在写作台授权这本书使用外部模型。</p>
    <div class="grid">
      <label
        >授权作品<select required v-model="book" :disabled="!!skill.project_id">
          <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
        </select></label
      >
      <label
        >测试模型<select required v-model="model">
          <option disabled value="">选择模型</option>
          <optgroup v-for="c in connections" :key="c.id" :label="c.name">
            <option v-for="p in c.profiles" :key="p.id" :value="p.id">{{ modelTitle(p) }}</option>
          </optgroup>
        </select></label
      >
    </div>
    <label
      >测试版本<select v-model="version">
        <option v-for="s in versions" :key="s.id" :value="s.id">第 {{ s.version }} 版</option>
      </select></label
    >
    <label>测试样例<textarea rows="4" v-model="sample" maxlength="20000" required /></label>
    <button class="primary right" :disabled="!target || !model || running || busy">发送样例测试</button>
    <p class="error" v-if="error" role="alert">{{ error }}</p>
    <div class="grid">
      <article v-for="(r, i) in results" :key="i" class="panel stack">
        <strong>v{{ r.version }} · {{ taskLabels[r.task?.status || 'queued'] }}</strong
        ><small>{{ r.sample }}</small>
        <p class="prose">{{ r.task?.debug_output }}</p>
      </article>
    </div>
  </form>
</template>
