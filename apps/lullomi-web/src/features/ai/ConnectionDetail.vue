<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChartNoAxesColumn, PenLine, Plug, Plus, ShieldCheck, Trash2 } from '@lucide/vue'
import { api, useAction, type S } from '../../shared/http'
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
function allowLeave() {
  const dirty = editing.value
    ? endpoint.value !== props.row.endpoint || protocol.value !== props.row.protocol || secret.value
    : modelName.value || inputPrice.value || outputPrice.value || currency.value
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
  selectedModel.value = ''
  modelName.value = ''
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
      } else await api(path + '/test', 'POST')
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
  notice.value = ''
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
  if (!modelName.value.trim()) return
  modelBusy.value = true
  try {
    const prices = pricing.value
      ? {
          input_price: inputPrice.value,
          output_price: outputPrice.value,
          currency: currency.value.toUpperCase(),
        }
      : {}
    const result = await api<{ existing: boolean }>(path + '/profiles', 'POST', {
      model_name: modelName.value.trim(),
      ...prices,
    })
    notice.value = result.existing ? '此模型已添加' : '模型已添加到个人配置'
    modelName.value = ''
    selectedModel.value = ''
    pricing.value = false
    inputPrice.value = outputPrice.value = currency.value = ''
    await props.refresh()
  } catch (e) {
    notice.value = e instanceof Error ? e.message : '添加模型失败'
  } finally {
    modelBusy.value = false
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
          <b>模型名称</b>
          <p>{{ model.model_name }}</p>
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
      <section class="panel stack">
        <h3>添加模型</h3>
        <p>先拉取服务商目录并选定模型，再添加到个人配置。没有目录接口时可以手动填写模型名称。</p>
        <div class="row wrap">
          <button type="button" class="outline" :disabled="busy || modelBusy || !authorized || !row.secret_configured" @click="fetchModels">
            {{ modelBusy ? '正在读取…' : '拉取可添加的模型' }}
          </button>
          <template v-if="models.length">
            <select v-model="selectedModel" aria-label="选择拉取到的模型" @change="chooseModel">
              <option value="">从目录选择模型</option>
              <option v-for="item in models" :key="item.id" :value="item.id">{{ item.name }} · {{ item.id }}</option>
            </select>
          </template>
        </div>
        <label>模型名称<input v-model.trim="modelName" maxlength="200" required placeholder="选择目录模型或手动填写" /></label>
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
        <button type="button" class="primary" :disabled="modelBusy || !authorized || !modelName.trim()" @click="addModel">添加到个人配置</button>
      </section>
      <div v-if="!authorized" class="panel stack">
        <h3>核对模型服务地址</h3>
        <p>调用已暂停。请核对上方地址和模型。内网地址须由部署者核准，作品外发仍需单独授权。</p>
        <button type="button" class="primary right" :disabled="busy" @click="perform('authorize')">
          确认授权此地址
        </button>
      </div>
      <div class="row between wrap">
        <button type="button" class="danger" :disabled="busy" @click="perform('remove')">
          <Trash2 />删除连接</button
        ><button type="button" :disabled="busy || !authorized" class="outline" @click="perform('test')">
          <Plug />测试连接
        </button>
      </div>
    </template>
    <p class="error" role="alert" v-if="error">{{ error }}</p>
    <p role="status" v-if="notice">{{ notice }}</p>
    <slot />
  </article>
</template>
<style scoped>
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
