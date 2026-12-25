<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref,shallowRef} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {offlineCopyLocation} from '../account/offlineLocation'
import {CloudOff,CloudUpload,Download,Plus} from '@lucide/vue'
import {list,message,Problem,saveText,type Chapter,type Draft,type S} from '../../shared/http'
import {copies,copyWriter,matchingCopy,offlineOwner,papers,protectDraft,session,type Copy,type PaperCache} from '../../shared/session'
import {syncCopy,textOf,verifyOwner} from './offline'
import {acceptDraft} from './paperCache'
import {copyChapter,offlineTarget} from './copyTarget'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{cache:PaperCache}>(),user=session(),route=useRoute()
const router=useRouter()
const data=props.cache,scope=data.base+'/chapters/'
const busy=ref(true),error=ref(''),dirty=ref(false),composing=ref(false),notice=ref('')
const saveFailed=ref(false)
const local=shallowRef<Copy[]>([]),drafts=ref(data.drafts),volumes=ref(data.volumes),chapterList=ref(data.chapters)
const selected=ref(''),text=ref(''),create=ref(false),title=ref(''),volume=ref(''),lost=ref<Copy>(),conflict=ref<{local:Copy,remote:Draft,path:string,created?:Chapter}>()
const copy=computed(()=>local.value.find(c=>c.key===selected.value)),baseDraft=computed(()=>drafts.value.find(d=>d.chapter_id===selected.value))
const clearProtection=protectDraft(data.owner,()=>dirty.value||saveFailed.value||composing.value)
const hasTarget=computed(()=>!!(copy.value||baseDraft.value))
const readOnlyMessage='当前稿件已不在本机，仅可查看。请另选章节或下载本机稿。'
const changedMessage='本机副本已在其他标签页变化，请刷新核对。'
function chapterTitle(id:string){return chapterList.value.find(c=>c.id===id)?.title||'本机稿件'}
function copyTitle(c:Copy){return c.newChapter?.title||chapterTitle(c.path.split('/').at(-1)!)}
const label=computed(()=>copy.value?copyTitle(copy.value):chapterTitle(selected.value))
const valid=()=>user.offline?.key===data.key&&user.offline.base===data.base&&offlineOwner()===data.owner
let writer=copyWriter()
let saving:Promise<void>=Promise.resolve(),generation=0,alive=true
function receive(e:Event){
 if(!valid()){check();return}
 if(composing.value)return
 const value=(e.target as HTMLTextAreaElement).value
 if(value===text.value)return
 text.value=value;change()
}
function finishComposition(e:CompositionEvent){
 const value=(e.target as HTMLTextAreaElement).value
 if(value!==text.value){text.value=value;change()}
 composing.value=false
}
function failed(){
 saveFailed.value=dirty.value=true
 error.value='本机保存失败，请先下载副本，保持页面开启。'
}
function change(){
 const seq=++generation,current=copy.value,source=baseDraft.value
 if(!valid()||busy.value||(!current&&!source)){failed();return}
 dirty.value=true;saveFailed.value=false;notice.value='';error.value=''
 const rows=text.value.split('\n').map((line,i)=>({id:current?.paragraphs[i]?.id||source?.content_json[i]?.id||crypto.randomUUID(),text:line}))
 const next:Copy={key:current?.key||crypto.randomUUID(),owner:data.owner,path:current?.path||scope+source!.chapter_id,etag:current?.etag??source!.etag,request:crypto.randomUUID(),time:Date.now(),paragraphs:rows,newChapter:current?.newChapter}
 selected.value=next.key;local.value=[next,...local.value.filter(c=>c.key!==next.key)]
 saving=writer.write(next).then(async row=>{
   if(seq!==generation)return
   if(row.key!==next.key){
     const fresh=await readCopies()
     if(seq!==generation)return
     if(!fresh.some(c=>c.key===row.key&&c.request===row.request)){failed();return}
     local.value=fresh;selected.value=row.key;notice.value='其他标签页已修改，已保留两份稿件'
     if(route.query.copy===next.key)void router.replace(offlineCopyLocation(data,row))
   }
   dirty.value=false
 }).catch(()=>{if(seq===generation)failed()})
}
function select(id:string,updateRoute=true){
 if(composing.value||dirty.value||busy.value)return
 const item=local.value.find(c=>c.key===id),draft=drafts.value.find(d=>d.chapter_id===id)
 if(!item&&!draft){
   selected.value='';writer=copyWriter()
   error.value=readOnlyMessage
   return
 }
 selected.value=id;writer=copyWriter(item);text.value=item?textOf(item):draft!.plain_text
 // 切章和同步后的正式章映射都经过这里。刷新时按地址恢复同一份稿件。
 const chapter=item ? copyChapter(item,data.owner,data.base) : id
 if(updateRoute && chapter && (route.params.chapter!==chapter || route.query.copy!==item?.key)){
   const target=item ? offlineCopyLocation(data,item) : '/book/'+data.book+'/write/'+chapter
   void router.replace(target)
 }
 if(error.value===readOnlyMessage)error.value=''
}
function start(){title.value='';volume.value='';create.value=true}
async function createChapter(){
 if(!valid()||busy.value||!title.value||dirty.value||composing.value)return
 const id=crypto.randomUUID(),row:Copy={owner:data.owner,key:crypto.randomUUID(),path:scope+id,etag:'',time:Date.now(),request:crypto.randomUUID(),paragraphs:[{id:crypto.randomUUID(),text:''}],newChapter:{id,title:title.value,volume:volume.value||null}}
 busy.value=true
 try{
   await copies.add(row);local.value=[row,...local.value];create.value=false;busy.value=false;select(row.key)
 }catch{error.value='无法在本机保存新章。'}finally{busy.value=false}
}
function readCopies(){return copies.where('owner').equals(data.owner).filter(c=>!!copyChapter(c,data.owner,data.base)).reverse().sortBy('time')}
// 从同一份持久化快照恢复选中项。副本失效时只允许回到它对应的服务器章节。
async function refresh(target?:string,previous?:Copy){
 const [rows,cache]=await papers.db.transaction('r',papers,copies,()=>Promise.all([readCopies(),papers.get(data.key)]))
 if(!alive||!valid()||dirty.value)return
 if(!cache||cache.owner!==data.owner||cache.base!==data.base)throw Error('离线资料已变化，请重新准备。')
 local.value=rows;drafts.value=cache.drafts;chapterList.value=cache.chapters
 if(!lost.value)volumes.value=cache.volumes
 if(target===undefined){
   const requested=route.query.copy
   const id=String(route.params.chapter||'')
   target=offlineTarget(cache,rows,id,requested===undefined?undefined:typeof requested==='string'?requested:'')
   if(!target||String(route.params.id)!==data.book){
     busy.value=false;selected.value='';text.value='';writer=copyWriter()
     error.value=requested!==undefined?'指定的本机副本已不存在或不属于本章，请返回设备页重新选择。':id?'此章节不在本机缓存中，写作台保持只读。':readOnlyMessage
     return
   }
   // 保留普通章节链接，避免共享设备重新登录后要求打开私有副本。
   busy.value=false
   return select(target,false)
 }
 if(previous&&target===previous.key&&!rows.some(c=>c.key===target)){
   const client=previous.newChapter?.id
   target=client?cache.chapters.find(c=>c.client_chapter_id===client)?.id||'':previous.path.slice(scope.length)
 }
 busy.value=false;select(target)
}
async function synchronize(){
 if(!alive||busy.value||composing.value||!valid()||create.value||conflict.value||lost.value)return
 await saving
 if(!alive||dirty.value||composing.value||busy.value||!valid())return
 busy.value=true;error.value=notice.value=''
 const previous=copy.value
 let target=selected.value
 try{
   await verifyOwner(data.owner)
   for(const item of [...local.value].sort((a,b)=>Number(!a.newChapter)-Number(!b.newChapter))){
     if(!alive||!valid()||dirty.value)return
     if(!await matchingCopy(item).count()){error.value=changedMessage;continue}
     try{
       const result=await syncCopy(data,item)
       if(!alive||!valid())return
       if(result.conflict){
         conflict.value||={local:item,remote:result.conflict,path:result.path,created:result.created}
         continue
       }
       const d=result.draft
       const accepted=await acceptDraft(data,item,d,{created:result.created,pin:target})
       if(!accepted){error.value=changedMessage;continue}
       if(item.key===selected.value)target=d.chapter_id
     }catch(e){
       if(e instanceof Problem&&e.status===404&&item.newChapter?.volume){
         volumes.value=await list<S['VolumeInfo']>(data.base+'/volumes');lost.value=item;volume.value='';continue
       }
       if(!dirty.value)error.value=message(e)
       if(e instanceof TypeError)break
     }
   }
   await refresh(target,previous)
   if(alive&&valid()&&!dirty.value&&!local.value.length&&!error.value&&baseDraft.value){
     notice.value='已同步';location.replace('/book/'+data.book+'/write/'+baseDraft.value.chapter_id)
   }
 }catch(e){if(!dirty.value)error.value=message(e)}finally{busy.value=false}
}
async function revise(row:Copy,target:string,apply:()=>Promise<boolean|number>){
 if(busy.value||dirty.value||composing.value||!valid())return
 busy.value=true
 try{
   const changed=await apply()
   if(lost.value?.key===row.key)lost.value=undefined
   if(conflict.value?.local.key===row.key)conflict.value=undefined
   await refresh(changed?target:row.key,row)
   if(!changed){if(hasTarget.value)error.value=changedMessage;return}
 }catch(e){error.value=message(e);return}finally{busy.value=false}
 await synchronize()
}
async function relocate(){
 const row=lost.value,chapter=row?.newChapter
 if(!row||!chapter)return
 await revise(row,row.key,()=>matchingCopy(row).modify({newChapter:{...chapter,volume:volume.value||null},request:crypto.randomUUID()}))
}
async function resolve(keep:'both'|'local'|'remote'){
 const item=conflict.value;if(!item||!valid())return
 const {remote,local:row,path,created}=item
 if(keep==='remote'){
   if(confirm('放弃这份本机修改，使用服务器稿件？'))await revise(row,remote.chapter_id,()=>acceptDraft(data,row,remote,{created}))
   return
 }
 const rows=keep==='both'?[...remote.content_json.map(p=>({id:p.id||crypto.randomUUID(),text:p.text||''})),...row.paragraphs.map(p=>({...p,id:crypto.randomUUID()}))]:row.paragraphs
 const revision={path,etag:remote.etag,paragraphs:rows,request:crypto.randomUUID()}
 await revise(row,row.key,()=>acceptDraft(data,row,remote,{created,revision}))
}
function unload(e:BeforeUnloadEvent){if(dirty.value||composing.value){e.preventDefault();e.returnValue=true}}
function check(){if(!valid())user.lockOffline()}
const timer=setInterval(check,30000)
onMounted(async()=>{
 document.addEventListener('visibilitychange',check)
 window.addEventListener('storage',check)
 window.addEventListener('online',synchronize)
 window.addEventListener('beforeunload',unload)
 try{await refresh()}catch{error.value='无法读取本机稿件，请检查浏览器存储。'}finally{busy.value=false}
 if(navigator.onLine&&route.path==='/devices')notice.value='核对本机稿件后可手动同步。'
})
onBeforeUnmount(()=>{alive=false;clearInterval(timer);document.removeEventListener('visibilitychange',check);window.removeEventListener('storage',check);window.removeEventListener('online',synchronize);window.removeEventListener('beforeunload',unload)})
</script>
<template>
<main class="offline page stack"><header class="row between wrap"><h2>{{data.title}}</h2><span class="row"><CloudOff/>{{busy?'同步中…':saveFailed?'正文未保存':dirty?'正在保存到本机':notice||'离线写作'}} · {{local.length}} 份待同步</span><button class="primary" :disabled="busy||composing||dirty" @click="synchronize"><CloudUpload/>重新同步</button></header>
<p v-if="error" class="error" role="alert">{{error}} <button v-if="saveFailed&&hasTarget" :disabled="busy" @click="change">重试保存</button></p>
<div class="shelf"><aside class="stack"><h3>本机稿件</h3><button class="outline" :disabled="busy||dirty" @click="start"><Plus/>离线新章</button>
<button v-for="c in local" :key="c.key" class="item between" :class="{chosen:c.key===selected}" @click="select(c.key)">{{copyTitle(c)}}<small>仅存本机</small></button>
<h3>最近章节</h3><template v-for="chapter in chapterList" :key="chapter.id"><button v-if="drafts.some(d=>d.chapter_id===chapter.id)&&!local.some(c=>c.path===scope+chapter.id)" class="item" :class="{chosen:chapter.id===selected}" @click="select(chapter.id)">{{chapter.title}}</button></template>
<details><summary>全部目录</summary><p v-for="c in chapterList" :key="c.id">{{c.title}}</p></details></aside>
<section class="card stack"><h1>{{label}}</h1><textarea aria-label="离线正文" :readonly="busy||!hasTarget" :value="text" @compositionstart="composing=true" @compositionend="finishComposition" @input="receive"/><div class="row between"><small>{{Array.from(text.replace(/\s/g,'')).length}} 字</small><button @click="saveText(label+'.txt',text);dirty=false;saveFailed=false;clearProtection()"><Download/>下载本机稿</button></div></section>
<aside class="stack"><h3>离线资料</h3><details v-for="o in data.outlines" :key="o.id"><summary>{{o.title}}</summary><p class="prose">{{o.body}}</p></details><details v-for="e in data.people" :key="e.id"><summary>{{e.name}}</summary><p v-for="(v,k) in e.attributes" :key="k">{{k}}　{{v}}</p></details><details v-for="w in data.worlds" :key="w.id"><summary>{{w.name}}</summary><p>{{w.description}}</p><p v-for="(rule,k) in w.rules" :key="k">{{k}}　{{rule}}</p></details><small>资料来自上次离线准备。重连后核对身份和正文版本，再同步修改。</small></aside></div>
<Modal v-if="create" title="离线新章" @close="create=false"><form class="stack" @submit.prevent="createChapter"><label>章节标题<input required maxlength="200" v-model.trim="title"></label><label>所属分卷<select v-model="volume"><option value="">未分卷</option><option v-for="v in volumes" :key="v.id" :value="v.id">{{v.title}}</option></select></label><button class="primary" :disabled="busy||!title">保存到本机</button></form></Modal>
<Modal v-if="lost" title="离线新章 · 重新选卷" @close="lost=undefined"><div class="stack"><h3>{{copyTitle(lost)}}</h3><p>原分卷已不可用。请选择新位置，本机稿件会保留。</p><div class="prose scroll">{{textOf(lost)}}</div><label>保存到<select v-model="volume"><option value="">未分卷</option><option v-for="v in volumes" :key="v.id" :value="v.id">{{v.title}}</option></select></label><button @click="saveText(copyTitle(lost)+'.txt',textOf(lost))">导出本机稿</button><button class="primary" :disabled="busy" @click="relocate">确认并同步</button></div></Modal>
<Modal v-if="conflict" wide title="核对两份稿件" @close="conflict=undefined"><div class="stack"><h3>{{copyTitle(conflict.local)}} · 版本冲突</h3><div class="grid"><article><h3>本机稿件</h3><p class="scroll prose">{{textOf(conflict.local)}}</p></article><article><h3>服务器稿件</h3><p class="scroll prose">{{conflict.remote.plain_text}}</p></article></div><div class="row wrap"><button :disabled="busy" @click="resolve('remote')">使用服务器稿</button><button :disabled="busy" @click="resolve('local')">本机稿另存为新版</button><button class="primary" :disabled="busy" @click="resolve('both')">保留两份并合并</button></div></div></Modal>
</main></template>
<style scoped>.shelf{display:grid;grid-template-columns:210px minmax(0,1fr) 225px;gap:24px}.offline h1{text-align:center}.offline textarea{border:none;min-height:58vh;padding:16px clamp(12px,3vw,54px);font:18px/2.08 var(--serif)}.offline .chosen{background:var(--soft)}.offline aside{overflow-wrap:anywhere}.offline small{flex:none}@media(max-width:900px){.shelf{grid-template-columns:minmax(0,1fr)}.offline aside:first-child{flex-direction:row;flex-wrap:wrap;align-items:center;gap:6px}.offline .item{width:auto}.offline aside h3{font-size:17px}}</style>
