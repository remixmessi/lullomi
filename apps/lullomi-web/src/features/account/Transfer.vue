<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Check, Download, ShieldCheck, Upload } from '@lucide/vue'
import BookRestore from './BookRestore.vue'
import {
  Problem,
  api,
  download,
  list,
  project,
  upload,
  useAction,
  type Book,
  type S,
} from '../../shared/http'
import Cover from '../../shared/Cover.vue'
import { session } from '../../shared/session'
const props = defineProps<{ exporting: boolean }>()
const { busy, error, run } = useAction(),
  books = ref<Book[]>([]),
  selected = ref<string[]>([]),
  library = ref(true),
  include = ref(false)
const files = ref<{ id: string; label: string }[]>([]),
  plan = ref<{ label: string; url: string; body: object; key: string }[]>([])
const route = useRoute()
const router = useRouter()
const restoreStateKey = 'lullomi.restore.' + (session().me?.id || 'current')
const mode = ref(route.query.type === 'personal' ? '/me/restores' : '/project-restores'),
  preview = ref<S['RestorePreview']>(),
  file = ref<HTMLInputElement>(),
  done = ref(false)
const copyTitle = ref(''),
  restored = ref(''),
  uncertain = ref(false),
  failure = ref(''),
  requestKey = ref('')
const personal = computed(() => mode.value === '/me/restores')
watch(()=>route.query.type,value=>{const next=value==='personal'?'/me/restores':'/project-restores';if(uncertain.value&&next!==mode.value){void router.replace({query:{...route.query,type:personal.value?'personal':undefined}});return}if(next!==mode.value){mode.value=next;resetPreview()}})
const count = computed(() => selected.value.length + Number(library.value))
const labels: Record<string, string> = {
  skill_version: '技能版本',
  agent_version: '智能体版本',
  flow_version: '工作流版本',
  study_dimension: '分析维度',
  study_template: '拆书模板',
  study_template_item: '模板项目',
  style_profile: '文风',
  writing_goal: '写作目标',
  author_preference: '个人偏好',
}
const contents = computed(() =>
  Object.entries(preview.value?.library_counts || {}).filter(([, n]) => n > 0),
)
onMounted(() => {
  if (props.exporting)
    run(async () => {
      books.value = await list('/projects')
    })
})
function generate() {
  run(async () => {
    if (!plan.value.length) {
      files.value = []
      plan.value = books.value
        .filter((b) => selected.value.includes(b.id))
        .map((b) => ({
          label: b.title + ' · 作品包',
          url: project(b) + '/exports',
          body: { format: 'backup' },
          key: crypto.randomUUID(),
        }))
      if (library.value)
        plan.value.push({
          label: '个人资料包',
          url: '/me/exports',
          body: {
            include_books: false,
            include_library: true,
            include_study_source: include.value,
          },
          key: crypto.randomUUID(),
        })
    }
    while (plan.value.length) {
      const task = plan.value[0]
      const result = await api<S['FileResult']>(task.url, 'POST', task.body, undefined, task.key)
      files.value.push({ id: result.file_id, label: task.label })
      plan.value.shift()
    }
  })
}
function reset() {
  plan.value = []
  files.value = []
  error.value = ''
}
const currentStep = computed(() => (done.value ? 2 : preview.value || failure.value ? 1 : 0))
function resetPreview() {
  preview.value = undefined
  error.value = failure.value = restored.value = copyTitle.value = requestKey.value = ''
  done.value = uncertain.value = false
  sessionStorage.removeItem(restoreStateKey)
}
function savePendingRestore() {
  if (!uncertain.value || !preview.value) return
  sessionStorage.setItem(restoreStateKey, JSON.stringify({
    mode: mode.value,
    preview: preview.value,
    copyTitle: copyTitle.value,
    requestKey: requestKey.value,
    uncertain: uncertain.value,
  }))
}
function restorePendingRestore() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(restoreStateKey) || 'null')
    if (!saved?.uncertain || !saved.preview) return
    mode.value = saved.mode === '/me/restores' ? '/me/restores' : '/project-restores'
    preview.value = saved.preview
    copyTitle.value = String(saved.copyTitle || '')
    requestKey.value = String(saved.requestKey || '')
    uncertain.value = true
  } catch {
    sessionStorage.removeItem(restoreStateKey)
  }
}
function clear() {
  resetPreview()
  if (file.value) file.value.value = ''
}
function chooseAgain() {
  if (!file.value) return
  file.value.value = ''
  file.value.click()
}
function fileSelected() {
  const f = file.value?.files?.[0]
  resetPreview()
  if (!f) return
  run(async () => {
    try {
      const result = await upload<S['RestorePreview']>(mode.value + '/preview', f)
      if (!personal.value && !result.book_counts) throw Error('缺少作品摘要，请检查服务版本。')
      preview.value = result
      copyTitle.value = result.titles[0] || ''
      requestKey.value = crypto.randomUUID()
    } catch (e) {
      if (!(e instanceof Problem)) throw e
      const messages: Record<string, string> = {
        invalid_package: '文件格式不完整或无法识别。请选择从 Lullomi 导出的完整 JSON 文件。',
        invalid_checksum: '文件版本不支持，或内容与校验值不符。请从原设备重新导出。',
        not_project_package: '请选择单本作品包。个人资料包请切换备份类型后再试。',
        invalid_input: '未通过内容检查，请核对正文版本、附件和引用是否完整。',
        package_too_large: '文件超过站点上传上限，请联系部署者。',
        storage_full: '当前账号的文件空间不足，请先检查个人空间。',
      }
      if (!messages[e.code]) throw e
      failure.value = messages[e.code]
    }
  })
}
function restore() {
  run(async () => {
    if (!preview.value || done.value || (!personal.value && !copyTitle.value.trim())) return
    const body = personal.value
      ? undefined
      : ({ title: copyTitle.value.trim() } satisfies S['RestoreTitle'])
    let result: S['RestoredLibrary']
    try {
      result = await api<S['RestoredLibrary']>(
        mode.value + '/' + preview.value.restore_id + '/commit',
        'POST',
        body,
        undefined,
        requestKey.value,
      )
    } catch (e) {
      if (e instanceof Problem && e.status < 500) {
        if (e.status === 404) {
          uncertain.value = false
          resetPreview()
          if (file.value) file.value.value = ''
          throw Error('预览已过期或文件不可用，请重新选择备份。')
        }
        if (e.code === 'storage_full') throw Error('文件空间不足，请检查个人空间后重试。')
        if (!uncertain.value) requestKey.value = crypto.randomUUID()
        throw e
      }
      uncertain.value = true
      savePendingRestore()
      throw Error('未收到恢复回执。请核对书架或使用原请求重新确认恢复结果，避免重复导入。')
    }
    restored.value = personal.value ? '' : result.projects[0]
    done.value = true
    uncertain.value = false
    sessionStorage.removeItem(restoreStateKey)
    if (personal.value) {
      try {
        const profile = await api<S['AuthorProfile']>('/me')
        if (session().me?.id === profile.id) session().me = profile
      } catch {
        failure.value = '个人资料已恢复，但偏好刷新失败。重新打开偏好设置时会再次读取。'
      }
    }
})
}
onMounted(() => { if (!props.exporting) restorePendingRestore() })
</script>
<template>
  <template v-if="exporting">
    <div class="grid">
      <section class="card stack">
        <div class="row between">
          <h2>作品包</h2>
          <span class="badge">已选 {{ selected.length }} 本</span>
        </div>
        <p v-if="!books.length && !busy">还没有可导出的作品。</p>
        <label class="row rule" v-for="book in books" :key="book.id"
          ><input
            type="checkbox"
            :aria-label="'导出作品 ' + book.title"
            v-model="selected"
            :value="book.id"
            :disabled="busy || !!plan.length"
            @change="reset"
          /><Cover :title="book.title" :cover-id="book.cover_id" class="cover" /><span
            ><strong>{{ book.title }}</strong
            ><br /><small>正文、修订、设定及引用</small></span
          ></label
        >
        <p>每本作品单独打包，保留版本关系。作品包中不含拆书库。</p>
      </section>
      <section class="card stack tint">
        <label class="row between"
          ><h2>个人资料包</h2>
          <input
            type="checkbox"
            aria-label="个人资料包"
            v-model="library"
            :disabled="busy || !!plan.length"
            @change="reset"
        /></label>
        <p
          class="row"
          v-for="line in [
            '个人素材与手记',
            '拆书报告与分析模板',
            '文风与写作偏好',
            '个人智能体、技能与工作流',
            '私人审核记录',
          ]"
          :key="line"
        >
          <Check v-if="library" />{{ line }}
        </p>
        <label class="row rule"
          ><input
            type="checkbox"
            v-model="include"
            :disabled="busy || !library || !!plan.length"
            @change="reset"
          />另含拆书原件</label
        ><small>默认不附原件和完整分章。缺少原件时仍能阅读报告，无法进行原文对读。</small>
        <div class="row wrap between">
          <RouterLink to="/restore?type=personal">恢复资料</RouterLink
          ><button class="primary" :disabled="busy || !count" @click="generate">
            <Download />{{
              busy ? '正在生成…' : plan.length ? '继续生成' : '生成 ' + count + ' 个文件'
            }}
          </button>
        </div>
      </section>
    </div>
    <p class="panel row"><ShieldCheck />导出文件不含模型密钥、会话或恢复码。请妥善保管下载文件。</p>
    <section v-if="files.length" class="card stack">
      <h2>下载文件</h2>
      <small>请在 24 小时内下载，离开页面前请保存全部所需文件。</small>
      <div class="row between wrap rule" v-for="entry in files" :key="entry.id">
        <strong>{{ entry.label }}</strong><button
          class="outline"
          @click="download(entry.id, entry.label + '.json')"
        >
          下载{{ entry.label }}
        </button>
      </div>
    </section>
    <button v-if="plan.length && !busy" @click="reset">重新选择范围</button>
  </template>
  <template v-else>
    <div class="row wrap steps">
      <span
        v-for="(step, i) in ['选择文件', '检查依赖', '恢复副本']"
        :key="i"
        :class="{ active: i === currentStep }"
        :aria-current="i === currentStep ? 'step' : undefined"
        >{{ i + 1 }}　{{ step }}</span
      >
    </div>
    <template v-if="!done"
      ><h2>{{ personal ? '恢复个人资料' : failure ? '作品包校验失败' : '从作品包恢复为新书' }}</h2>
      <div class="grid">
        <label
          >备份类型<select v-model="mode" :disabled="busy || uncertain" @change="clear">
            <option value="/project-restores">单本作品包</option>
            <option value="/me/restores">个人数据包</option>
          </select></label
        ><label
          >选择文件<input
            type="file"
            accept=".json,application/json"
            ref="file"
            :disabled="busy || uncertain"
            @change="fileSelected"
        /></label>
      </div>
      <p v-if="busy" role="status">正在处理文件，请稍候…</p>
      <div v-else-if="failure" class="grid failure">
        <section class="card stack">
          <h3>文件未通过检查</h3>
          <p role="alert" class="error">{{ failure }}</p>
          <p class="panel">本次校验未创建任何副本，原有作品与资料保持不变。</p>
        </section>
        <section class="card stack tint">
          <h3>重新选择备份</h3>
          <p>
            可以重新导出一份完整备份，或使用较早的副本。如果只有 TXT 或 Markdown
            文件，请从旧稿导入。
          </p>
          <div class="row wrap between">
            <RouterLink to="/import">导入旧稿</RouterLink
            ><button class="primary" @click="chooseAgain">
              <Upload />{{ personal ? '另选资料包' : '另选作品包' }}
            </button>
          </div>
        </section>
      </div>
      <p v-else-if="!preview && !error">上传后先校验文件，确认前不写入作品或资料。</p>
      <BookRestore
        v-if="preview && !personal"
        :preview="preview"
        v-model="copyTitle"
        :busy="busy"
        :uncertain="uncertain"
        @cancel="clear"
        @restore="restore"
      />
      <section v-else-if="preview" class="card stack">
        <div class="row wrap rule">
          <h3>本次恢复 {{ preview.titles.length }} 本</h3>
          <span>{{ preview.titles.join('、') }}</span><small>附件 {{ preview.files }} 份</small>
        </div>
        <p v-if="preview.duplicates.length">
          重名作品　{{ preview.duplicates.join('、') }} · 将另存副本
        </p>
        <template v-if="personal"
          ><div class="rule">
            <h3>手记 {{ preview.notes }} 则 · 拆书 {{ preview.studies }} 本</h3>
            <p v-if="preview.duplicate_notes.length">
              同名手记　{{ preview.duplicate_notes.join('、') }} · 保留两份
            </p>
            <p v-if="preview.duplicate_studies.length">
              同名拆书　{{ preview.duplicate_studies.join('、') }} · 保留两份
            </p>
            <p v-if="preview.missing_study_sources" class="danger">
              缺少原件 {{ preview.missing_study_sources }} 份，可阅读报告，无法对读原文。
            </p>
          </div>
          <div v-if="contents.length" class="row wrap">
            <span class="badge" v-for="[k, n] in contents" :key="k"
              >{{ labels[k] || k }} {{ n }}</span
            >
          </div>
          <p v-if="preview.pending_styles">
            待审核文风 {{ preview.pending_styles }} 条，需要重新授权。
          </p>
          <p v-if="preview.requires_binding.length">
            以下工作流需重新绑定模型　{{ preview.requires_binding.join('、') }}
          </p></template
        >
        <p class="panel row">
          <ShieldCheck />保留原有资料。恢复后不自动运行模型任务，也不恢复外发授权。
        </p>
        <div class="row wrap right">
          <button class="outline" :disabled="busy" @click="clear">取消</button
          ><button class="primary" :disabled="busy" @click="restore">
            <Upload />{{ uncertain ? '重新确认恢复结果' : '确认恢复' }}
          </button>
        </div>
      </section></template
    >
    <section v-else class="card stack">
      <h2>已恢复副本</h2>
      <div class="row wrap">
        <RouterLink v-if="restored" class="primary" :to="'/book/' + restored"
          >打开恢复的作品</RouterLink
        ><RouterLink to="/">查看书架</RouterLink><RouterLink to="/library">查看手记</RouterLink
        ><RouterLink to="/study">查看拆书</RouterLink
        ><button class="outline right" @click="clear">继续恢复</button>
      </div>
    </section>
  </template>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
</template>
<style scoped>
.failure {
  align-items: stretch;
}
.tint {
  background: linear-gradient(135deg, #dfe6d7, #ebeee1);
}
.cover {
  width: 62px;
  flex: none;
}
.rule span {
  overflow-wrap: anywhere;
}
.steps {
  gap: 16px;
  color: var(--muted);
}
.steps span {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 12px;
}
.steps span:not(:last-child)::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--line);
}
.steps .active {
  color: var(--ink);
  font-weight: 600;
}
.row input[type='checkbox'] {
  flex: none;
}
.tint h2 {
  margin: 0;
}
@media (max-width: 600px) {
  .steps {
    gap: 4px;
    font-size: 12px;
  }
  .steps span {
    gap: 0;
  }
}
</style>
