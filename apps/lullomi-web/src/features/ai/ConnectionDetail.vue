<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChartNoAxesColumn, PenLine, Plug, Plus, ShieldCheck, Trash2 } from '@lucide/vue'
import { api, message, modelTitle, useAction, type S } from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import ModelOptions from './ModelOptions.vue'
import { changed, newSettings, settingsError } from './modelSettings'
const props = defineProps<{ row: S['ConnectionInfo']; refresh: () => Promise<void> }>()
const emit = defineEmits<{ change: []; busy: [value: boolean] }>()
const protocolOptions = [
  ['openai_compatible', 'OpenAI Compatible'],
  ['opencode_go', 'OpenCode Go'],
  ['openai_responses', 'OpenAI Responses'],
  ['anthropic_messages', 'Anthropic Messages'],
  ['google_generative_ai', 'Google Generative AI'],
  ['google_interactions', 'Google Interactions'],
  ['google_vertex', 'Google Vertex AI API key'],
  ['pi_messages', 'Pi Messages'],
] as const
const { error, run, busy } = useAction()
const editing = ref(false),
  endpoint = ref(''),
  secret = ref(''),
  protocol = ref('openai_compatible'),
  notice = ref(''),
  models = ref<{ id: string; name: string }[]>([]),
  modelBusy = ref(false),
  selectedModel = ref(''),
  modelName = ref(''),
  pricing = ref(false),
  inputPrice = ref(''),
  outputPrice = ref(''),
  currency = ref('')
const authorized = computed(() => props.row.endpoint_version === props.row.authorized_version)
const path = '/connections/' + props.row.id
const adding = ref(newSettings())
const selected = ref<S['ModelProfileInfo']>()
const draft = ref(newSettings())
const saving = useAction()
const testId = ref(props.row.profiles[0]?.id ?? '')
let attempt: { body: string; key: string } | undefined
let addAttempt: { body: string; key: string } | undefined
function openSettings(profile: S['ModelProfileInfo']) {
  attempt = undefined
  saving.error.value = ''
  selected.value = profile
  draft.value = newSettings(profile.settings)
}
function canClose() {
  return !saving.busy.value && (!changed(draft.value, selected.value?.settings) || confirm('模型配置有未保存的修改，确定放弃吗？'))
}
function closeSettings() {
  if (canClose()) selected.value = undefined
}
function saveSettings() {
  const model = selected.value
  if (!model || settingsError(draft.value, props.row.protocol)) return
  saving.run(async () => {
    emit('busy', true)
    emit('change')
    try {
      const payload = { lock_version: model.lock_version, settings: draft.value }
      const body = JSON.stringify(payload)
      if (attempt?.body !== body) attempt = { body, key: crypto.randomUUID() }
      await api(path + '/profiles/' + model.id, 'PATCH', payload, undefined, attempt.key)
      await props.refresh()
      testId.value = model.id
      selected.value = undefined
      notice.value = '模型配置已保存'
    } finally {
      emit('busy', false)
    }
  })
}
function allowLeave() {
  if (modelBusy.value || busy.value || (selected.value && !canClose())) return false
  const dirty = editing.value
    ? endpoint.value !== props.row.endpoint || protocol.value !== props.row.protocol || secret.value
    : modelName.value || changed(adding.value) || inputPrice.value || outputPrice.value || currency.value
  return !dirty || confirm('模型连接有未保存的修改，确定离开吗？')
}
defineExpose({ allowLeave })
const price = (value: string) => value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
function edit(value: boolean) {
  if (value && !allowLeave()) return
  emit('change')
  notice.value = error.value = ''
  secret.value = ''
  models.value = []
  addAttempt = undefined
  selectedModel.value = ''
  modelName.value = ''
  adding.value = newSettings()
  pricing.value = false
  inputPrice.value = outputPrice.value = currency.value = ''
  endpoint.value = props.row.endpoint
  protocol.value = props.row.protocol
  editing.value = value
}
function perform(action: 'test' | 'authorize' | 'update' | 'remove') {
  if (action === 'remove' && !confirm('删除此连接后，依赖它的模型将不可用。确认删除？')) return
  run(async () => {
    emit('change')
    emit('busy', true)
    notice.value = ''
    try {
      if (action === 'remove') {
        await api(path, 'DELETE')
      } else if (action === 'update') {
        await api(path, 'PATCH', {
          lock_version: props.row.lock_version,
          endpoint: endpoint.value,
          secret: secret.value,
          protocol: protocol.value,
        })
        edit(false)
      } else if (action === 'authorize') {
        await api(path + '/authorize', 'POST', {
          endpoint: props.row.endpoint,
          endpoint_version: props.row.endpoint_version,
        })
      } else await api(path + '/test?profile_id=' + testId.value, 'POST')
      await props.refresh()
      if (action === 'test') notice.value = '模型连接测试通过'
      if (action === 'authorize') notice.value = '地址已授权，请测试连接。'
    } finally {
      emit('busy', false)
    }
  })
}
async function fetchModels() {
  modelBusy.value = true
  notice.value = '正在读取模型目录…'
  try {
    const result = await api<{ items: { id: string; name: string }[] }>(path + '/models')
    models.value = result.items
    selectedModel.value = result.items.some((item) => item.id === modelName.value)
      ? modelName.value
      : ''
    notice.value = result.items.length ? '已读取 ' + result.items.length + ' 个模型' : '服务商未返回可用模型'
  } catch (e) {
    notice.value = e instanceof Error ? e.message : '读取模型列表失败'
  } finally {
    modelBusy.value = false
  }
}
function chooseModel() {
  modelName.value = selectedModel.value
}
async function addModel() {
  if (busy.value || modelBusy.value || !authorized.value) return
  if (!modelName.value.trim() || settingsError(adding.value, props.row.protocol)) return
  modelBusy.value = true
  emit('busy', true)
  emit('change')
  notice.value = '正在添加模型…'
  try {
    const prices = pricing.value
      ? {
          input_price: inputPrice.value,
          output_price: outputPrice.value,
          currency: currency.value.toUpperCase(),
        }
      : {}
    const payload = {
      model_name: modelName.value.trim(),
      settings: adding.value,
      ...prices,
    }
    const body = JSON.stringify(payload)
    if (addAttempt?.body !== body) addAttempt = { body, key: crypto.randomUUID() }
    const result = await api<S['ModelProfileCreated']>(
      path + '/profiles', 'POST', payload, undefined, addAttempt.key,
    )
    await props.refresh()
    addAttempt = undefined
    notice.value = result.existing
      ? '此模型已添加。请从上方的模型配置修改，原配置已保留。'
      : '模型已添加到个人配置'
    testId.value = result.id
    adding.value = newSettings()
    modelName.value = ''
    selectedModel.value = ''
    pricing.value = false
    inputPrice.value = outputPrice.value = currency.value = ''
  } catch (e) {
    notice.value = message(e)
  } finally {
    modelBusy.value = false
    emit('busy', false)
  }
}
</script>
<template>
  <article class="card stack">
    <header class="row between wrap">
      <h2>{{ row.name }}</h2>
      <span class="badge row"><ShieldCheck />{{ authorized ? '地址已授权' : '待重新授权' }}</span>
    </header>
    <form v-if="editing" class="stack" @submit.prevent="perform('update')">
      <label>新服务地址<input type="url" required v-model.trim="endpoint" maxlength="1024" /></label>
      <label
        >接口协议<select v-model="protocol">
          <option v-for="[value, label] in protocolOptions" :key="value" :value="value">
            {{ label }}
          </option>
        </select></label>
      <label
        >新密钥<input
          type="password"
          v-model="secret"
          autocomplete="new-password"
          maxlength="5000"
          placeholder="留空将清除原密钥"
      /></label>
      <p class="panel">
        保存后原密钥立即移除，连接暂停调用。核对地址并重新授权后才可使用。即使地址不变，也请按需重新填写密钥。
        <span v-if="protocol !== row.protocol">切换协议会清除不兼容的模型选项，请在授权前核对。</span>
      </p>
      <div class="row wrap between">
        <button type="button" :disabled="busy" @click="edit(false)">取消</button
        ><button class="primary" :disabled="busy">保存并暂停调用</button>
      </div>
    </form>
    <template v-else>
      <div class="row between wrap">
        <b>服务地址</b
        ><button type="button" :disabled="busy" @click="edit(true)"><PenLine />修改地址或密钥</button>
      </div>
      <p class="address" dir="ltr">{{ row.endpoint }}</p>
      <div class="row between wrap">
        <b>接口协议</b>
        <span>{{ protocolOptions.find(([value]) => value === row.protocol)?.[1] || row.protocol }}</span>
      </div>
      <div class="row wrap">
        <span>{{ row.secret_configured ? '已配置密钥' : '未提供密钥' }}</span> ·
        <span>{{ row.tested_at ? '已测试' : '尚未测试' }}</span>
      </div>
      <section v-for="model in row.profiles" :key="model.id" class="stack rule">
        <div class="row wrap between">
          <div class="model-id">
            <strong>{{ model.settings.alias || model.model_name }}</strong>
            <p v-if="model.settings.alias">{{ model.model_name }}</p>
          </div>
          <button type="button" class="outline tiny" :disabled="!authorized || busy || modelBusy" @click="openSettings(model)"><PenLine />模型配置</button>
        </div>
        <div class="row wrap summary">
          <span v-if="model.settings.context_window">上下文 {{ model.settings.context_window.toLocaleString() }}</span>
          <span v-if="model.settings.max_tokens">最大输出 {{ model.settings.max_tokens.toLocaleString() }}</span>
          <span v-if="model.settings.default_thinking_level">思考 {{ model.settings.default_thinking_level === 'omit' ? '不指定' : model.settings.default_thinking_level }}</span>
          <span v-if="model.settings.supports_images">图片</span><span v-if="model.settings.supports_documents">PDF</span>
          <span v-if="model.settings.available_for_subagents">可调度</span><span v-if="model.settings.native_web_search">联网搜索</span>
          <span v-if="model.settings.fast_mode">Fast</span><span v-if="model.settings.allow_empty_thinking_signature">无签名回放</span>
        </div>
        <div class="row wrap between">
          <b>费用统计</b><RouterLink to="/usage"><ChartNoAxesColumn />用量与费用</RouterLink>
        </div>
        <p v-if="model.input_price != null && model.output_price != null">
          每百万 Token · {{ model.currency }}　输入 {{ price(model.input_price) }}　输出
          {{ price(model.output_price) }}
        </p>
        <p v-else>未提供完整单价，仍会记录调用和服务商返回的费用。</p>
      </section>
      <p v-if="authorized" class="panel row"><ShieldCheck />连接测试只发送示例文字，不包含书稿。</p>
      <form class="panel" @submit.prevent="addModel">
        <fieldset class="stack" :disabled="busy || modelBusy">
          <h3>添加模型</h3>
          <p>从服务商目录选择模型，或手动填写自定义模型 ID。</p>
          <div class="row wrap">
            <button type="button" class="outline" :disabled="!authorized || !row.secret_configured" @click="fetchModels">
              拉取可添加的模型
            </button>
            <template v-if="models.length">
              <select v-model="selectedModel" aria-label="选择拉取到的模型" @change="chooseModel">
                <option value="">从目录选择模型</option>
                <option v-for="item in models" :key="item.id" :value="item.id">{{ item.name }} · {{ item.id }}</option>
              </select>
            </template>
          </div>
          <label>模型名称<input v-model.trim="modelName" maxlength="200" required placeholder="选择目录模型或手动填写" /></label>
          <ModelOptions v-if="modelName || changed(adding)" v-model="adding" :protocol="row.protocol" />
          <div class="row wrap between"><h3>费用统计</h3><button type="button" :aria-expanded="pricing" @click="pricing=!pricing"><Plus v-if="!pricing"/>{{pricing?'不填单价':'选填单价'}}</button></div>
          <p>服务商返回的金额优先。价格未知时仍可调用。</p>
          <div v-if="pricing" class="stack">
            <small>每百万 Token 计价，支持 10 位小数。</small>
            <div class="grid">
              <label>输入单价<input inputmode="decimal" pattern="[0-9]{1,14}([.][0-9]{1,10})?" v-model.trim="inputPrice" required /></label>
              <label>输出单价<input inputmode="decimal" pattern="[0-9]{1,14}([.][0-9]{1,10})?" v-model.trim="outputPrice" required /></label>
            </div>
            <label>币种<input v-model.trim="currency" required maxlength="3" pattern="[A-Za-z]{3}" placeholder="CNY 或 USD" /></label>
          </div>
          <button class="primary" :disabled="!authorized || !modelName.trim() || !!settingsError(adding, row.protocol)">添加到个人配置</button>
        </fieldset>
      </form>
      <div v-if="!authorized" class="panel stack">
        <h3>核对模型服务地址</h3>
        <p>调用已暂停。请核对上方地址和模型。内网地址须由部署者核准，作品外发仍需单独授权。</p>
        <button type="button" class="primary right" :disabled="busy" @click="perform('authorize')">
          确认授权此地址
        </button>
      </div>
      <label v-if="row.profiles.length > 1">测试模型<select v-model="testId" :disabled="busy || !authorized">
        <option v-for="m in row.profiles" :key="m.id" :value="m.id">{{ modelTitle(m) }}</option>
      </select></label>
      <div class="row between wrap">
          <button type="button" class="danger" :disabled="busy || modelBusy" @click="perform('remove')">
          <Trash2 />删除连接</button
        ><button type="button" :disabled="busy || modelBusy || !authorized || !testId" class="outline" @click="perform('test')">
          <Plug />测试连接
        </button>
      </div>
    </template>
    <p class="error" role="alert" v-if="error">{{ error }}</p>
    <p role="status" v-if="notice">{{ notice }}</p>
    <slot />
    <Modal v-if="selected" :title="'模型配置 · ' + selected.model_name" wide @close="closeSettings">
      <form class="stack" @submit.prevent="saveSettings">
        <fieldset :disabled="saving.busy.value"><ModelOptions v-model="draft" :protocol="row.protocol" /></fieldset>
        <p v-if="saving.error.value" role="alert" class="error">{{ saving.error.value }}</p>
        <div class="row between">
          <button type="button" :disabled="saving.busy.value" @click="closeSettings">取消</button>
          <button class="primary" :disabled="saving.busy.value || !!settingsError(draft,row.protocol)">保存配置</button>
        </div>
      </form>
    </Modal>
  </article>
</template>
<style scoped>
fieldset { margin:0; padding:0; border:0; min-width:0 }
.model-id { min-width:0; font-size:16px }
.model-id p,.summary { font-size:13px }
.summary { gap:6px; color:var(--ink) }
.summary:empty { display:none }
.summary span { border-radius:10px; background:var(--soft); padding:3px 9px }
.address {
  background: var(--paper);
  padding: 12px 16px;
  border: 1px solid var(--line);
  border-radius: 12px;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.rule {
  display: flex;
  align-items: stretch;
  flex-direction: column;
}
</style>
