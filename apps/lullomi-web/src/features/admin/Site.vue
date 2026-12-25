<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import {
  Activity,
  Users,
  ShieldCheck,
  KeyRound,
  BookCheck,
  DatabaseBackup,
  Settings2,
  ScrollText,
  RefreshCw,
  ArrowLeft,
  Copy,
} from '@lucide/vue'
import { api, list, taskLabels, useAction, type S } from '../../shared/http'
import { session } from '../../shared/session'
import Modal from '../../shared/Modal.vue'
import Moderation from './Moderation.vue'
const sections = [
  ['overview', '运行概览', Activity],
  ['accounts', '账号管理', Users],
  ['registration', '注册与验证', ShieldCheck],
  ['invites', '邀请码', KeyRound],
  ['moderation', '公共资源审核', BookCheck],
  ['backup', '备份与恢复', DatabaseBackup],
  ['settings', '运行配置', Settings2],
  ['audit', '操作日志', ScrollText],
] as const
const profiles = [
  ['A', '轻量', 1],
  ['B', '标准', 2],
  ['C', '高性能', 8],
] as const
const user = session(),
  { run, error, busy } = useAction(),
  tab = ref('overview'),
  policy = ref<S['SiteOptions']>(),
  ready = ref(false),
  revision = ref(0)
const authors = ref<S['AuthorInfo'][]>([]),
  jobs = ref<S['JobInfo'][]>([]),
  invites = ref<S['InviteInfo'][]>([]),
  audit = ref<S['AuditInfo'][]>([]),
  backups = ref<S['BackupInfo'][]>([]),
  pending = ref(0),
  target = ref<S['AuthorInfo']>()
const message = ref(''),
  q = ref(''),
  disabledOnly = ref(false),
  days = ref(7),
  code = ref<S['InviteResult']>(),
  range = ref(0),
  limit = ref(30)
const point = ref<S['BackupInfo']>()
const drill = ref(false)
const outstanding = computed(() => backups.value.some((b) => b.entries[0]?.status === 'queued'))
const verified = (b: S['BackupInfo']) => !!b.verified_at && b.entries[0]?.status === 'verified'
const retention = ref({ daily: 14, weekly: 8, monthly: 6 })
const title = computed(() => sections.find((s) => s[0] === tab.value)?.[1]),
  running = computed(() => jobs.value.filter((j) => j.status === 'running').length)
const names: Record<string, string> = {
  enable: '启用账号',
  disable: '停用账号',
  policy_updated: '更新站点设置',
  submission_approved: '通过公开分享',
  submission_rejected: '退回公开分享',
  invite_created: '签发邀请码',
  invite_revoked: '撤销邀请码',
}
const kinds: Record<string, string> = {
  write: '写作',
  review: '审稿',
  debug: '调试',
  analysis: '旧稿分析',
  study: '拆书',
  extract: '提取',
  question: '问答',
  backup: '备份',
}
const date = (v: string) => new Date(v).toLocaleString('zh-CN', { hour12: false })
const inviteState = (v: S['InviteInfo']) =>
  v.revoked_at
    ? '已撤销'
    : v.redeemed_at
      ? '已使用'
      : Date.parse(v.expires_at) <= Date.now()
        ? '已过期'
        : '可使用'
const account = (id: string | null) =>
  authors.value.find((a) => a.id === id)?.username || id?.slice(0, 8) || '系统'
const people = computed(() =>
  authors.value.filter(
    (a) =>
      (!disabledOnly.value || !a.is_enabled) &&
      (a.username + a.display_name).toLowerCase().includes(q.value.toLowerCase()),
  ),
)
const events = computed(() =>
  audit.value.filter(
    (a) =>
      (!range.value || Date.parse(a.occurred_at) >= Date.now() - range.value * 86400000) &&
      [a.action, names[a.action], a.target_id, a.request_id, account(a.actor_id)]
        .join(' ')
        .includes(q.value),
  ),
)
async function load() {
  const k = tab.value
  const p = await api<S['SiteOptions']>('/admin/policy')
  policy.value = p
  retention.value = {
    daily: Number(p.retention.daily ?? 14),
    weekly: Number(p.retention.weekly ?? 8),
    monthly: Number(p.retention.monthly ?? 6),
  }
  if (k === 'overview') {
    const [health, work, unread] = await Promise.all([
      api<S['StatusResult']>('/health/ready'),
      list<S['JobInfo']>('/admin/jobs'),
      list<S['PendingSubmission']>('/admin/submissions'),
    ])
    ready.value = health.status === 'ready'
    jobs.value = work
    pending.value = unread.length
  }
  if (k === 'backup' || k === 'overview') backups.value = await list('/admin/backups')
  if (k === 'accounts' || k === 'audit') authors.value = await list('/admin/authors')
  if (k === 'invites') invites.value = await list('/admin/invites')
  if (k === 'audit') audit.value = await list('/admin/audit')
  if (k === 'moderation') revision.value++
}
function open(k: string) {
  run(async () => {
    if (!user.me?.is_staff) return
    tab.value = k
    code.value = undefined
    message.value = q.value = ''
    limit.value = 30
    disabledOnly.value = false
    policy.value = undefined
    await load()
  })
}
onMounted(() => open(tab.value))
function save() {
  run(async () => {
    const s = policy.value!
    message.value = ''
    const data =
      tab.value === 'registration'
        ? {
            registration_mode: s.registration_mode,
            verify_email: s.verify_email,
            mail_reset: s.mail_reset,
          }
        : tab.value === 'backup'
          ? { retention: retention.value, backup_time_utc: s.backup_time_utc }
          : {
              resource_profile: s.resource_profile,
              worker_limit: s.worker_limit,
              upload_bytes: s.upload_bytes,
              storage_bytes: s.storage_bytes,
            }
    policy.value = await api('/admin/policy', 'PATCH', data)
    message.value = '已更新站点设置'
  })
}
function access(a: S['AuthorInfo']) {
  run(async () => {
    const row = await api<S['AuthorAccess']>('/admin/authors/' + a.id, 'PATCH', {
      enabled: !a.is_enabled,
    })
    a.is_enabled = row.is_enabled
    target.value = undefined
    message.value = a.is_enabled ? '账号已启用' : '账号已停用'
  })
}
function issue() {
  run(async () => {
    code.value = undefined
    message.value = ''
    code.value = await api('/admin/invites', 'POST', { days: days.value })
    invites.value = await list('/admin/invites')
  })
}
function revoke(id: string) {
  run(async () => {
    await api('/admin/invites/' + id + '/revoke', 'POST')
    if (code.value?.id === id) code.value = undefined
    invites.value = await list('/admin/invites')
    message.value = '邀请码已撤销'
  })
}
function copy() {
  run(async () => {
    await navigator.clipboard.writeText(code.value!.code)
    message.value = '已复制邀请码'
  })
}
// 只轮询已提交的备份，不自动重新提交，也不重置未保存的保留策略。
watch([tab, outstanding, backups], ([section, pending], _, onCleanup) => {
  if (section !== 'backup' || !pending) return
  let current = true
  const timer = window.setTimeout(async () => {
    try {
      const rows = await list<S['BackupInfo']>('/admin/backups')
      if (current) {
        backups.value = rows
        if (!outstanding.value) message.value = '备份状态已更新'
      }
    } catch {
      if (current) error.value = '未能读取备份状态，请刷新恢复点列表。'
    }
  }, 3000)
  onCleanup(() => {
    current = false
    window.clearTimeout(timer)
  })
})
function previewPoint(backupInfo: S['BackupInfo']) {
  point.value = backupInfo
  drill.value = false
}
function backup() {
  run(async () => {
    message.value = ''
    await api('/admin/backups', 'POST')
    message.value = '备份任务已提交'
    backups.value = await list('/admin/backups')
  })
}
function selectProfile(k: string, n: number) {
  if (policy.value) {
    policy.value.resource_profile = k
    policy.value.worker_limit = n
  }
}
</script>
<template>
  <main v-if="user.me?.is_staff" class="workspace site">
    <Teleport defer to="#section-nav">
      <nav aria-label="站点管理">
        <h2>站点管理</h2>
        <button
          v-for="[k, v, icon] in sections"
          class="item"
          :key="k"
          :class="{ chosen: tab === k }"
          :disabled="busy"
          @click="open(k)"
        >
          <component :is="icon" />{{ v }}
        </button>
        <RouterLink to="/" class="item"><ArrowLeft />返回书架</RouterLink>
      </nav>
    </Teleport>
    <section class="stack">
      <header class="row between wrap">
        <h1>{{ title }}</h1>
        <button class="outline" :disabled="busy" @click="open(tab)"><RefreshCw />刷新</button>
      </header>
      <p v-if="message" role="status">{{ message }}</p>
      <p v-if="error && !target" class="error" role="alert">{{ error }}</p>
      <template v-if="policy"
        ><template v-if="tab === 'overview'"
          ><div class="metrics">
            <div>
              <small>当前档位</small>
              <h2>
                {{ profiles.find((p) => p[0] === policy?.resource_profile)?.[1] }}
                {{ policy.resource_profile }}
              </h2>
            </div>
            <div>
              <small>运行中任务</small>
              <h2>{{ running }} / {{ policy.worker_limit }}</h2>
            </div>
            <button @click="open('moderation')">
              <small>待审公共资源</small>
              <h2>{{ pending }} 项</h2>
            </button>
            <div>
              <small>上次验证备份</small>
              <h2>{{ backups.find((b) => b.verified_at)?.verified_at?.slice(0, 10) || '暂无' }}</h2>
            </div>
          </div>
          <div class="grid">
            <section class="card stack">
              <h2>服务状态</h2>
              <p class="rule">API 与数据库　{{ ready ? '已就绪' : '待确认' }}</p>
              <p class="rule">
                排队任务　{{ jobs.filter((r) => r.status === 'queued').length }} 项
              </p>
              <p>工作进程请在部署端查看运行状态。</p>
              <button class="outline" @click="open('settings')">查看运行配置</button>
            </section>
            <section class="card stack">
              <h2>后台任务</h2>
              <p v-if="!jobs.length">暂无任务。</p>
              <div v-for="j in jobs.slice(0, 8)" :key="j.id" class="rule">
                <div class="row between wrap">
                  <strong>{{ kinds[j.kind] || j.kind }}</strong><span>{{
                    taskLabels[j.status] || j.status
                  }}</span>
                </div>
                <small>{{ date(j.created_at) }}　{{ j.queue_reason }}</small>
              </div>
            </section>
          </div>
          <p class="panel">
            站点管理只展示运行状态。作者的作品、提示词和模型密钥保持私有。
          </p></template
        >
        <template v-if="tab === 'accounts'"
          ><div class="row between wrap">
            <div class="tabs">
              <button :class="{ active: !disabledOnly }" @click="disabledOnly = false">
                全部账号</button
              ><button :class="{ active: disabledOnly }" @click="disabledOnly = true">
                已停用
              </button>
            </div>
            <input type="search" aria-label="搜索账号" placeholder="搜索账号" v-model.trim="q" />
          </div>
          <div class="card stack">
            <div class="row rule wrap" v-for="a in people.slice(0, limit)" :key="a.id">
              <div class="grow">
                <strong>{{ a.display_name }}</strong>
                <p>{{ a.username }} · {{ date(a.created_at) }}</p>
              </div>
              <small>{{ a.is_staff ? '管理员' : '作者' }}</small><span>{{
                a.is_enabled ? '正常' : '已停用'
              }}</span
              ><button
                class="outline"
                v-if="!a.is_staff"
                :disabled="busy"
                @click="a.is_enabled ? (target = a) : access(a)"
              >
                {{ a.is_enabled ? '停用' : '启用' }}
              </button>
            </div>
            <p v-if="!people.length">未找到匹配的账号。</p>
            <button v-if="limit < people.length" @click="limit += 30">显示更多</button>
          </div></template
        >
        <form v-if="tab === 'registration'" @submit.prevent="save" class="grid">
          <section class="card stack">
            <h2>注册方式</h2>
            <label
              class="row rule"
              v-for="(v, k) in { open: '公开注册', invite: '仅限邀请码', closed: '关闭注册' }"
              :key="k"
              ><input type="radio" :value="k" v-model="policy.registration_mode" />{{ v }}</label
            ><label class="row"
              ><input type="checkbox" v-model="policy.verify_email" />启用邮箱验证</label
            ><label class="row"
              ><input type="checkbox" v-model="policy.mail_reset" />开启邮件找回密码</label
            ><button class="primary" :disabled="busy">保存站点设置</button>
          </section>
          <section class="card stack">
            <h2>发信设置</h2>
            <p>请在服务器配置发信服务。启用邮件功能时将检查连接，失败会保留原配置。</p>
            <button class="outline" type="button" @click="open('invites')">管理邀请码</button>
          </section>
        </form>
        <template v-if="tab === 'invites'"
          ><div class="grid">
            <form class="card stack" @submit.prevent="issue">
              <h2>签发邀请码</h2>
              <label
                >有效天数<input type="number" required min="1" max="90" v-model.number="days"
              /></label>
              <p>每枚邀请码只能注册一个账号。邮箱验证沿用本站配置。</p>
              <button class="primary" :disabled="busy">生成邀请码</button>
            </form>
            <article class="stack card" v-if="code">
              <h2>新邀请码</h2>
              <p class="panel">{{ code.code }}</p>
              <small>仅显示一次，请妥善保存。</small
              ><button class="outline" @click="copy"><Copy />复制邀请码</button>
            </article>
          </div>
          <section class="card stack">
            <h2>最近签发</h2>
            <div class="row rule wrap" v-for="v in invites.slice(0, limit)" :key="v.id">
              <span class="grow">{{ date(v.created_at) }} 签发</span
              ><small>{{ date(v.expires_at) }} 到期</small><span>{{ inviteState(v) }}</span
              ><button
                class="outline"
                v-if="inviteState(v) === '可使用'"
                :disabled="busy"
                @click="revoke(v.id)"
              >
                撤销
              </button>
            </div>
            <button v-if="invites.length > limit" @click="limit += 30">显示更多</button>
          </section></template
        >
        <Moderation
          v-if="tab === 'moderation'"
          :key="revision"
          @changed="pending = Math.max(0, pending - 1)"
        />
        <template v-if="tab === 'backup'"
          ><div class="grid">
            <form class="card stack" @submit.prevent="save">
              <div class="row between wrap">
                <h2>本地备份</h2>
                <span v-if="policy.backup_configured" class="badge">备份目录已配置</span>
              </div>
              <p v-if="!policy.backup_configured" class="error">
                请部署者先配置独立的备份目录，不能与附件目录重叠。配置完成前无法备份。
              </p>
              <div class="row wrap">
                <label class="grow">完整备份<input value="每天一次" readonly /></label>
                <label class="grow"
                  >执行时间（UTC）<input type="time" required v-model="policy.backup_time_utc"
                /></label>
              </div>
              <small
                >每日完整备份在指定时刻后的首次后台检查时执行。若当天已有校验通过的自动备份，修改时间从次日生效。</small
              >
              <div class="rule row between wrap">
                <strong>升级前创建恢复点</strong><small>由部署者在升级前执行</small>
              </div>
              <div class="rule row between wrap">
                <strong>完整性校验</strong><small>始终核对数据库与附件</small>
              </div>
              <h3>自动备份保留份数</h3>
              <small
                >每天、每周、每月各保留最新的有效副本，重复的恢复点只计一次。手动备份另行保管。</small
              >
              <div class="copies">
                <label
                  >每日<input
                    v-model.number="retention.daily"
                    type="number"
                    required
                    min="1"
                    max="3650" /></label
                ><label
                  >每周<input
                    v-model.number="retention.weekly"
                    type="number"
                    required
                    min="1"
                    max="520" /></label
                ><label
                  >每月<input
                    v-model.number="retention.monthly"
                    type="number"
                    required
                    min="1"
                    max="120"
                /></label>
              </div>
              <button class="primary" :disabled="busy">保存站点设置</button>
            </form>
            <section class="card stack">
              <div class="row between wrap">
                <h2>最近恢复点</h2>
                <button
                  @click="backup"
                  :disabled="busy || outstanding || !policy.backup_configured"
                  class="outline"
                >
                  {{ outstanding ? '等待备份完成' : '立即备份' }}
                </button>
              </div>
              <p>
                下方时间为本机时间。请部署者保留站点密钥并核验备份，在独立空库和空文件目录中恢复。
              </p>
              <p v-if="!backups.length">暂无备份。</p>
              <div
                class="rule row wrap"
                v-for="b in backups.slice(0, limit)"
                :key="b.id"
                :data-backup="b.id"
              >
                <div>
                  <strong>{{ date(b.created_at) }}</strong>
                  <p v-if="verified(b)">
                    {{ b.entries[0]?.automatic ? '每日备份' : '手动备份' }} · 已验证
                  </p>
                  <p v-else-if="b.entries[0]?.status === 'failed'" class="error">
                    备份失败，请检查磁盘空间和后台日志。
                  </p>
                  <p v-else>等待后台完成校验</p>
                </div>
                <button v-if="verified(b)" class="right outline tiny" @click="previewPoint(b)">
                  预览
                </button>
              </div>
              <Modal v-if="point" title="恢复点预览" @close="point = undefined">
                <div class="stack">
                  <h3>
                    {{ point.entries[0]?.automatic ? '每日备份' : '手动备份' }} ·
                    {{ date(point.created_at) }}
                  </h3>
                  <p>数据库完整副本 · {{ point.entries[0]?.files ?? '未记录' }} 份附件</p>
                  <p v-if="point.verified_at">备份时已校验 · {{ date(point.verified_at) }}</p>
                  <p class="panel">仅包含当时已同步至服务器的内容。恢复前请重新核对备份完整性。</p>
                  <button class="outline" :aria-expanded="drill" @click="drill = !drill">
                    恢复演练说明
                  </button>
                  <ol v-if="drill" class="stack">
                    <li>
                      由部署者在服务器上选取对应时刻的可信备份，以 site_backup --verify
                      复核清单和附件。
                    </li>
                    <li>
                      使用原站点配套密钥和服务版本，在独立空库及空附件目录中以 site_backup --restore
                      恢复。当前站点保持不变。
                    </li>
                    <li>
                      隔离外部模型后检查登录、稿件、附件与保存。历史任务应保持暂停，复核授权后再继续。
                    </li>
                  </ol>
                </div>
              </Modal>
              <button v-if="backups.length > limit" @click="limit += 30">显示更多</button>
            </section>
          </div></template
        >
        <form v-if="tab === 'settings'" class="stack" @submit.prevent="save">
          <div class="row wrap">
            <label v-for="[k, v, n] in profiles" :key="k" class="card row grow"
              ><input
                type="radio"
                :value="k"
                :checked="policy.resource_profile === k"
                @change="selectProfile(k, n)"
              />{{ v }} {{ k }}</label
            >
          </div>
          <div class="grid">
            <section class="card stack">
              <h2>任务与存储</h2>
              <label
                >并发任务上限<input
                  v-model.number="policy.worker_limit"
                  type="number"
                  required
                  min="1"
                  max="8" /></label
              ><label
                >单次上传上限（字节）<input
                  v-model.number="policy.upload_bytes"
                  type="number"
                  min="1"
                  required
                  :max="policy.storage_bytes" /></label
              ><label
                >每人文件容量（字节）<input
                  type="number"
                  required
                  :min="policy.upload_bytes"
                  v-model.number="policy.storage_bytes" /></label
              ><button class="primary" :disabled="busy">保存站点设置</button>
            </section>
            <section class="card stack">
              <h2>部署环境</h2>
              <p>
                可见处理器 {{ policy.recommendation.cpu_cores ?? '未知' }} 核 · 内存
                {{ policy.recommendation.memory_mib ?? '未知' }} MiB
              </p>
              <p>建议档位 {{ policy.recommendation.resource_profile ?? '待评估' }}</p>
              <p class="panel">
                任务并发与存储上限用于保护服务器资源。模型费用只统计，不限制调用。
              </p>
            </section>
          </div>
        </form>
        <template v-if="tab === 'audit'"
          ><div class="row between wrap">
            <input
              type="search"
              v-model.trim="q"
              placeholder="搜索操作、账号或请求编号"
              aria-label="搜索日志"
            /><select v-model.number="range" aria-label="时间范围">
              <option :value="0">全部时间</option>
              <option :value="7">最近七天</option>
              <option :value="30">最近三十天</option>
            </select>
          </div>
          <div class="card stack">
            <div v-for="v in events.slice(0, limit)" :key="v.id" class="rule">
              <div class="row between wrap">
                <strong>{{ names[v.action] || v.action }}</strong><span>{{
                  account(v.actor_id)
                }}</span
                ><small
                  >{{ date(v.occurred_at) }} ·
                  {{ v.outcome === 'success' ? '成功' : v.outcome }}</small
                >
              </div>
              <p>对象 {{ v.target_id || '—' }} · 请求 {{ v.request_id }}</p>
            </div>
            <p v-if="!events.length">暂无匹配的操作。</p>
            <button v-if="events.length > limit" @click="limit += 30">显示更多</button>
          </div></template
        >
      </template>
    </section>
    <Modal v-if="target" title="停用账号" @close="target = undefined"
      ><div class="stack">
        <p>
          确认停用 {{ target.username }}？这会退出该账号的所有会话，取消排队中和正在处理的任务。
        </p>
        <p role="alert" class="error" v-if="error">{{ error }}</p>
        <button class="primary" :disabled="busy" @click="access(target)">确认停用</button>
      </div></Modal
    >
  </main>
  <main v-else class="page stack">
    <h1>需要站点管理权限</h1>
    <RouterLink to="/">返回书架</RouterLink>
  </main>
</template>
<style scoped>
.copies {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.copies input,
input[type='time'] {
  width: 100%;
  min-width: 0;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}
.metrics > * {
  display: block;
  padding-left: 18px;
  border-left: 1px solid var(--line);
}
.metrics h2 {
  margin-top: 8px;
}
.grow {
  flex: 1 1 160px;
  min-width: 0;
}
.site input[type='search'],
.site select {
  max-width: 290px;
}
.rule p,
.rule span {
  overflow-wrap: anywhere;
}
.rule p {
  font-size: 13px;
}
.rule {
  padding: 8px 0;
}
@media (max-width: 1020px) {
  .metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
