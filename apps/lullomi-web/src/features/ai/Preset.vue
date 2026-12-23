<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { CheckCircle2, CirclePause } from '@lucide/vue'
import { api, useAction, type Book, type S } from '../../shared/http'
type Preset = S['Preset']
type Stage = NonNullable<Preset['pauses']>[number]
defineProps<{ books: Book[] }>()
const emit = defineEmits<{ saved: [S['WorkflowDetail']] }>()
const { run, busy, error } = useAction(),
  title = ref(''),
  project = ref(''),
  mode = ref<Preset['mode']>('standard'),
  collab = ref<Preset['collaboration']>('auto')
const planning = ref(true),
  reviewers = ref<NonNullable<Preset['reviewers']>>(['continuity', 'style']),
  checks = ref<string[]>([]),
  selected = ref<string[]>([]),
  pauses = ref<Stage[]>([])
const names = {
  outline: '章纲策划',
  scenes: '场景拆解',
  writer: '正文生成',
  reviews: '并行审稿',
  revise: '按意见修订',
}
const plan = computed(() => mode.value !== 'fast' && planning.value),
  review = computed(() => mode.value !== 'fast' && !!reviewers.value.length)
const stages = computed(() => {
  const result: Stage[] = []
  if (plan.value) result.push('outline')
  if (mode.value === 'deep') result.push('scenes')
  result.push('writer')
  if (review.value) {
    result.push('reviews')
    if (selected.value.length) result.push('revise')
  }
  return result
})
watch(stages, (visible) => {
  pauses.value = pauses.value.filter((p) => visible.includes(p))
  if (!plan.value && collab.value === 'semi') collab.value = 'auto'
  if (!review.value) selected.value = []
})
const waiting = (stage: Stage) =>
  collab.value === 'guided' ||
  (collab.value === 'semi' && stage === 'outline') ||
  (collab.value === 'custom' && pauses.value.includes(stage))
onMounted(() =>
  run(async () => {
    checks.value = (await api<S['AvailableChecks']>('/review-checks')).items
  }),
)
function create() {
  run(async () => {
    const body: Preset = {
      title: title.value,
      project_id: project.value || null,
      mode: mode.value,
      collaboration: collab.value,
      planning: plan.value,
      reviewers: review.value ? reviewers.value : [],
      revision_checks: review.value ? selected.value : [],
      pauses: collab.value === 'custom' ? pauses.value : [],
    }
    emit('saved', await api<S['WorkflowDetail']>('/workflows/presets', 'POST', body))
  })
}
</script>
<template>
  <form class="grid" @submit.prevent="create">
    <section class="card stack">
      <h2>单章写作</h2>
      <label>显示名称<input required maxlength="160" v-model.trim="title" /></label>
      <label
        >适用范围<select v-model="project">
          <option value="">个人 · 所有作品</option>
          <option v-for="b in books" :key="b.id" :value="b.id">{{ b.title }}</option>
        </select></label
      >
      <div class="grid">
        <label
          >写作预设<select v-model="mode">
            <option value="fast">快速</option>
            <option value="standard">标准</option>
            <option value="deep">深度</option>
          </select></label
        >
        <label
          >协作方式<select v-model="collab">
            <option value="auto">自动执行到候选</option>
            <option v-if="plan" value="semi">章纲后确认</option>
            <option value="guided">逐步确认</option>
            <option value="custom">自选确认点</option>
          </select></label
        >
      </div>
      <template v-if="mode !== 'fast'"
        ><label class="row"><input type="checkbox" v-model="planning" />星衍拟章纲</label>
        <h3>审核角色</h3>
        <div class="row wrap">
          <label class="row"
            ><input type="checkbox" value="continuity" v-model="reviewers" />明鉴 · 剧情与人物</label
          ><label class="row"
            ><input type="checkbox" value="style" v-model="reviewers" />清辞 · 文风与节奏</label
          >
        </div>
        <template v-if="review"
          ><h3>允许修订的检查项</h3>
          <p>留空只给意见。勾选后仅修订命中项，最多 {{ mode === 'deep' ? 2 : 1 }} 轮。</p>
          <div class="row wrap">
            <label class="row" v-for="c in checks" :key="c"
              ><input
                type="checkbox"
                v-model="selected"
                :value="c"
                :disabled="selected.length >= 12 && !selected.includes(c)"
              />{{ c }}</label
            >
          </div></template
        ></template
      >
    </section>
    <section class="card stack">
      <h2>本章流程</h2>
      <p v-if="collab === 'custom'">勾选需要暂停、等待你确认的步骤。</p>
      <div v-for="(s, i) in stages" :key="s" class="row rule wrap">
        <span class="spot">{{ i + 1 }}</span
        ><label class="row"
          ><input v-if="collab === 'custom'" type="checkbox" :value="s" v-model="pauses" />{{
            names[s]
          }}</label
        ><small class="right row" v-if="waiting(s)"><CirclePause />等待确认</small>
      </div>
      <p class="panel row"><CheckCircle2 />候选稿交由你审核。采纳、定稿和下一章都由你决定。</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button
        class="primary right"
        :disabled="busy || !title || (collab === 'custom' && !pauses.length)"
      >
        创建版本
      </button>
    </section>
  </form>
</template>
