<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {onBeforeRouteLeave,onBeforeRouteUpdate,useRoute,useRouter} from 'vue-router'
import {BookOpen,BookmarkCheck,NotebookPen} from '@lucide/vue'
import {api,branch,chapter,list,useAction,type Book,type Chapter,type Draft,type S} from '../../shared/http'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{book:Book,chapters:Chapter[],current:Chapter}>()
const {book,current}=props,base='/book/'+book.id,c=chapter(book,current.id),path=c+'/handoffs'
const {error,busy,run}=useAction(),route=useRoute(),router=useRouter()
const final=ref<S['RevisionDetail']>(),previous=ref<S['RevisionDetail']>(),history=ref<S['HandoffInfo'][]>([])
const facts=ref<S['FactInfo'][]>([]),checked=ref<string[]>([]),summary=ref(''),notes=ref(''),plans=ref('')
const reading=ref(!!route.query.from),dirty=ref(false),done=ref(''),source=ref(''),quote=ref<string[]>([])
const same=computed(()=>history.value.find(h=>h.revision_id===final.value?.id))
const stale=computed(()=>same.value?.status==='stale'?same.value:!same.value?history.value[0]:undefined)
const review=computed(()=>reading.value&&same.value?.status==='approved')
const selected=computed(()=>facts.value.filter(f=>checked.value.includes(f.id)))
const pending=computed(()=>plans.value.split('\n').map(v=>v.trim()).filter(Boolean))
const changed=()=>{dirty.value=true;done.value=''}
function guard(){return !busy.value&&(!dirty.value||confirm('还没有保存交接，确认离开？'))}
onBeforeRouteLeave(guard)
onBeforeRouteUpdate((to) => to.params.chapter === route.params.chapter || guard())
function beforeUnload(e:BeforeUnloadEvent){if(dirty.value){e.preventDefault();e.returnValue=true}}
onBeforeUnmount(()=>window.removeEventListener('beforeunload',beforeUnload))
function choose(e:Event){const el=e.target as HTMLSelectElement;router.push(base+'/handoff/'+el.value);el.value=current.id}
function fill(h?:S['HandoffInfo']){
 summary.value=h?.summary||'';notes.value=h?.author_notes||'';plans.value=h?.pending_items.join('\n')||''
 checked.value=facts.value.filter(f=>h?.source_refs.includes(f.id)).map(f=>f.id)
}
const revision=(id:string)=>api<S['RevisionDetail']>(c+'/revisions/'+id)
onMounted(()=>{window.addEventListener('beforeunload',beforeUnload);run(async()=>{
 const [draft,rows]=await Promise.all([api<Draft>(c+'/draft'),list<S['HandoffInfo']>(path)])
 history.value=rows
 if(draft.final_id){
 const [text,valid]=await Promise.all([revision(draft.final_id),list<S['FactInfo']>(branch(book)+'/facts?status=accepted&source_revision_id='+draft.final_id)])
 final.value=text;facts.value=valid
 }
 if(stale.value)previous.value=await revision(stale.value.revision_id)
 fill(stale.value?undefined:same.value)
})})
const acknowledged=ref(false)
function reuseNotes(){acknowledged.value=true;notes.value=stale.value?.author_notes||'';plans.value=stale.value?.pending_items.join('\n')||'';changed()}
function save(approve:boolean){run(async()=>{
 const row=await api<S['HandoffInfo']>(path,'POST',{revision_id:final.value!.id,lock_version:same.value?.lock_version||0,summary:summary.value,pending_items:pending.value,source_refs:checked.value,author_notes:notes.value})
 history.value=[row,...history.value.filter(h=>h.id!==row.id)];dirty.value=false;done.value='交接草稿已保存'
 if(approve){const decision=await api<S['HandoffDecision']>(path+'/'+row.id+'/decisions','POST',{status:'approved',lock_version:row.lock_version});history.value[0]={...row,...decision};reading.value=true;done.value='交接已确认'}
})}
function evidence(fact?:S['FactInfo']){run(async()=>{
 const rows=fact?await list<S['FactEvidence']>(branch(book)+'/facts/'+fact.id+'/sources'):[]
 quote.value=rows.filter(s=>s.revision_id===final.value?.id).map(s=>s.quote)
 source.value=fact?.body||'本章定稿'
})}
</script>
<template>
<header class="row between wrap"><h1>{{stale&&!acknowledged?'交接依据已换版':review?(route.query.from?'上章回顾':'本章回顾'):'整理章节交接'}}</h1>
<div class="row wrap"><select :value="current.id" aria-label="交接章节" @change="choose" :disabled="busy"><option v-for="(item,index) in chapters" :value="item.id" :key="item.id">第 {{index+1}} 章　{{item.title}}</option></select>
<RouterLink :to="base+'/write/'+current.id">回看该章</RouterLink><button class="outline" v-if="review" @click="reading=false"><NotebookPen/>编辑交接</button></div></header>
<p v-if="error" class="error" role="alert">{{error}}</p><p v-if="done" role="status">{{done}}</p>
<template v-if="stale&&!acknowledged"><p class="warning">旧摘要与引用已停用。请对照原文，只沿用仍有用的手记和待办。</p>
<div class="grid"><article class="card stack"><h2>变动的原文</h2><template v-for="r in [previous,final]" :key="r?.id"><template v-if="r"><strong>{{r===final?'当前定稿':'原定稿'}} · R{{r.seq}}</strong><div class="prose scroll">{{r.plain_text}}</div></template></template></article>
<section class="panel stack"><h2>保留的作者手记</h2><p class="prose">{{stale.author_notes||'没有手记'}}</p><p class="rule" v-for="(item,i) in stale.pending_items" :key="i">{{item}}</p>
<div class="row between wrap" v-if="final"><button @click="acknowledged=true">重新整理</button><button class="primary" @click="reuseNotes">只沿用手记与待办</button></div></section></div></template>
<template v-else-if="final">
<section v-if="review" class="landscape stack"><small>{{current.title}}　定稿 R{{final.seq}}</small><h2>{{Array.from(final.plain_text).slice(-46).join('')}}</h2></section>
<div class="grid folio"><article class="card stack"><div class="row between wrap"><h2>{{review?'已经发生':'本章回顾'}}</h2><button :disabled="busy" @click="evidence()"><BookOpen/>定稿 R{{final.seq}}</button></div>
<p v-if="review" class="prose">{{summary||'尚无摘要'}}</p><label v-else>本章摘要<textarea rows="5" v-model="summary" @input="changed" placeholder="写下本章已经发生的事…"/></label>
<div class="row between wrap"><h3>同版记忆</h3><button v-if="!review&&facts.length" @click="checked=facts.map(f=>f.id);changed()">复用同版结果</button></div>
<p v-if="!(review?selected:facts).length">尚无已确认的同版记忆。</p>
<div class="row rule between" v-for="f in review?selected:facts" :key="f.id"><label class="row"><input v-if="!review" v-model="checked" type="checkbox" :value="f.id" @change="changed"><span class="prose">{{f.body}}</span></label><button class="tiny" @click="evidence(f)">原文</button></div>
<small>复用只读取本章定稿的已确认记录，不调用模型。</small></article>
<section class="card plan stack"><div class="row between"><h2>{{review?'作者手记':'下章怎么写'}}</h2><small>仅作计划</small></div>
<template v-if="review"><p class="prose">{{notes||'没有手记'}}</p><p v-for="(item,i) in pending" :key="i" class="rule">{{item}}</p></template>
<template v-else><label>悬念与下一章切入点<textarea rows="4" v-model="notes" @input="changed" placeholder="还没解决的问题，准备从哪一幕接着写？"/></label><label>留给自己的待办<textarea rows="4" v-model="plans" @input="changed" placeholder="每行一条"/></label></template>
<small>手记和待办不会写入故事事实，也不会生成下一章。</small>
<div class="row between wrap" v-if="!review"><button @click="save(false)" :disabled="busy">保存交接草稿</button><button class="primary" @click="save(true)" :disabled="busy"><BookmarkCheck/>确认交接</button></div></section></div>
<Modal v-if="source" title="核对定稿原文" wide @close="source='' "><p>{{source}}</p><blockquote v-for="(q,i) in quote" :key="i">{{q}}</blockquote><div class="prose scroll">{{final.plain_text}}</div></Modal>
</template>
<p v-else-if="!busy&&!error" class="empty">这章还未定稿，可以先返回写作台继续写。</p>
</template>
<style scoped>.folio{grid-template-columns:minmax(0,1.25fr) minmax(0,1fr)}.plan{background:#e2e7d9}.plan .row:last-child{margin-top:auto}.landscape h2{max-width:55%;line-height:1.7}.warning{padding:15px 20px;border-radius:16px;background:#f4e4d2;color:#914828}select{width:auto;max-width:min(70vw,360px)}.scroll{max-height:35vh;overflow:auto}.tiny{flex:none}.rule span{overflow-wrap:anywhere}blockquote{border-left:2px solid var(--primary);padding:10px 16px;margin:16px 0}@media(max-width:820px){.folio{grid-template-columns:1fr}.landscape h2{max-width:80%;font-size:20px}}</style>
