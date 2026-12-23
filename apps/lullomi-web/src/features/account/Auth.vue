<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { ArrowLeft, ArrowRight, Copy, KeyRound, LockKeyhole, Mail, UserRound } from '@lucide/vue'
import { api, Problem, useAction, type S } from '../../shared/http'
import { session } from '../../shared/session'
import Logo from '../../shared/Logo.vue'
import PasswordField from './PasswordField.vue'

const user = session()
const { error, run, busy } = useAction()
const options = ref<S['RegistrationOptions']>()
const invited = computed(() => options.value?.registration_mode === 'invite')
const verifyRequired = ref(false)
const screens = computed(() => ({
  login: ['登录', '登录'],
  register: invited.value
    ? ['凭邀请码注册', '兑换并创建账号']
    : options.value?.verify_email
      ? ['注册账号', '注册并验证邮箱']
      : ['用用户名注册', '创建账号'],
  code: ['保存一次性恢复码', verifyRequired.value ? '前往验证邮箱' : '前往登录'],
  closed: ['本站已关闭注册', '前往登录'],
  verify: ['验证邮箱', '验证邮箱'],
  forgot: ['找回密码', '发送重置邮件'],
  reset: ['重置密码', '保存并返回登录'],
  recover: ['使用恢复码找回', '重置密码并返回登录'],
}))
type Step = keyof typeof screens.value
const step = ref<Step>('login')
const login = computed(() => step.value === 'login')
const register = computed(() => step.value === 'register')
const resetting = computed(() => step.value === 'reset' || step.value === 'recover')
const username = ref(''),
  email = ref(''),
  invite = ref('')
const password = ref(''),
  confirm = ref(''),
  token = ref(''),
  recovery = ref('')
const shared = ref(false),
  remember = ref(false),
  saved = ref(false)
const note = ref(''),
  heading = ref<HTMLHeadingElement>()
function go(to: Step, message = '') {
  step.value = to
  note.value = message
  error.value = token.value = invite.value = password.value = confirm.value = recovery.value = ''
  saved.value = false
  if (to === 'register' || to === 'login') email.value = ''
  if (to === 'register' || (to === 'recover' && username.value.includes('@'))) username.value = ''
  void nextTick(() => heading.value?.focus({ preventScroll: true }))
}
function loadOptions() {
  return run(async () => {
    options.value = await api('/auth/options')
  })
}
onMounted(loadOptions)
function forgot() {
  go(options.value?.mail_reset ? 'forgot' : 'recover')
}
async function send(purpose: 'verify_email' | 'reset_password') {
  if (!email.value) throw Error('请填写注册时使用的邮箱。')
  await api('/auth/recovery', 'POST', { email: email.value, purpose } satisfies S['Email'])
  if (purpose === 'verify_email') go('verify', '如该邮箱待验证，请查收新的验证码。')
  else go('reset', '如该邮箱已验证，请查收重置码。')
}
async function copyCode() {
  try {
    await navigator.clipboard.writeText(recovery.value)
    note.value = '已复制。请保存在安全的位置。'
  } catch {
    throw Error('无法复制，请手动选中并保存恢复码。')
  }
}
async function submit() {
  note.value = ''
  if ((register.value || resetting.value) && password.value !== confirm.value)
    throw Error('两次输入的密码不一致，请重新核对。')
  try {
    switch (step.value) {
      case 'login':
        return await user.login({
          username: username.value,
          password: password.value,
          shared: shared.value,
          remember: remember.value && !shared.value,
        })
      case 'register': {
        const result = await api<S['Registration']>('/auth/register', 'POST', {
          username: username.value,
          password: password.value,
          email: email.value || undefined,
          invite_code: invite.value || undefined,
        })
        go('code')
        verifyRequired.value = result.verify_email
        recovery.value = result.recovery_code
        return
      }
      case 'code':
        if (saved.value) go(verifyRequired.value ? 'verify' : 'login')
        return
      case 'closed':
        return go('login')
      case 'verify':
        await api('/auth/verify', 'POST', { token: token.value })
        return go('login', '验证成功，请登录。')
      case 'forgot':
        return await send('reset_password')
      case 'recover':
      case 'reset': {
        const code = step.value === 'recover'
        await api('/auth/reset', 'POST', {
          method: code ? 'code' : 'email',
          username: code ? username.value : undefined,
          token: token.value,
          password: password.value,
        } satisfies S['Reset'])
        if (!code) username.value = email.value
        return go('login', '密码已修改，请重新登录。建议登录后换发恢复码。')
      }
    }
  } catch (e) {
    if (e instanceof Problem) {
      if (e.code === 'registration_closed') {
        if (options.value) options.value.registration_mode = 'closed'
        return go('closed')
      }
      if (e.code === 'verification_required') {
        if (username.value.includes('@')) email.value = username.value
        return go('verify')
      }
      if (e.status === 422) {
        if (step.value === 'verify') throw Error('验证码无效或已过期，请输入最新邮件中的验证码。')
        if (step.value === 'recover')
          throw Error('请核对用户名和恢复码。已用过或已换发的恢复码不能再次使用。')
        if (step.value === 'reset') throw Error('重置码无效或已过期，请重新申请。')
      }
    }
    throw e
  }
}
</script>

<template>
  <main class="auth">
    <section class="art">
      <Logo />
      <h1>AI 小说创作工作台</h1>
      <p>从第一章，到下一卷。</p>
    </section>
    <form class="stack" :key="step" @submit.prevent="run(submit)">
      <h1 ref="heading" tabindex="-1">{{ screens[step][0] }}</h1>
      <p v-if="login">
        {{ user.locked ? '会话已锁定，请用原账号重新登录。' : '继续创作，或从旧稿接着写。' }}
      </p>
      <p v-else-if="register">
        {{
          invited
            ? '本站仅限受邀作者注册。邀请码使用一次后失效。'
            : options?.verify_email
              ? '在本站创建个人写作空间，注册后请验证邮箱。'
              : '本站开放注册，无需验证邮箱。'
        }}
      </p>
      <p v-else-if="step === 'forgot'">输入注册时已验证的邮箱，接收密码重置码。</p>
      <p v-else-if="step === 'verify'">请填写最新邮件中的验证码。验证码在 30 分钟内有效。</p>
      <p v-else-if="step === 'recover'">使用用户名和一次性恢复码设置新密码。</p>
      <p v-else-if="step === 'closed'" class="notice">
        <LockKeyhole />已有账号仍可登录和找回密码。如需开通账号，请联系站点管理员。
      </p>
      <template v-else-if="step === 'code'">
        <p>请把恢复码和登录密码分开保管。</p>
        <code>{{ recovery }}</code>
        <div class="row between">
          <span class="muted">仅本次可见</span
          ><button class="outline tiny" type="button" :disabled="busy" @click="run(copyCode)">
            <Copy />复制
          </button>
        </div>
        <p class="notice warning">
          恢复码只能使用一次。用过或重新生成后，这一枚就会失效。请勿发送给他人。
        </p>
        <label class="row"
          ><input type="checkbox" v-model="saved" required />我已单独保存恢复码</label
        >
      </template>
      <label v-if="register && invited"
        >邀请码<input v-model.trim="invite" required autocomplete="off"
      /></label>
      <label v-if="login || register || step === 'recover'"
        >{{ login ? '用户名或邮箱' : '用户名' }}
        <div class="field">
          <input
            v-model.trim="username"
            autocomplete="username"
            :minlength="register ? 3 : 1"
            :maxlength="login ? 320 : 60"
            :placeholder="
              login
                ? '输入用户名或邮箱'
                : register
                  ? '3～60 个字母、汉字、数字、点、横线或下划线'
                  : '注册时的用户名'
            "
            required
          /><UserRound /></div
      ></label>
      <label v-if="register || step === 'verify' || step === 'forgot'"
        >{{ register && !options?.verify_email ? '邮箱（选填）' : '邮箱' }}
        <div class="field">
          <input
            type="email"
            v-model.trim="email"
            autocomplete="email"
            placeholder="输入邮箱地址"
            :required="step === 'forgot' || (register && options?.verify_email)"
          /><Mail /></div
      ></label>
      <label v-if="step === 'verify' || resetting"
        >{{ step === 'verify' ? '邮件验证码' : step === 'recover' ? '恢复码' : '邮件重置码' }}
        <div class="field">
          <input
            v-model.trim="token"
            autocomplete="one-time-code"
            type="password"
            required
          /><KeyRound /></div
      ></label>
      <PasswordField
        v-if="login || register || resetting"
        v-model="password"
        :label="resetting ? '新密码' : '密码'"
        :current="login"
      />
      <PasswordField
        v-if="register || resetting"
        v-model="confirm"
        :label="register ? '确认密码' : '再次输入新密码'"
      />
      <p v-if="register && !options?.verify_email" class="notice">
        <KeyRound />创建账号后请保存一次性恢复码。没有已验证的邮箱时，可用它重置密码。
      </p>
      <template v-if="login">
        <div>
          <div class="row between">
            <label class="row"
              ><input name="device" type="radio" v-model="shared" :value="false" />个人设备</label
            ><label class="row"
              ><input
                name="device"
                type="radio"
                v-model="shared"
                :value="true"
                @change="remember = false"
              />共享设备</label
            >
          </div>
          <small>共享设备不保留本机稿件，离开前请退出登录。</small>
        </div>
        <div class="row between">
          <label class="row"
            ><input type="checkbox" v-model="remember" :disabled="shared" />保持登录</label
          ><button type="button" :disabled="busy" @click="forgot">忘记密码？</button>
        </div>
      </template>
      <p v-if="note" role="status" class="notice">{{ note }}</p>
      <p v-if="error" role="alert" class="notice warning">{{ error }}</p>
      <button class="primary" :disabled="busy || (step === 'code' && !saved)">
        {{ busy ? '请稍候…' : screens[step][1] }}
      </button>
      <small v-if="resetting">重置成功后，原恢复码和其他设备上的登录会同时失效。</small>
      <div v-if="login" class="row wrap">
        <button v-if="!options && !busy" type="button" @click="loadOptions">
          重新读取注册方式
        </button>
        <button
          v-else-if="options?.registration_mode === 'closed'"
          type="button"
          :disabled="busy"
          @click="go('closed')"
        >
          本站已关闭注册
        </button>
        <template v-else-if="options"
          >还没有账号？<button type="button" :disabled="busy" @click="go('register')">
            <ArrowRight />注册账号
          </button></template
        >
        <button
          v-if="options?.verify_email"
          type="button"
          class="right"
          :disabled="busy"
          @click="go('verify')"
        >
          验证邮箱
        </button>
      </div>
      <div class="row between wrap" v-else-if="step !== 'code'">
        <button v-if="step !== 'closed'" type="button" :disabled="busy" @click="go('login')">
          <ArrowLeft />返回登录
        </button>
        <button
          v-if="step === 'verify'"
          type="button"
          :disabled="busy || !email"
          @click="run(() => send('verify_email'))"
        >
          <Mail />重新发送验证邮件
        </button>
        <button
          v-if="step === 'reset' || step === 'forgot' || step === 'closed'"
          type="button"
          :disabled="busy"
          @click="go('recover')"
        >
          <KeyRound />{{ step === 'closed' ? '使用一次性恢复码' : '使用恢复码' }}
        </button>
        <button v-if="step === 'forgot'" type="button" :disabled="busy" @click="go('reset')">
          已有邮件重置码
        </button>
        <button
          v-if="step === 'reset' || (step === 'recover' && options?.mail_reset)"
          type="button"
          :disabled="busy"
          @click="go('forgot')"
        >
          {{ step === 'reset' ? '重新申请重置码' : '通过邮箱找回' }}
        </button>
      </div>
    </form>
  </main>
</template>

<style scoped>
form h1:focus {
  outline: none;
}
.notice,
code {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 15px 18px;
  border-radius: 16px;
  background: var(--soft);
  color: var(--ink);
  font-size: 14px;
}
.warning {
  color: #914222;
  background: #f6e4d2;
}
code {
  padding: 24px;
  display: block;
  text-align: center;
  font-weight: 600;
  user-select: all;
  overflow-wrap: anywhere;
  font-size: 17px;
}
.auth {
  display: grid;
  grid-template-columns: 55% 45%;
  padding: 28px;
  min-height: 100dvh;
}
.art {
  padding: 54px;
  border-radius: 28px;
  background:
    linear-gradient(180deg, #f9ddaeab, transparent 48%, #0d312a3b),
    url('../../assets/harbor.png') 89% 50% / cover;
}
.art h1 {
  margin: 58px 0 8px;
  font-size: 38px;
}
.art p {
  font: 20px/2 var(--serif);
  color: var(--ink);
}
form {
  width: min(396px, 85%);
  margin: auto;
  gap: 22px;
}
form h1 {
  font-size: 36px;
}
form :deep(input:not([type='checkbox'], [type='radio'])) {
  height: 49px;
}
form .primary {
  height: 44px;
}
small {
  display: block;
  margin-top: 10px;
}
@media (max-width: 850px) {
  .auth {
    display: block;
    padding: 14px;
  }
  .art {
    padding: 24px;
    height: 215px;
    background-image:
      linear-gradient(90deg, #ffebc6bd, #ffebc64d 65%, transparent), url('../../assets/harbor.png');
    background-position: 80% 44%;
  }
  .art h1 {
    font-size: 24px;
    margin: 24px 0 0;
  }
  .art p {
    font-size: 16px;
  }
  form {
    margin: 30px auto;
    width: min(95%, 420px);
    gap: 16px;
  }
}
</style>
