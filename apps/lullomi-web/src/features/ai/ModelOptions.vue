<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { CircleHelp } from '@lucide/vue'
import { levels, limits, settingsError, type Settings } from './modelSettings'

const props = defineProps<{ protocol: string }>()
const options = defineModel<Settings>({ required: true })
const chat = computed(() => ['openai_compatible', 'opencode_go'].includes(props.protocol))
const responses = computed(() => props.protocol === 'openai_responses')
const anthropic = computed(() => props.protocol === 'anthropic_messages')
const error = computed(() => settingsError(options.value, props.protocol))
const help = ref('')
const canOmit = computed(() => options.value.thinking_levels.some((l) => l !== 'off'))
const capabilities = computed(
  () =>
    [
      ['supports_images', '图片', true, '标记模型支持图片输入。不会自动上传图片。'],
      ['supports_documents', 'PDF', true, '标记模型支持 PDF 输入。不会自动上传文件。'],
      [
        'available_for_subagents',
        '可供 AI 自动调度',
        true,
        '列为子任务候选。自动调用仍需单独设置默认模型和授权。',
      ],
      [
        'native_web_search',
        '原生联网搜索',
        responses.value || anthropic.value,
        '仅适用于 Responses 和 Anthropic Messages。允许服务商调用联网搜索，可能产生额外费用。',
      ],
      [
        'fast_mode',
        'Fast 模式',
        responses.value,
        '仅适用于 Responses。每次请求使用优先处理档位，服务商可能加价。',
      ],
      [
        'allow_empty_thinking_signature',
        '允许回放无签名思考',
        anthropic.value,
        '仅用于兼容无签名思考的 Anthropic Messages 端点，限同一模型本轮工具调用。',
      ],
    ] as const,
)
watch(
  () => props.protocol,
  () => {
    if (!chat.value) options.value.reasoning_effort = 'auto'
    for (const [key, , enabled] of capabilities.value) if (!enabled) options.value[key] = false
    help.value = ''
  },
)
function toggle(level: (typeof levels)[number]) {
  const s = options.value
  s.thinking_levels = levels.filter((l) =>
    l === level ? !s.thinking_levels.includes(l) : s.thinking_levels.includes(l),
  )
  const current = s.default_thinking_level
  if (!current || (current === 'omit' ? !canOmit.value : !s.thinking_levels.includes(current))) {
    s.default_thinking_level = s.thinking_levels[0] ?? null
  }
}
function setLimit(key: (typeof limits)[number]['key'], event: Event) {
  const input = event.target as HTMLInputElement
  options.value[key] = input.value === '' ? null : input.valueAsNumber
}
</script>

<template>
  <div class="options">
    <label
      >别名<input v-model="options.alias" autocomplete="off" placeholder="例如 fast，仅用于显示"
    /></label>
    <div class="limits">
      <div v-for="{ key, label, presets } in limits" :key="key">
        <label class="limit"
          >{{ label }}
          <input
            type="number"
            inputmode="numeric"
            min="1"
            max="2147483647"
            step="1"
            placeholder="默认"
            :value="options[key]"
            @input="setLimit(key, $event)"
          />
        </label>
        <div class="segments" role="group" :aria-label="label + '预设'">
          <button
            v-for="[name, n] in presets"
            type="button"
            :key="name"
            :title="n.toLocaleString() + ' Token'"
            :aria-pressed="options[key] === n"
            @click="options[key] = n"
          >
            {{ name }}
          </button>
        </div>
      </div>
    </div>
    <small>单位为 Token。留空沿用默认值，输入按字符估算，预留最大输出空间。</small>
    <section class="group">
      <div class="row"><strong>思考等级</strong><small>可多选</small></div>
      <div class="segments thinking" role="group" aria-label="思考等级">
        <button
          v-for="level in levels"
          type="button"
          :key="level"
          :aria-pressed="options.thinking_levels.includes(level)"
          @click="toggle(level)"
        >
          {{ level }}
        </button>
      </div>
      <div class="selectors">
        <label
          >默认思考等级<select
            v-model="options.default_thinking_level"
            :disabled="!options.thinking_levels.length"
          >
            <option v-if="!options.thinking_levels.length" :value="null">跟随服务商</option>
            <option v-if="canOmit" value="omit">不指定</option>
            <option v-for="l in options.thinking_levels" :key="l" :value="l">{{ l }}</option>
          </select></label
        >
        <label
          >思考协议<select
            v-model="options.thinking_protocol"
            title="Anthropic Messages 使用此项切换思考方式"
          >
            <option value="legacy">标准</option>
            <option value="adaptive">自适应</option>
          </select></label
        >
        <label v-if="chat"
          >思考强度参数<select
            v-model="options.reasoning_effort"
            title="自动模式仅在启用思考时发送 reasoning_effort。选择发送可为 off 显式指定 none。"
          >
            <option value="auto">自动</option>
            <option value="send">发送</option>
            <option value="omit">不发送</option>
          </select></label
        >
      </div>
      <small v-if="options.thinking_protocol === 'adaptive' && !anthropic">已保存自适应偏好，仅在 Anthropic Messages 下生效。</small>
    </section>
    <section class="group">
      <strong>能力</strong>
      <div class="checks">
        <div v-for="[key, label, enabled, hint] in capabilities" :key="key" class="capability">
          <label class="row" :class="{ disabled: !enabled }" :title="hint"
            ><input type="checkbox" v-model="options[key]" :disabled="!enabled" />{{ label }}</label
          >
          <button
            class="help"
            type="button"
            :aria-label="label + '说明'"
            :title="hint"
            :aria-expanded="help === key"
            @click="help = help === key ? '' : key"
          >
            <CircleHelp />
          </button>
        </div>
      </div>
      <small v-if="help" class="hint">{{ capabilities.find((c) => c[0] === help)?.[3] }}</small>
      <small v-if="options.native_web_search || options.fast_mode" role="status"
        >{{ options.native_web_search ? '服务商可调用联网搜索。' : ''
        }}{{ options.fast_mode ? '将请求优先处理。' : '' }}这些选项可能产生额外费用。</small
      >
    </section>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
  </div>
</template>

<style scoped>
.options {
  container-type: inline-size;
  display: grid;
  gap: 14px;
  color: var(--ink);
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}
.group {
  border-top: 1px solid var(--line);
  padding-top: 14px;
  display: grid;
  gap: 12px;
  min-width: 0;
}
.limits,
.checks,
.selectors {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 20px;
}
.selectors {
  grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
}
.limits + small {
  margin-top: -6px;
}
.limit {
  flex-direction: row;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
  white-space: nowrap;
}
.limit input {
  text-align: right;
  max-width: 55%;
  min-height: 36px;
  padding: 6px 10px;
  font-variant-numeric: tabular-nums;
}
.segments {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  background: var(--desk);
  border-radius: 14px;
  padding: 4px;
  gap: 3px;
}
.segments button {
  min-height: 33px;
  border-radius: 11px;
  font-size: 13px;
  color: var(--muted);
  transition: background 0.15s;
}
.segments button:hover {
  background: var(--soft);
  color: var(--ink);
}
.segments button[aria-pressed='true'] {
  background: var(--primary);
  color: var(--paper);
  font-weight: 600;
}
.thinking {
  grid-template-columns: repeat(7, minmax(0, 1fr));
}
.thinking button {
  font-size: 14px;
}
.checks {
  gap: 8px 20px;
}
.capability {
  display: flex;
  gap: 4px;
  align-items: center;
}
.capability label {
  cursor: pointer;
}
.capability .disabled {
  color: var(--muted);
  opacity: 0.72;
  cursor: default;
}
.help {
  color: var(--muted);
  width: 28px;
  height: 30px;
}
.help:hover,
.help[aria-expanded='true'] {
  color: var(--ink);
  background: var(--soft);
  border-radius: 50%;
}
.hint {
  border-left: 2px solid #8b9d83;
  padding-left: 10px;
}
@container (max-width: 560px) {
  .limits {
    grid-template-columns: 1fr;
  }
  .limit input {
    max-width: 50%;
  }
}
@container (max-width: 455px) {
  .thinking {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
  .checks {
    grid-template-columns: 1fr;
    gap: 5px;
  }
  .capability {
    justify-content: space-between;
  }
  .segments button {
    font-size: 12px;
  }
}
@container (max-width: 235px) {
  .segments:not(.thinking) {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .thinking {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
