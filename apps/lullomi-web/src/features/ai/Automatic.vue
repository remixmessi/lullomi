<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Check, Power } from '@lucide/vue'
import { api, profiles, useAction, type S } from '../../shared/http'
import { session } from '../../shared/session'
import { features, keys, defaultValue, presets, type Automatic, type Feature } from './automatic'
const props = defineProps<{ book?: S['BookSettings'] }>()
const emit = defineEmits<{ saved: [S['BookSettings']] }>()
const user = session(),
  models = ref<Awaited<ReturnType<typeof profiles>>>([]),
  { run, error, busy } = useAction(),
  notice = ref('')
const prefs = user.me!.preferences,
  config = prefs.auto_trigger as S['AuthorPreferences']['auto_trigger']
const preset = ref<Automatic['preset']>(config?.preset ?? 'balanced'),
  model = ref(String(prefs.default_model ?? '')),
  switches = ref<Partial<Record<Feature, boolean>>>({ ...config?.switches })
const overrides = ref<Automatic['overrides']>({
  ...props.book?.auto_trigger.overrides,
} as Automatic['overrides'])
const groups = [
  { title: '写作过程中', keys: keys.slice(0, 4) },
  { title: '审核与定稿', keys: keys.slice(4) },
]
const global = (k: Feature) => switches.value[k] ?? defaultValue(preset.value, k)
const text = (k: Feature) => (global(k) === 'workflow' ? '按工作流' : global(k) ? '开启' : '关闭')
function change(k: Automatic['preset']) {
  preset.value = k
  switches.value = {}
  notice.value = ''
}
function update(k: Feature, e: Event) {
  const value = (e.target as HTMLSelectElement).value
  if (value === 'inherit') delete switches.value[k]
  else switches.value[k] = value === 'on'
}
function disable() {
  if (props.book) keys.forEach((k) => (overrides.value[k] = 'off'))
  else change('conservative')
}
onMounted(() =>
  run(async () => {
    models.value = await profiles()
  }),
)
function save() {
  run(async () => {
    notice.value = ''
    if (props.book) {
      emit(
        'saved',
        await api<S['BookSettings']>('/projects/' + props.book.id, 'PATCH', {
          auto_trigger: overrides.value,
        }, '"' + props.book.lock_version + '"'),
      )
      return
    }
    const result = await api<S['AuthorProfile']>('/me/preferences', 'PATCH', {
      auto_trigger: { preset: preset.value, switches: switches.value },
      default_model: model.value || null,
    })
    if (user.me?.id === result.id) user.me = result
    notice.value = '已保存自动调用设置'
  })
}
</script>
<template>
  <form class="stack automatic" @submit.prevent="save" @change="notice = ''">
    <template v-if="!book"
      ><div class="row wrap">
        <label
          class="card row choice"
          v-for="(name, k) in presets"
          :key="k"
          :class="{ chosen: preset === k }"
          ><input type="radio" name="preset" :checked="preset === k" @change="change(k)" />{{
            name
          }}</label
        >
      </div>
      <label
        >默认模型<select v-model="model">
          <option value="">未设置</option>
          <option v-for="p in models" :key="p.id" :value="p.id">{{ p.title }}{{ p.availableForSubagents ? ' · 可调度' : '' }}</option>
        </select></label
      ><small>切换预设将重置个人逐项设置。已为作品单独设置的选项保持不变。</small></template
    >
    <template v-else
      ><p>
        《{{ book.title }}》 · 全局{{ presets[preset] }} ·
        {{ book.external_allowed ? '已授权外发' : '未授权外发' }}
      </p>
      <p>
        自动辅助模型　{{
          models.find((p) => p.id === book?.auto_trigger.model_profile_id)?.title || '尚未设置'
        }}　<RouterLink to="/automatic">个人设置</RouterLink>
      </p></template
    >
    <div class="grid">
      <section class="stack card" v-for="(g, i) in groups" :key="g.title">
        <h2>{{ g.title }}</h2>
        <div class="row between" v-if="i === 0">
          <strong>本地基础校对</strong><small>无需模型</small>
        </div>
        <label v-for="k in g.keys" :key="k" class="row between rule"
          ><span>{{ features[k] }}</span>
          <select v-if="book" :aria-label="features[k]" v-model="overrides[k]">
            <option value="inherit">跟随全局 · {{ text(k) }}</option>
            <option value="on">开启</option>
            <option value="off">关闭</option>
          </select>
          <select
            v-else
            :aria-label="features[k]"
            :value="switches[k] == null ? 'inherit' : switches[k] ? 'on' : 'off'"
            @change="update(k, $event)"
          >
            <option value="inherit">
              预设 ·
              {{
                defaultValue(preset, k) === 'workflow'
                  ? '按工作流'
                  : defaultValue(preset, k)
                    ? '开启'
                    : '关闭'
              }}
            </option>
            <option value="on">开启</option>
            <option value="off">关闭</option>
          </select></label
        >
      </section>
    </div>
    <p class="panel">
      启用后，获准外发的作品会将相应正文发送给模型。补全只生成一句候选。整章生成、旧稿分析仍由作者手动开始。模型费用仅统计。
    </p>
    <div class="row between wrap">
      <button class="outline" type="button" @click="disable"><Power />关闭所有自动辅助</button
      ><button class="primary" :disabled="busy">
        <Check />{{ book ? '保存本书设置' : '保存修改' }}
      </button>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
  </form>
</template>
<style scoped>
.choice {
  flex: 1 1 150px;
  cursor: pointer;
}
.choice.chosen {
  border-color: var(--primary);
  background: #e0e8d8;
}
.rule select {
  width: min(55%, 178px);
  font-size: 13px;
  padding-inline: 8px;
}
.rule {
  padding-top: 0;
}
.rule span {
  flex: 1;
}
.automatic .card {
  gap: 16px;
}
.automatic .grid {
  align-items: stretch;
}
@media (max-width: 1050px) {
  .automatic .grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
