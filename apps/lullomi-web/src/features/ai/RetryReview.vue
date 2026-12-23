<script setup lang="ts">
import { computed } from 'vue'
import { CircleCheck, CircleAlert, Clock, RefreshCw, BookOpen } from '@lucide/vue'
import Modal from '../../shared/Modal.vue'
import { taskLabels } from '../../shared/http'
import { stepsOf } from './workflow'
import { retrySummary, outputText, type RetrySnapshot } from './retry'
const props = defineProps<{ snapshot: RetrySnapshot; busy: boolean }>()
const emit = defineEmits<{ close: []; confirm: [] }>()
const task = computed(() => props.snapshot.task)
const summary = computed(() =>
  retrySummary(task.value, props.snapshot.rows, stepsOf(props.snapshot.flow?.definition)),
)
const outputs = computed(() =>
  summary.value.steps.filter((s) => s.status === 'completed' && s.saved),
)
const reasons: Record<string, string> = {
  model_error: '模型服务拒绝了本次请求。',
  invalid_review: '审核意见格式不完整。',
  missing_input: '缺少所需的输入。',
}
const status = (key: string) =>
  key === 'pending' ? '等待执行' : key === 'skipped' ? '已跳过' : taskLabels[key] || key
</script>
<template>
  <Modal wide title="重试前复核" @close="emit('close')">
    <div class="stack">
      <div class="row notice">
        <CircleAlert /><span
          >{{ reasons[task.queue_reason || ''] || '本次执行失败。'
          }}{{
            summary.failed.length ? summary.failed.join('、') + '未完成。' : ''
          }}已保留的结果可在这里回看。</span
        >
      </div>
      <div class="grid">
        <section class="stack panel">
          <h3>节点执行情况</h3>
          <small>{{ snapshot.flow?.title || '当前任务' }} · 第 {{ task.generation }} 次执行</small>
          <ul>
            <li v-for="step in summary.steps" :key="step.id" class="row">
              <CircleCheck v-if="step.status === 'completed'" /><CircleAlert
                v-else-if="step.status === 'failed'"
              /><Clock v-else /><span>{{ step.name }}</span
              ><small :class="{ badge: step.status === 'failed' }">{{ status(step.status) }}</small>
            </li>
            <li v-if="!summary.steps.length">当前任务没有独立的流程节点。</li>
          </ul>
        </section>
        <section class="stack results">
          <h3 class="row"><BookOpen />已返回的内容</h3>
          <p v-if="!outputs.length">暂无可回看的节点输出。</p>
          <article v-for="out in outputs" :key="out.id">
            <strong>{{ out.name }}</strong>
            <div class="prose">{{ outputText(task.outputs[out.id], out.review) }}</div>
          </article>
        </section>
      </div>
      <p>
        {{
          summary.single
            ? '仅补做这项审核。'
            : '任务将从未完成的步骤继续，后续节点仍按原流程执行。'
        }}系统会重新检查授权，新的模型调用计入用量。
      </p>
      <footer class="row wrap">
        <button class="outline" :disabled="busy" @click="emit('close')">暂不重试</button>
        <button class="primary" :disabled="busy" @click="emit('confirm')">
          <RefreshCw />{{ summary.single ? '只重试' + summary.single : '确认重试' }}
        </button>
      </footer>
    </div>
  </Modal>
</template>
<style scoped>
.notice {
  padding: 12px 16px;
  background: var(--soft);
  color: var(--ink);
  border-radius: 14px;
}
.grid {
  align-items: start;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
  gap: 26px;
}
.panel {
  gap: 8px;
}
.results,
.panel {
  max-height: 46dvh;
  overflow: auto;
  overflow-wrap: anywhere;
}
ul {
  padding: 0;
  margin: 0;
  list-style: none;
}
li {
  border-top: 1px solid var(--line);
  padding: 12px 0;
}
li small {
  margin-left: auto;
  flex-shrink: 0;
}
.prose {
  font-size: 16px;
  border-left: 2px solid var(--line);
  padding-left: 14px;
  margin: 8px 0;
  max-height: 20dvh;
  overflow: auto;
}
footer {
  justify-content: flex-end;
}
svg {
  flex-shrink: 0;
}
@media (max-width: 680px) {
  .grid {
    grid-template-columns: 1fr;
    gap: 16px;
  }
  .panel,
  .results {
    max-height: none;
  }
  footer {
    justify-content: space-between;
    gap: 6px;
  }
  footer button {
    padding-inline: 10px;
  }
}
</style>
