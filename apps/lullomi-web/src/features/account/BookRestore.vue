<script setup lang="ts">
import { BookOpen, Check, Copy, NotebookPen, Users, Upload } from '@lucide/vue'
import type { S } from '../../shared/http'
import Cover from '../../shared/Cover.vue'
const props = defineProps<{ preview: S['RestorePreview']; busy: boolean; uncertain: boolean }>()
const counts = props.preview.book_counts!
const title = defineModel<string>({ required: true })
defineEmits<{ cancel: []; restore: [] }>()
</script>
<template>
  <div class="grid review">
    <section class="stack card">
      <div class="row">
        <Cover :title="preview.titles[0]" />
        <div class="stack summary">
          <h2>{{ preview.titles[0] }}</h2>
          <p>{{ counts.chapters }} 章 · {{ counts.words.toLocaleString() }} 字</p>
          <span class="badge row"><Check />文件校验通过</span>
        </div>
      </div>
      <div class="row between rule">
        <h3>包内内容</h3>
        <small>本次恢复 1 本</small>
      </div>
      <div class="row rule">
        <BookOpen />
        <div>
          <strong>正文及版本</strong>
          <p>已定稿 {{ counts.finals }} 章 · 共 {{ counts.revisions }} 个正文版本</p>
        </div>
      </div>
      <div class="row rule">
        <Users />
        <div>
          <strong>人物、设定与大纲</strong>
          <p>
            实体 {{ counts.entities }} 个 · 世界 {{ counts.worlds }} 个 · 大纲
            {{ counts.outlines }} 项
          </p>
        </div>
      </div>
      <div class="row">
        <NotebookPen />
        <div>
          <strong>批注与记忆</strong>
          <p>
            批注和书签 {{ counts.annotations }} 条 · 记忆 {{ counts.facts }} 条 · 附件
            {{ preview.files }} 份
          </p>
        </div>
      </div>
    </section>
    <form class="stack card" @submit.prevent="$emit('restore')">
      <h2>创建独立副本</h2>
      <label
        >恢复后的书名<input v-model="title" required maxlength="200" :disabled="busy || uncertain"
      /></label>
      <p class="panel row" v-if="preview.duplicates.includes(title.trim())">
        <Copy />已有同名书，将保留原书并另建副本。你也可以改名。
      </p>
      <h3>恢复后需重新确认</h3>
      <p>模型连接与外发权限<br />个人素材的引用授权</p>
      <small>恢复只写入当前账号，不自动启动任务。</small>
      <div class="row wrap between actions">
        <button type="button" v-if="!uncertain" :disabled="busy" @click="$emit('cancel')">
          取消
        </button>
        <RouterLink v-else to="/">核对书架</RouterLink>
        <button class="primary" :disabled="busy || !title.trim() || title.length > 200">
          <Upload />{{ uncertain ? '重新确认恢复结果' : '恢复为新书' }}
        </button>
      </div>
    </form>
  </div>
</template>
<style scoped>
.review {
  align-items: stretch;
}
.cover {
  width: 90px;
}
.summary {
  align-items: flex-start;
  gap: 7px;
  min-width: 0;
}
.rule {
  padding-top: 0;
  padding-bottom: 16px;
}
.rule svg,
.row > svg {
  color: var(--primary);
  width: 21px;
  height: 21px;
}
form {
  background: linear-gradient(145deg, #dee6d6, #ebeee2);
}
.actions {
  margin-top: auto;
  padding-top: 24px;
  border-top: 1px solid var(--line);
}
.actions button {
  color: var(--primary);
}
.actions .primary {
  color: var(--paper);
}
@media (max-width: 1000px) {
  .review {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 500px) {
  .card {
    padding: 18px;
  }
  .cover {
    width: 68px;
  }
  .actions {
    gap: 8px;
  }
}
</style>
