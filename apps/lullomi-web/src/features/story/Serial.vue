<script setup lang="ts">
import {computed,onMounted,ref,watch} from 'vue'
import {useRoute} from 'vue-router'
import {ArrowLeft} from '@lucide/vue'
import {api,branch,list,useAction,type Book,type Chapter} from '../../shared/http'
import Handoff from './Handoff.vue'
import Releases from './Releases.vue'
const route=useRoute(), base='/book/'+route.params.id
const {busy,error,run}=useAction(),book=ref<Book>(),chapters=ref<Chapter[]>([])
const current=computed(()=>chapters.value.find(row=>row.id===route.params.chapter)||(!route.params.chapter?chapters.value.at(-1):undefined))
async function load(){const project=await api<Book>('/projects/'+route.params.id);chapters.value=await list(branch(project)+'/chapters');book.value=project}
onMounted(()=>run(load))
watch(()=>route.params.id,()=>run(load))
watch(()=>route.params.chapter,()=>run(load))
</script>
<template><main class="page stack">
<div class="row between wrap"><RouterLink :to="base"><ArrowLeft/>{{book?.title||'作品概览'}}</RouterLink><RouterLink :to="base+'/write/'+(route.query.from||route.params.chapter||current?.id||'')">返回写作台</RouterLink></div>
<p v-if="error" class="error">{{error}}</p><p v-else-if="busy">正在读取目录…</p>
<template v-else-if="book">
<Releases v-if="route.name==='releases'" :book="book" :chapters="chapters" @refresh="run(load)"/>
<Handoff v-else-if="current" :book="book" :chapters="chapters" :current="current"/>
<p v-else class="empty">{{chapters.length?'这章已不在目录中，请重新选择。':'先写下第一章，定稿后就能整理交接。'}}</p>
</template></main></template>
