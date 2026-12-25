<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import LayoutChoice from '../../app/LayoutChoice.vue'
import { Check } from '@lucide/vue'
import { api, useAction, type S } from '../../shared/http'
import { session } from '../../shared/session'
import { personalLayout } from '../writing/layout'
const user = session(),
  { busy, error, run } = useAction(),
  notice = ref('')
const timezone = ref(String(user.me!.preferences.timezone || 'UTC'))
let edited=false
const zones = [
  ...new Set([
    'UTC',
    timezone.value,
    Intl.DateTimeFormat().resolvedOptions().timeZone,
    ...(Intl.supportedValuesOf?.('timeZone') || []),
  ]),
]
const { paper, remember } = personalLayout(user.me!.preferences)
const form = reactive(paper),
  restore = ref(remember)
watch([timezone,form,restore],()=>{edited=true},{deep:true})
onMounted(() => {
  void run(async () => {
    const profile = await api<S['AuthorProfile']>('/me')
    if (user.me?.id === profile.id) user.me = profile
  })
})
watch(() => user.me?.preferences, (preferences) => {
  if (!preferences || edited) return
  timezone.value = String(preferences.timezone || 'UTC')
  const next = personalLayout(preferences)
  Object.assign(form, next.paper)
  restore.value = next.remember
}, { deep: true })
const themes = { light: '浅色', warm: '暖纸', night: '深色' }
function save() {
  run(async () => {
    const { theme, font, size, height, spacing, indent, typewriter } = form
    const row = await api<S['AuthorProfile']>('/me/preferences', 'PATCH', {
      theme,
      timezone: timezone.value,
      layout: { font, size, height, spacing, indent, typewriter, remember: restore.value },
    })
    if (user.me?.id === row.id) {
      edited=false
      edited=false
      user.me = row
      notice.value = '写作偏好已保存'
    }
  })
}
</script>
<template>
  <section class="card stack">
    <LayoutChoice />
    <small>切换后立即生效。{{ user.shared ? '共享设备仅在当前标签页会话内记住选择。' : '当前浏览器按账号记住选择。' }}</small>
  </section>
  <form class="grid" @submit.prevent="save" @input="notice = ''">
    <section class="card stack">
      <header class="row between">
        <h2>编辑器外观</h2>
        <button class="primary" :disabled="busy"><Check />保存修改</button>
      </header>
      <label
        >默认主题<select v-model="form.theme">
          <option v-for="(label, key) in themes" :key="key" :value="key">{{ label }}</option>
        </select></label
      >
      <div class="grid">
        <label
          >正文样式<select v-model="form.font">
            <option value="var(--serif)">宋体</option>
            <option value="sans-serif">黑体</option>
          </select></label
        >
        <label
          >正文字号<select v-model.number="form.size">
            <option v-for="n in 19" :key="n" :value="n + 13">{{ n + 13 }} px</option>
          </select></label
        >
      </div>
      <div class="grid">
        <label
          >行高 {{ form.height }} 倍<input
            type="range"
            v-model.number="form.height"
            min="1.4"
            max="2.8"
            step="0.02"
        /></label>
        <label
          >段间距 {{ form.spacing }} px<input type="range" v-model.number="form.spacing" min="0" max="32"
        /></label>
      </div>
      <label class="row between rule">首行缩进<input type="checkbox" v-model="form.indent" /></label>
      <label class="row between rule">打字机模式<input type="checkbox" v-model="form.typewriter" /></label>
      <label class="row between rule">记住作品布局<input type="checkbox" v-model="restore" /></label>
      <small>个人设备优先使用作品中手动保存的布局。关闭后，下次打开时使用个人写作偏好。</small>
      <label
        >统计时区<input
          v-model.trim="timezone"
          list="writing-zones"
          required
          maxlength="96"
          placeholder="例如 Asia/Shanghai"
      /></label>
      <datalist id="writing-zones"><option v-for="z in zones" :key="z" :value="z" /></datalist>
      <small>创作数据和用量按这里的当地日期汇总。默认使用 UTC。</small>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
    </section>
    <article class="card stack" :class="form.theme">
      <header class="row between">
        <h2>正文预览</h2>
        <small class="badge">示例段落</small>
      </header>
      <div
        :style="{
          fontSize: form.size + 'px',
          fontFamily: form.font,
          lineHeight: form.height,
          textIndent: form.indent ? '2em' : '0',
        }"
      >
        <p :style="{ marginBottom: form.spacing + 'px' }">雨停以后，港口只剩一盏灯。</p>
        <p>林渊摸出信封里的旧船票。背面的字已经洇开了，只剩一个日期，和父亲离家的那天正好相隔十年。</p>
      </div>
      <small v-if="form.typewriter">输入时，当前行会尽量保持在稿纸中央。</small>
    </article>
  </form>
</template>
<style scoped>
article {
  min-height: 360px;
  gap: 38px;
}
article p {
  color: inherit;
}
article h2,
article small {
  color: inherit;
}
.night {
  background: #1d2329;
  color: #ebeff1;
}
.night .badge {
  background: #29433c;
}
.warm {
  background: #fbf5e8;
  color: #362e26;
}
input[type='range'] {
  padding: 0;
  min-height: 24px;
  accent-color: var(--primary);
}
@media (max-width: 820px) {
  .card .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
