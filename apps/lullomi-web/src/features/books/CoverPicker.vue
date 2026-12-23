<script setup lang="ts">
import { ref } from 'vue'
import { ImagePlus, RotateCcw } from '@lucide/vue'
import Cover from '../../shared/Cover.vue'
defineProps<{ title: string; coverId?: string | null; disabled: boolean }>()
const emit = defineEmits<{ reading: [boolean] }>()
const image = defineModel<string | null>()
const picker = ref<HTMLInputElement>(),
  error = ref('')
function choose() {
  picker.value?.click()
}
function remove() {
  image.value = null
  error.value = ''
}
async function changed() {
  const input = picker.value!,
    file = input.files?.[0]
  if (!file) return
  input.value = ''
  error.value = ''
  if (
    !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) ||
    file.size > 5 * 1024 * 1024
  ) {
    error.value = '请选择不超过 5 MB 的 JPG、PNG 或 WebP 图片。'
    return
  }
  emit('reading', true)
  try {
    const src = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = reject
      reader.readAsDataURL(file)
    })
    const preview = new Image()
    preview.src = src
    await preview.decode()
    if (preview.naturalWidth * preview.naturalHeight > 12000000) {
      error.value = '图片超过 1200 万像素，请缩小后再试。'
      return
    }
    image.value = src
  } catch {
    error.value = '无法读取图片，请选择有效的静态封面。'
  } finally {
    emit('reading', false)
  }
}
</script>
<template>
  <div class="stack picker">
    <div class="row">
      <Cover :title="title" :cover-id="coverId" :preview="image" style="width: 104px" />
      <div class="stack">
        <input
          type="file"
          aria-label="上传封面"
          hidden
          ref="picker"
          accept="image/png,image/jpeg,image/webp"
          :disabled="disabled"
          @change="changed"
        />
        <button type="button" class="outline tiny" :disabled="disabled" @click="choose">
          <ImagePlus />{{ image || (image !== null && coverId) ? '更换封面' : '上传图片' }}
        </button>
        <button
          type="button"
          class="tiny"
          v-if="image || (image !== null && coverId)"
          :disabled="disabled"
          @click="remove"
        >
          <RotateCcw />使用默认封面
        </button>
        <small>静态 JPG、PNG 或 WebP<br />最多 5 MB，建议竖版 2∶3</small>
      </div>
    </div>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
  </div>
</template>
<style scoped>
.picker .stack {
  align-items: flex-start;
  gap: 10px;
}
.picker .row {
  gap: 20px;
  flex-wrap: wrap;
}
.picker input {
  display: none;
}
.picker .tiny {
  white-space: nowrap;
}
</style>
