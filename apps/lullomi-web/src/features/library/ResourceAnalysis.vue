<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Play, Search } from '@lucide/vue'
import Modal from '../../shared/Modal.vue'
import { api, branch, list, profiles, taskLabels, useAction, type Book, type S } from '../../shared/http'
import { useTask } from '../story/useTask'
const props = defineProps<{ asset: S['AssetInfo']; book: Book }>(),
  emit = defineEmits<{ close: []; updated: [S['AssetInfo']] }>()
const scope = branch(props.book),
  path = scope + '/resources',
  mode = ref('organize'),
  query = ref(''),
  model = ref(''),
  models = ref<Awaited<ReturnType<typeof profiles>>>([]),
  hits = ref<S['PassageMatch'][]>(),
  note = ref('')
const { run, busy, error } = useAction(),
  { task, reset, failure, monitor } = useTask(scope, async () => () => {})
const active = computed(() => busy.value || ['queued', 'running'].includes(task.value?.status || ''))
const proposal = computed(() => {
  const data = task.value?.resource_proposal as Record<string, unknown> | undefined
  if (
    !data ||
    task.value?.status !== 'completed' ||
    typeof data.summary !== 'string' ||
    typeof data.category !== 'string' ||
    !Array.isArray(data.tags)
  )
    return
  return {
    summary: data.summary,
    category: data.category,
    tags: data.tags.filter((t): t is string => typeof t === 'string'),
  }
})
const total = computed(() => hits.value?.reduce((n, h) => n + Array.from(h.text).length, 0) || 0)
watch([query, mode, model], () => {
  reset()
  hits.value = undefined
  note.value = error.value = ''
})
onMounted(() =>
  run(async () => {
    models.value = await profiles()
  }),
)
let previewGeneration = 0
function preview() {
  const generation = ++previewGeneration
  const requested = { query: query.value, mode: mode.value, model: model.value, book: props.book.id, checksum: props.asset.checksum }
  run(async () => {
    reset()
    hits.value = undefined
    note.value = ''
    const found = (
      await list<S['PassageMatch']>(path + '/search?q=' + encodeURIComponent(query.value))
    ).filter((h) => h.asset_id === props.asset.id)
    if(generation!==previewGeneration||requested.query!==query.value||requested.mode!==mode.value||requested.model!==model.value||requested.book!==props.book.id||requested.checksum!==props.asset.checksum)return
    if (!found.length) throw Error('未匹配段落，请检查关键词和当前作品授权。')
    if (found.some((h) => h.checksum !== props.asset.checksum))
      throw Error('资料已变化，请刷新后再核对。')
    hits.value = found
  })
}
function submit() {
  run(async () => {
    if (!model.value || !hits.value?.length || task.value) return
    const result = await api<S['ResourceTask']>(path + '/' + props.asset.id + '/analyze', 'POST', {
      mode: mode.value,
      query: query.value,
      model_profile_id: model.value,
      checksum: props.asset.checksum,
    })
    await monitor(result.task_id)
  })
}
function tags() {
  run(async () => {
    const p = proposal.value
    if (!p) return
    const saved = await api<S['AssetInfo']>('/resources/' + props.asset.id, 'PATCH', {
      tags: [...new Set([...props.asset.tags, p.category, ...p.tags])],
    })
    emit('updated', saved)
    note.value = '分类与标签已合并，原文保留。'
  })
}
</script>
<template>
  <Modal title="整理资料与剧情候选" wide @close="!busy && emit('close')"
    ><div class="stack">
      <p>《{{ book.title }}》 · {{ asset.title }}</p>
      <p role="alert" class="error" v-if="error || failure">{{ error || failure }}</p>
      <div class="grid">
        <form class="stack" @submit.prevent="preview">
          <label
            >处理方式<select :disabled="active" v-model="mode">
              <option value="organize">整理摘要与标签</option>
              <option value="plot">转为剧情候选</option>
            </select></label
          >
          <label
            >资料关键词<input v-model.trim="query" required maxlength="200" :disabled="active"
          /></label>
          <label
            >使用模型<select :disabled="active" v-model="model">
              <option value="">只查资料</option>
              <option v-for="m in models" :key="m.id" :value="m.id">{{ m.title }}</option>
            </select></label
          >
          <button class="outline" :disabled="active || !query"><Search />查找并预览</button>
          <p>
            查询不会调用模型。确认发送时，仅提交当前资料中匹配的段落及来源位置。请先在作品设置中允许外发。
          </p>
        </form>
        <section v-if="hits" class="panel stack">
          <h3>命中 {{ hits.length }} 段 · {{ total }} 字符</h3>
          <div class="scroll">
            <div class="rule" v-for="h in hits" :key="h.page + '-' + h.paragraph">
              <small>第 {{ h.page }} 页 · 第 {{ h.paragraph }} 段</small>
              <p class="prose">{{ h.text }}</p>
            </div>
          </div>
          <p v-if="total > 50000 || hits.length > 200" class="error">请缩小到 200 段、5 万字符以内。</p>
          <button
            v-else-if="model && !task"
            class="primary"
            :disabled="active || !!failure"
            @click="submit"
          >
            <Play />确认发送所列段落
          </button>
          <p v-if="task" role="status">{{ taskLabels[task.status] }}</p>
        </section>
      </div>
      <article class="card stack" v-if="proposal">
        <h3>整理建议</h3>
        <p class="prose">{{ proposal.summary }}</p>
        <div class="row wrap">
          <strong>{{ proposal.category }}</strong
          ><span v-for="tag in proposal.tags" class="badge">{{ tag }}</span>
        </div>
        <button v-if="!note" class="outline right" :disabled="busy" @click="tags">合并分类与标签</button>
        <p v-else role="status">{{ note }}</p>
      </article>
      <section v-if="task?.kind === 'planning' && task.status === 'completed'" class="card stack">
        <h3>待审核的剧情候选</h3>
        <p class="prose">{{ task.debug_output }}</p>
        <RouterLink class="primary right" :to="'/book/' + book.id + '?tab=outlines&task=' + task.id"
          >到故事大纲审核</RouterLink
        >
      </section>
    </div></Modal
  >
</template>
