<script setup lang="ts">
import { computed, ref, watch, onMounted } from 'vue'
import { Sparkles, Workflow, Check } from '@lucide/vue'
import { api, list, useAction, type S } from '../../shared/http'
import { verdict, type Bundle } from '../ai/packages'
import PackagePreview from '../ai/PackagePreview.vue'
const emit = defineEmits<{ changed: [] }>()
const status = ref('pending'),
  q = ref(''),
  selected = ref(''),
  reason = ref(''),
  message = ref('')
const rows = ref<S['PendingSubmission'][]>([]),
  { busy, run, error } = useAction()
const filtered = computed(() => rows.value.filter((r) => r.title.includes(q.value)))
const current = computed(() => filtered.value.find((r) => r.id === selected.value) || filtered.value[0])
watch(
  () => current.value?.id,
  () => {
    reason.value = ''
  },
)
async function load() {
  rows.value = await list('/admin/submissions?status=' + status.value)
}
function open(key: string) {
  run(async () => {
    selected.value = q.value = message.value = ''
    status.value = key
    rows.value = []
    await load()
  })
}
function decide(approved: boolean) {
  const row = current.value
  if (!row) return
  run(async () => {
    message.value = ''
    if (!approved && !reason.value.trim()) throw Error('请先填写退回原因。')
    await api('/admin/submissions/' + row.id + '/decisions', 'POST', {
      approved,
      note: reason.value.trim(),
    })
    rows.value = rows.value.filter((r) => r.id !== row.id)
    message.value = approved ? '已发布到站内库' : '已退回给作者'
    emit('changed')
  })
}
onMounted(() => open('pending'))
</script>
<template>
  <div class="tabs">
    <button
      v-for="(label, key) in verdict"
      :key="key"
      :disabled="busy"
      :class="{ active: key === status }"
      @click="open(key)"
    >
      {{ label }} {{ key === status ? rows.length : '' }}
    </button>
  </div>
  <p v-if="message" role="status">{{ message }}</p>
  <p v-if="error" role="alert" class="error">{{ error }}</p>
  <div class="grid side">
    <aside class="card stack">
      <h3>提交记录</h3>
      <input
        type="search"
        aria-label="搜索提交"
        v-model.trim="q"
        placeholder="搜索提交"
        :disabled="busy"
      /><button
        class="item"
        v-for="r in filtered"
        :key="r.id"
        :class="{ chosen: r.id === current?.id }"
        :disabled="busy"
        @click="selected = r.id"
      >
        <span class="spot"><Sparkles v-if="r.kind === 'skill'" /><Workflow v-else /></span>
        <div>
          <strong>{{ r.title }}</strong>
          <p>{{ r.kind === 'skill' ? '技能' : '工作流' }}</p>
        </div>
      </button>
      <p v-if="!busy && !filtered.length">暂无匹配的提交。</p>
    </aside>
    <article v-if="current" class="card stack">
      <div class="row between wrap">
        <h2>内容预览</h2>
        <small>当前站点 · {{ new Date(current.created_at).toLocaleString() }}</small>
      </div>
      <PackagePreview :data="current.sanitized_package as Bundle" />
      <p class="panel">请检查有无私人信息和超出用途的指令。审核通过后，站内作者可复制这份内容。</p>
      <template v-if="status === 'pending'"
        ><label
          >审核意见<textarea
            rows="3"
            v-model="reason"
            placeholder="退回时请说明作者需要修改的内容"
            maxlength="1000"
          />
        </label>
        <div class="row between wrap">
          <button class="outline" :disabled="busy" @click="decide(false)">退回并说明原因</button
          ><button class="primary" :disabled="busy" @click="decide(true)"><Check />审核通过</button>
        </div></template
      >
      <template v-else
        ><p>{{ current.note || '未附意见' }}</p>
        <small v-if="current.reviewed_at">{{
          new Date(current.reviewed_at).toLocaleString()
        }}</small></template
      >
    </article>
  </div>
</template>
<style scoped>
aside button {
  border: 1px solid var(--line);
}
aside button div {
  min-width: 0;
}
aside .chosen {
  border-color: var(--primary);
}
aside {
  max-height: 76vh;
  overflow: auto;
}
</style>
