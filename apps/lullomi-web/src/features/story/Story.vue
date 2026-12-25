<script setup lang="ts">
import {ref,computed,onMounted,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {LayoutDashboard,PenLine,ListTree,Users,Globe,Flag,History,LibraryBig,MessageCircleQuestion,ListChecks,ScanText,Download,Settings,ArrowLeft,BookMarked,NotebookPen} from '@lucide/vue'
import Records from './Records.vue'
import Cover from '../../shared/Cover.vue'
import Snapshots from './Snapshots.vue'
import Directory from './Directory.vue'
import Questions from './Questions.vue'
import Batch from './Batch.vue'
import BookSettings from './BookSettings.vue'
import {api,branch,list,download,useAction,type Chapter,type S} from '../../shared/http'
import {reading} from '../../shared/session'
const tabs=[['home','作品概览',LayoutDashboard],['directory','卷章管理',LibraryBig],['outlines','故事大纲',ListTree],['entities','人物档案',Users],['worlds','世界观',Globe],['foreshadows','伏笔管理',Flag],['facts','记忆与来源',History],['questions','问这本书',MessageCircleQuestion],['reviews','审稿中心',ListChecks],['analysis','旧稿分析',ScanText],['exports','导出与备份',Download],['settings','作品设置',Settings]] as const
const route=useRoute(),router=useRouter(),id=String(route.params.id),p='/projects/'+id,base='/book/'+id,tab=ref(String(route.query.tab||'home')),book=ref<S['BookSettings']>(),b=computed(()=>branch(book.value!)),chapters=ref<Chapter[]>([]),stats=ref<S['WritingStatistics']>(),{error,busy,run}=useAction()
const heading=computed(()=>tabs.find(item=>item[0]===tab.value)?.[1])
const chapterContext=computed(()=>reading()[id]||chapters.value[0]?.id||'')
const records=computed(()=>['outlines','entities','worlds','facts','foreshadows'].includes(tab.value))
onMounted(()=>run(async()=>{book.value=await api(p);chapters.value=await list(b.value+'/chapters');stats.value=await api(p+'/statistics')}))
watch(()=>route.query.tab,value=>{tab.value=String(value||'home');error.value=''})
function select(k:string){router.push({query:{tab:k}})}
function refreshed(){run(async()=>{chapters.value=await list(b.value+'/chapters');stats.value=await api(p+'/statistics')})}
function exportBook(format:string){run(async()=>{const file=await api<S['FileResult']>(p+'/exports','POST',{format});download(file.file_id,book.value!.title+({backup:'.json',markdown:'.md',txt:'.txt'}[format]))})}
</script>
<template><main class="workspace"><Teleport defer to="#section-nav"><nav aria-label="作品栏目"><div v-if="book" class="row"><Cover :title="book.title" :cover-id="book.cover_id" style="width:40px"/><h3 class="cut">{{book.title}}</h3></div><div><template v-for="[key,name,icon] in tabs" :key="key"><button class="item" :class="{chosen:tab===key}" @click="select(key)"><component :is="icon"/>{{name}}</button><RouterLink v-if="key==='home'" class="item" :to="base+'/write/'+chapterContext"><PenLine/>写作台</RouterLink><RouterLink v-if="key==='facts'" class="item" :to="base+'/handoff'"><NotebookPen/>章节交接</RouterLink><RouterLink v-if="key==='analysis'" class="item" :to="{path:base+'/releases',query:{from:chapterContext||undefined}}"><BookMarked/>发布队列</RouterLink></template></div><RouterLink to="/" class="item"><ArrowLeft/>返回书架</RouterLink></nav></Teleport>
<section class="stack"><p class="error" v-if="error">{{error}}</p><template v-if="book&&stats"><Records v-if="records" :key="tab" :book="book" :chapters="chapters" :tab="tab" :heading="heading||''"/><header class="row between" v-else-if="tab!=='home'"><h1>{{heading}}</h1></header>
<template v-if="tab==='home'"><section class="landscape stack"><h1>{{book.title}}</h1><p>{{book.synopsis||book.genre}}</p><div class="row wrap"><RouterLink class="primary" :to="base+'/write/'+chapterContext"><PenLine/>{{chapters.length?'继续写作':'写第一章'}}</RouterLink><RouterLink :to="{path:'/new',query:{book:id,chapter:chapterContext||undefined}}">继续策划</RouterLink><RouterLink :to="'/import?book='+id">追加旧稿</RouterLink></div></section><div class="grid two"><section><h2>章节手稿</h2><RouterLink v-for="(ch,i) in chapters" :key="ch.id" :to="base+'/write/'+ch.id" class="rule item"><i>{{i+1}}</i>{{ch.title}}</RouterLink></section><div v-if="stats" class="card stack"><h3>写作进度</h3><h2>{{stats.draft_words.toLocaleString()}} 字</h2><p>已定稿 {{stats.finalized_chapters}} / {{stats.chapters}} 章</p><progress style="width:100%;accent-color:var(--primary)" :value="stats.finalized_chapters" :max="stats.chapters||1"/><button @click="select('analysis')">旧稿分析</button><button @click="select('exports')">导出与备份</button></div></div></template>
<Directory v-if="tab==='directory'" :book="book" @updated="rows=>{chapters=rows;run(async()=>{stats=await api(p+'/statistics')})}"/>
<Questions v-if="tab==='questions'" :book="book" :chapters="chapters"/>
<Batch v-if="tab==='analysis'||tab==='reviews'" :key="tab" :book="book" :chapters="chapters" :review="tab==='reviews'" @select="select"/>
<Snapshots v-if="tab==='exports'" :book="book" @restored="refreshed"><div class="card stack"><p>阅读稿包含当前章节正文。作品包用于在空书架恢复整本书。</p><div class="row wrap"><button class="outline" v-for="(v,k) in {txt:'TXT 阅读稿',markdown:'Markdown 阅读稿',backup:'作品包'}" :key="k" @click="exportBook(k)" :disabled="busy"><Download/>{{v}}</button></div></div></Snapshots>
<BookSettings v-if="tab==='settings'" :book="book" @saved="book=$event"/></template>
</section></main></template>
<style scoped>.landscape p{max-width:58%;color:#343d33;max-height:150px;overflow:auto}.landscape h1{max-width:70%;font-size:36px}i{font:italic 25px var(--serif);color:var(--primary)}</style>
