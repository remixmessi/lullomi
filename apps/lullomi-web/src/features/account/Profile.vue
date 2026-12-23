<script setup lang="ts">
import { ref } from 'vue'
import { KeyRound, ShieldCheck, Monitor, Check } from '@lucide/vue'
import { api, useAction, type S } from '../../shared/http'
import { copies, session } from '../../shared/session'
import Modal from '../../shared/Modal.vue'
const user = session(),
  author = user.me!,
  { run, busy, error } = useAction()
const names = { initial: '首字', forest: '松林', harbor: '港湾', sunset: '落日' }
type Avatar = keyof typeof names
const previous = String(author.preferences.avatar || 'initial')
const avatar = ref<Avatar>(Object.hasOwn(names, previous) ? (previous as Avatar) : 'initial')
const display = ref(author.display_name),
  notice = ref(''),
  dialog = ref(''),
  current = ref(''),
  password = ref(''),
  again = ref(''),
  code = ref('')
function save() {
  run(async () => {
    notice.value = ''
    const row = await api<S['AuthorProfile']>('/me', 'PATCH', {
      display_name: display.value,
      avatar: avatar.value,
      lock_version: user.me!.lock_version,
    })
    if (user.me?.id === row.id) {
      user.me = row
      notice.value = '账号资料已保存'
    }
  })
}
function open(name = '') {
  if (busy.value) return
  error.value = notice.value = code.value = current.value = password.value = again.value = ''
  dialog.value = name
}
function verify() {
  run(async () => {
    if (dialog.value === '换发恢复码') {
      const result = await api<S['RecoveryCode']>('/me/recovery-code/rotate', 'POST', {
        password: current.value,
      })
      current.value = ''
      code.value = result.code
      return
    }
    if (password.value !== again.value) throw Error('两次输入的新密码不一致。')
    if (!user.shared && (await copies.where('owner').equals(author.id).count()))
      throw Error('请先到设备与离线核对本机未同步稿件。')
    await api('/me/password', 'POST', { current_password: current.value, password: password.value })
    user.endSession(author.id)
  })
}
</script>
<template>
  <div class="grid">
    <form class="card stack" @submit.prevent="save" @input="notice = ''">
      <h2>个人信息</h2>
      <fieldset>
        <legend>头像</legend>
        <div class="row wrap">
          <label class="option" v-for="(label, k) in names" :key="k"
            ><input type="radio" v-model="avatar" :value="k" :aria-label="label" /><span
              :class="['avatar', k]"
              >{{ k === 'initial' ? Array.from(display)[0] : '' }}</span
            ><small>{{ label }}</small></label
          >
        </div>
      </fieldset>
      <label>显示名称<input v-model.trim="display" required maxlength="80" /></label>
      <label>登录用户名<input :value="author.username" readonly /></label
      ><label>邮箱<input readonly :value="author.email || '未绑定邮箱'" /></label>
      <small v-if="author.email">{{ author.email_verified_at ? '已验证' : '未验证' }}</small>
      <p role="status" v-if="notice">{{ notice }}</p>
      <p class="error" role="alert" v-if="error && !dialog">{{ error }}</p>
      <button class="primary right" :disabled="busy || !display"><Check />保存修改</button>
    </form>
    <aside class="stack card">
      <h2>登录与安全</h2>
      <div class="row rule wrap">
        <KeyRound />一次性恢复码<button class="right" @click="open('换发恢复码')" :disabled="busy">
          重新生成
        </button>
      </div>
      <button class="item rule" @click="open('修改密码')" :disabled="busy"><ShieldCheck />修改密码</button>
      <RouterLink class="item rule" to="/devices"><Monitor />设备与离线</RouterLink>
      <p class="panel">使用共享设备时，请先同步稿件，再从账号菜单退出登录。</p>
    </aside>
  </div>
  <Modal v-if="dialog" :title="dialog" @close="open()">
    <div class="stack" v-if="code">
      <p>旧恢复码已失效。请单独保存下方的新恢复码，关闭后无法再次查看。</p>
      <code>{{ code }}</code
      ><button class="primary" @click="open()">我已保存恢复码</button>
    </div>
    <form v-else class="stack" @submit.prevent="verify">
      <label
        >当前密码<input
          type="password"
          v-model="current"
          required
          autocomplete="current-password"
          maxlength="200"
      /></label>
      <template v-if="dialog === '修改密码'"
        ><label
          >新密码<input
            v-model="password"
            type="password"
            minlength="8"
            maxlength="200"
            required
            autocomplete="new-password" /></label
        ><label
          >确认新密码<input type="password" v-model="again" required autocomplete="new-password"
        /></label>
        <p>
          修改后所有设备会退出登录，旧恢复码失效。请先同步各设备上的稿件，重新登录后可生成新恢复码。
        </p></template
      >
      <p v-else>确认后原恢复码会立即失效。</p>
      <p class="error" role="alert" v-if="error">{{ error }}</p>
      <button class="primary right" :disabled="busy">
        {{ dialog === '修改密码' ? '确认修改并退出' : '确认换发' }}
      </button>
    </form>
  </Modal>
</template>
<style scoped>
fieldset {
  padding: 0;
  border: 0;
  margin: 0;
  min-width: 0;
}
legend {
  padding: 0 0 14px;
}
.option {
  position: relative;
  cursor: pointer;
  align-items: center;
}
.option input {
  position: absolute;
  opacity: 0;
  inset: 0;
  width: 100%;
  height: 100%;
  cursor: pointer;
}
.option input:checked + span {
  outline: 3px solid var(--primary);
}
.option input:focus-visible + span {
  outline-offset: 4px;
}
.option .avatar {
  width: 48px;
  height: 48px;
}
code {
  overflow-wrap: anywhere;
  font-size: 16px;
  padding: 12px;
  background: var(--soft);
}
</style>
