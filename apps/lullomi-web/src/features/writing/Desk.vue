<script setup lang="ts">
import {computed,ref,onMounted,onBeforeUnmount,watch,toRefs,nextTick} from 'vue'
import {useRouter,useRoute} from 'vue-router'
import {EditorContent} from '@tiptap/vue-3'
import {PanelsTopLeft,Plus,PanelLeft,PanelRight,History,Feather,Sparkles,Check,CloudCheck,Maximize,Minimize,Columns2,SlidersHorizontal,Search,PenLine,X,BookOpen,Type,Bookmark,Download} from '@lucide/vue'
import {api,Problem,branch,chapter,list,saveText,useAction,type Chapter,type S,type Draft} from '../../shared/http'
import {reading,session,offlineOwner,papers,copies,allowOffline} from '../../shared/session'
import {prepare,production} from './offline'
import {cacheDraft} from './paperCache'
import {copyChapter} from './copyTarget'
import Logo from '../../shared/Logo.vue'
import Cover from '../../shared/Cover.vue'
import Modal from '../../shared/Modal.vue'
import FindPanel from './FindPanel.vue'
import Annotations from './Annotations.vue'
import Automatic from '../ai/Automatic.vue'
import Assistance from '../ai/Assistance.vue'
import Assistant from '../ai/Assistant.vue'
import {useLayout,modes,defaults,type Mode} from './layout'
import {useDraft} from './useDraft'
import {takeSearch,searchRange} from './search'
import {paragraphs} from './document'
const sheet=ref<HTMLElement>()
let rememberPosition=()=>{}
onBeforeUnmount(()=>rememberPosition())
const {draft,editor,dirty,composing,status,problem,words,conflict,selection,open,render,flush,resolve,path,clearProtection}=useDraft()
const router=useRouter(),route=useRoute(),id=String(route.params.id),book=ref<S['BookSettings']>(),chapters=ref<Chapter[]>([]),current=ref<Chapter>(),volumes=ref<S['VolumeInfo'][]>([]),volume=ref(''),outlines=ref<S['OutlineNodeInfo'][]>([]),history=ref<S['RevisionInfo'][]>([]),old=ref<S['RevisionDetail']>(),order=ref(0),name=ref(''),filter=ref(''),search=ref(false),nav=ref(false),drawer=ref(''),modal=ref(''),focus=ref(false),ai=ref(false),tabs=ref<string[]>([]),split=ref<Draft>(),compare=ref(''),marks=ref(false),{busy,error,run}=useAction()
const no=computed(()=>chapters.value.findIndex(c=>c.id===current.value?.id)+1),visible=computed(()=>chapters.value.filter(c=>c.title.includes(filter.value))),base='/book/'+id
const assistant=ref<InstanceType<typeof Assistant>>(),assistance=ref<InstanceType<typeof Assistance>>()
const finding=ref(false),findPanel=ref<InstanceType<typeof FindPanel>>()
const titles:Record<string,string>={automatic:'本书自动调用',new:'新建章节',volume:'新建分卷',rename:'编辑章节',history:'版本历史',final:'确认定稿',layout:'写作布局',format:'稿纸设置',split:'分屏对读',marks:'批注与书签'}
const user=session()
const layout=useLayout(user.me!.preferences),{settings,mode,saved,resize}=layout
const {size,theme,height,spacing,indent,font,typewriter,collapsedLeft,collapsedRight,reverse}=toRefs(settings)
const cached=ref(false),disconnected=ref(!navigator.onLine),offlineMessage=ref('')
function online(){disconnected.value=!navigator.onLine}
function cachePaper(){run(async()=>{
 if(!draft.value||!book.value||!await flush())throw Error('请先核对并同步当前章节。')
 await prepare(book.value,chapters.value,draft.value,volumes.value,outlines.value,order.value)
 cached.value=true;offlineMessage.value=production?'离线准备完成':'开发服务只保留本机稿件，断网刷新需要生产构建。'
})}
async function switchOffline(){
 if(composing.value||!draft.value||!book.value||!cached.value)return
 if(dirty.value&&!await flush()){error.value='当前正文尚未同步，已保留在写作台。请恢复网络并完成同步后再进入离线写作。';return}
 const owner=user.me!.id,cache=await papers.get(owner+':'+id)
 if(cache&&cache.owner===offlineOwner()&&cache.base===branch(book.value)&&cache.drafts.some(d=>d.chapter_id===draft.value!.chapter_id)){
  if(!route.params.chapter)await router.replace(base+'/write/'+draft.value.chapter_id)
  user.offline=cache
 }
 else error.value='本章尚未完成离线准备。'
}
function downloadDraft(){saveText((current.value?.title||'本章')+'.txt',editor.value?.getText()||'');dirty.value=false;clearProtection()}
const tabsKey='tabs:'+user.me!.id+':'+id
let previous:Mode='assist'
function choose(m:Mode,restore=false){
 if(m==='focus'){if(mode.value!=='focus')previous=mode.value;focus.value=true;drawer.value=''}
 else {focus.value=false;ai.value=m==='author';nav.value=m==='plan'||ai.value;marks.value=false;finding.value=false
 if(!restore){collapsedRight.value=false;collapsedLeft.value=false;drawer.value=window.innerWidth<=1100&&m!=='assist'?'right':''}}
 mode.value=m;modal.value='';split.value=undefined
 if(!restore)nextTick(()=>editor.value?.commands.focus(undefined,{scrollIntoView:false}))
}
function setFocus(){if(!focus.value){choose('focus');return}choose(previous,true);nextTick(()=>editor.value?.commands.focus(undefined,{scrollIntoView:false}))}
function viewCheck(task:string){choose('review');void assistant.value?.viewCheck(task)}
async function confirmFinal(){show('final');await nextTick();await assistance.value?.beforeFinal()}
function saveLayout(){run(async()=>{await layout.save(branch(book.value!));modal.value=''})}
function swap(){reverse.value=!reverse.value}
watch([settings,mode],()=>{saved.value=false})
watch([editor,typewriter],([ed,on],_,cleanup)=>{
 if(!ed||!on)return
 let frame=0
 function center(){
  cancelAnimationFrame(frame)
  frame=requestAnimationFrame(()=>{
   if(!ed||ed.isDestroyed||!ed.isFocused||!ed.state.selection.empty||ed.view.composing)return
   const viewport=sheet.value;if(!viewport)return
   const {top,bottom}=ed.view.coordsAtPos(ed.state.selection.head)
   viewport.scrollTop+=(top+bottom-viewport.clientHeight)/2-viewport.getBoundingClientRect().top
  })
 }
 ed.on('update',center);ed.on('selectionUpdate',center)
 cleanup(()=>{ed.off('update',center);ed.off('selectionUpdate',center);cancelAnimationFrame(frame)})
})
function windowWidth(){return window.innerWidth}
function goto(ch:Chapter){return router.push(base+'/write/'+ch.id)}
const pendingChapter=ref<{key:string,body:{client_chapter_id:string,title:string,volume_id:string|null}}>()
function show(value:string){
 const prior=value==='new'?pendingChapter.value?.body:undefined
 error.value='';name.value=prior?.title??(value==='rename'?current.value!.title:'')
 volume.value=prior?prior.volume_id||'':current.value?.volume_id||'';modal.value=value;old.value=undefined
 if(value==='history')run(async()=>{history.value=await list(path.value+'/revisions')})
}
function close(){if(!busy.value){modal.value='';error.value=''}}
function toggle(side:string){if(window.innerWidth<(side==='left'?821:1101))drawer.value=drawer.value===side?'':side;else if(side==='left')collapsedLeft.value=!collapsedLeft.value;else collapsedRight.value=!collapsedRight.value}
async function directory(){const p=branch(book.value!);const data=await api<S['Chapters']>(p+'/chapters?limit=200');chapters.value=data.next_cursor!=null?await list(p+'/chapters'):data.items;order.value=data.order_version;volumes.value=await list(p+'/volumes');outlines.value=await list(p+'/outlines')}
async function searchJump(ch:Chapter){
 const jump=takeSearch(route.query.jump,{owner:user.me!.id,book:id,chapter:ch.id})
 if(!jump||!book.value||!draft.value||!editor.value||conflict.value||dirty.value)throw Error('原文已变化或定位已失效，请重新搜索。')
 const a=jump.anchor
 await nextTick()
 if(jump.action==='locate'){
  const range=searchRange(paragraphs(editor.value.getJSON()),draft.value.revision_id,a)
  if(!range||ch.id!==a.chapter_id)throw Error('原文已变化，请重新搜索。')
  editor.value.chain().focus().setTextSelection(range).scrollIntoView().run()
  return
 }
 const source=chapters.value.slice(0,no.value-1).find(x=>x.id===a.chapter_id)
 if(!source)throw Error('原文已变化，请重新选择前文章节。')
 const original=await api<Draft>(chapter(book.value,source.id)+'/draft')
 if(original.final_id!==a.revision_id)throw Error('所选定稿已变化，请重新搜索。')
 const rev=await api<S['RevisionDetail']>(chapter(book.value,source.id)+'/revisions/'+a.revision_id)
 const text=rev.content_json.find(p=>p.id===a.paragraph_id)?.text
 if(!text||!assistant.value)throw Error('所选段落已失效，请重新搜索。')
 if(focus.value)choose('assist',true)
 collapsedRight.value=false
 if(windowWidth()<1101)drawer.value='right'
 await nextTick()
 assistant.value?.cite({chapter_id:source.id,revision_id:rev.id,paragraph_id:a.paragraph_id},source.title,text)
}
onMounted(()=>run(async()=>{
 book.value=await api('/projects/'+id);await directory()
 const selectedBook=book.value!
 if(!user.shared){try{await layout.read(branch(selectedBook));choose(mode.value,true)}catch{error.value='未能读取个人布局，已使用默认稿纸。'}}
 const cid=String(route.params.chapter||reading()[id]||'')
 const requested=route.query.copy
 let selectedCopy
 if(requested!==undefined){
  selectedCopy=typeof requested==='string'&&!user.shared?await copies.get(requested):undefined
  if(!cid||!selectedCopy||copyChapter(selectedCopy,user.me!.id,branch(selectedBook))!==cid)throw Error('指定的本机副本已不存在或不属于本章。写作台保持只读。')
  if(selectedCopy.newChapter){
   const cache=await papers.get(user.me!.id+':'+id)
   if(!cache||cache.owner!==user.me!.id||cache.base!==branch(selectedBook))throw Error('本章是尚未同步的离线新章，请返回设备页核对或下载。')
   allowOffline(user.me!.id);user.offline=cache;return
  }
 }
 current.value=cid?chapters.value.find(c=>c.id===cid):chapters.value[0]
 if(cid&&!current.value)throw Error('此章节已不在当前目录中。为避免误改其他章节，写作台保持只读。')
 if(!current.value){show('new');return}
 const ch=current.value
 await open(chapter(selectedBook,ch.id),typeof requested==='string'?requested:undefined);reading(id,ch.id)
 const positionKey='desk-position:'+id+':'+ch.id
 const position=JSON.parse(sessionStorage.getItem(positionKey)||'null') as {scroll:number,anchor?:number}|null
 rememberPosition=()=>{if(sheet.value&&editor.value)sessionStorage.setItem(positionKey,JSON.stringify({scroll:sheet.value.scrollTop,anchor:editor.value.state.selection.head}))}
 if(position){
  if(position.anchor!==undefined&&editor.value)editor.value.commands.setTextSelection(Math.min(position.anchor,editor.value.state.doc.content.size))
  await nextTick()
  if(sheet.value)sheet.value.scrollTop=position.scroll
 }
 if(!user.shared&&offlineOwner()===user.me!.id){const snapshot=await papers.get(user.me!.id+':'+id);if(snapshot&&snapshot.base===branch(selectedBook)){cached.value=true;await updateCache(draft.value!)}}
 tabs.value=Array.from(new Set([...JSON.parse(sessionStorage.getItem(tabsKey)||'[]'),ch.id])).filter(x=>chapters.value.some(c=>c.id===x));sessionStorage.setItem(tabsKey,JSON.stringify(tabs.value));if(route.query.task||route.query.ai)choose('author');if(route.query.jump)await searchJump(ch)
}))
async function updateCache(d:Draft){
 if(!cached.value||!book.value||!user.me||user.shared)return
 const owner=user.me.id
 if(offlineOwner()!==owner)return
 await cacheDraft(owner+':'+id,branch(book.value),d,{orderVersion:order.value,chapters:chapters.value,volumes:volumes.value})
}
watch(draft,d=>{if(d&&cached.value)void updateCache(d).catch(()=>{cached.value=false;error.value='无法更新离线缓存，请重新准备。'})})
function update(){run(async()=>{const p=branch(book.value!);if(!await flush())throw Error('请先核对并同步当前稿件');if(modal.value==='new'){
 const retry=!!pendingChapter.value
 const request=pendingChapter.value??={key:crypto.randomUUID(),body:{title:name.value,volume_id:volume.value||null,client_chapter_id:crypto.randomUUID()}}
 let result:Chapter
 try{result=await api<Chapter>(p+'/chapters','POST',request.body,undefined,request.key)}
 catch(e){if(!retry&&e instanceof Problem&&e.status>=400&&e.status<500&&e.status!==408)pendingChapter.value=undefined;throw e}
 pendingChapter.value=undefined;modal.value='';await goto(result);return
}
if(modal.value==='volume')await api(p+'/volumes','POST',{title:name.value,sort_key:volumes.value.length+1});else if(modal.value==='rename')await api(path.value,'PATCH',{title:name.value,volume_id:volume.value||null},'"'+order.value+'"');await directory();current.value=chapters.value.find(c=>c.id===current.value?.id);modal.value=''})}
function version(restore=false){run(async()=>{if(!await flush()||!draft.value)return;const d=draft.value;if(restore){const result=await api<Draft>(path.value+'/revisions/'+old.value!.id+'/restore','POST',undefined,d.etag);render(result)}else{await api(path.value+'/finalizations','POST',{revision_id:d.revision_id},d.etag);render(await api(path.value+'/draft'))}modal.value=''})}
function findChapter(){
 if(!editor.value||composing.value||modal.value||conflict.value)return
 if(focus.value)setFocus()
 marks.value=false;split.value=undefined;collapsedRight.value=false;finding.value=true
 if(windowWidth()<1101)drawer.value='right'
 nextTick(()=>findPanel.value?.focus())
}
function hotkey(e:KeyboardEvent){if(e.isComposing||composing.value||document.querySelector('dialog[open]'))return;if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='f'){e.preventDefault();findChapter();return}if(e.key==='Escape'&&!modal.value){drawer.value='';finding.value=false;if(focus.value)setFocus()}if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='s'){e.preventDefault();void flush()}}
onMounted(()=>{window.addEventListener('keydown',hotkey);window.addEventListener('online',online);window.addEventListener('offline',online)});onBeforeUnmount(()=>{window.removeEventListener('keydown',hotkey);window.removeEventListener('online',online);window.removeEventListener('offline',online)})
function finishSplit(){run(async()=>{split.value=await api(chapter(book.value!,compare.value)+'/draft');modal.value=''})}
function removeTab(cid:string){tabs.value=tabs.value.filter(t=>t!==cid);sessionStorage.setItem(tabsKey,JSON.stringify(tabs.value))}
</script>
<template><main class="desk" :class="[theme,{typewriter,focus,reverse,hideleft:collapsedLeft,hideright:collapsedRight,split:!!split}]" :style="{'--left':settings.left+'px','--right':settings.right+'px','--fontSize':size+'px','--height':height,'--spacing':spacing+'px','--indent':indent?'2em':'0','--typeface':font}">
<header class="bar row between"><div class="row"><Logo/><button class="leftSwitch" title="显示目录" @click="toggle('left')"><PanelLeft/></button><RouterLink class="bookTitle cut" :to="base">{{book?.title}}</RouterLink><button class="saving" @click="flush" title="立即保存"><CloudCheck/>{{status}}</button></div>
<div class="modes row"><button :class="{active:!ai}" @click="choose('assist')"><Feather/>手写</button><button :class="{active:ai}" @click="choose('author')"><Sparkles/>AI 主笔</button></div>
<div class="row tools"><button class="splitBtn" @click="split?split=undefined:show('split')"><Columns2/>{{split?'收起':'分屏'}}</button><button aria-label="专注" @click="setFocus"><Minimize v-if="focus"/><Maximize v-else/><span>{{focus?'退出专注':'专注'}}</span></button><button aria-label="历史" @click="show('history')" :disabled="!draft"><History/><span>历史</span></button><button class="rightSwitch" title="打开侧栏" @click="toggle('right')"><PanelRight/></button><button class="primary" @click="confirmFinal" :disabled="!draft||!words||(!dirty&&draft.final_id===draft.revision_id)"><Check/>定稿</button></div></header>
<div class="deskBody"><button class="shade" v-if="drawer" @click="drawer=''" aria-label="关闭侧栏"></button>
<aside class="leftPane stack" @dragover.prevent @drop.prevent="$event.dataTransfer?.getData('text/x-lullomi-panel')==='right'&&swap()" :class="{opened:drawer==='left'}"><RouterLink draggable="true" @dragstart="$event.dataTransfer?.setData('text/x-lullomi-panel','left')" class="row miniBook" :to="base" v-if="book"><Cover :title="book.title" :cover-id="book.cover_id" style="width:39px"/><div class="cut"><h3 class="cut">{{book.title}}</h3><p>{{book.genre||'作品概览'}}</p></div></RouterLink>
<div class="tabs"><button :class="{active:!nav}" @click="nav=false">目录</button><button :class="{active:nav}" @click="nav=true">大纲</button><button class="right" title="查找章节" @click="search=!search"><Search/></button><button title="收起目录" @click="toggle('left')"><PanelLeft/></button></div><input v-if="search" v-model="filter" placeholder="搜索章节标题">
<div class="flexScroll"><template v-if="!nav"><div class="row between"><strong>章节目录</strong><RouterLink :to="base+'?tab=directory'">整理</RouterLink><button @click="show('volume')"><Plus/>分卷</button></div>
<template v-for="(ch,i) in visible" :key="ch.id"><strong class="item" v-if="ch.volume_id!==visible[i-1]?.volume_id&&ch.volume_id">{{volumes.find(v=>v.id===ch.volume_id)?.title}}</strong><button class="item" @click="goto(ch);drawer=''" :class="{chosen:ch.id===current?.id}"><i>{{String(chapters.indexOf(ch)+1).padStart(2,'0')}}</i><span class="cut">{{ch.title}}</span><Bookmark v-if="ch.id===current?.id" class="right"/></button></template><button class="item" @click="show('new')"><Plus/>新建章节</button></template>
<template v-else><details v-for="o in outlines" :key="o.id" class="rule"><summary>{{o.title}}</summary><p>{{o.body}}</p></details><RouterLink :to="base+'?tab=outlines'">管理故事大纲</RouterLink></template></div><div class="row between wrap" v-if="current"><RouterLink v-if="no>1" :to="base+'/handoff/'+chapters[no-2]!.id+'?from='+current.id">上章回顾</RouterLink><RouterLink v-if="draft?.final_id" :to="base+'/handoff/'+current.id">整理交接</RouterLink></div><RouterLink :to="base" class="row rule"><BookOpen/>作品概览与资料</RouterLink></aside>
<div class="grip leftGrip" role="separator" aria-label="调整目录宽度" @pointerdown.prevent="resize('left',$event)"/>
<section class="paper" v-if="book"><header class="row between"><div class="row labels"><div v-for="tab in tabs" :key="tab" class="row" :class="{chosen:current?.id===tab}"><button class="cut" @click="router.push(base+'/write/'+tab)">{{chapters.find(c=>c.id===tab)?.title}}</button><button v-if="tab!==current?.id" @click="removeTab(tab)" title="关闭标签"><X/></button></div><button @click="show('new')" title="新建章节"><Plus/></button></div><div class="row"><button title="本章查找与替换" @click="findChapter" :disabled="!draft"><Search/></button><RouterLink :to="'/search?book='+id+(current?'&from='+current.id:'')" title="查找" aria-label="全书搜索"><BookOpen/></RouterLink><button @click="finding=false;marks=!marks;collapsedRight=false;split=undefined;if(windowWidth()<1101)drawer='right'" title="批注与书签" :disabled="!draft"><Bookmark/></button><button title="写作布局" @click="show('layout')"><PanelsTopLeft/></button><button title="稿纸设置" @click="show('format')"><SlidersHorizontal/></button></div></header>
<div class="row wrap panel" v-if="cached&&disconnected"><span>网络已断开 · 本章已准备离线写作</span><button class="outline tiny right" @click="switchOffline">进入离线写作</button></div>
<p class="error" v-if="problem||error&&!modal" role="alert">{{problem||error}} <button @click="flush" v-if="dirty">重新同步</button><button @click="downloadDraft" v-if="dirty">下载当前正文</button></p>
<div class="sheets"><div ref="sheet" class="sheet flexScroll" v-if="current&&editor"><div class="heading"><p>第 {{no}} 章</p><button title="编辑章节" @click="show('rename')"><h1>{{current.title}}</h1><PenLine/></button><small>{{!dirty&&draft?.final_id===draft?.revision_id?'已定稿':'修订稿'}}</small></div><EditorContent :editor="editor" class="manuscript"/></div><button v-else-if="!chapters.length&&!busy" @click="show('new')">新建章节</button><article class="sheet flexScroll" v-if="split"><h2>{{chapters.find(c=>c.id===split?.chapter_id)?.title}} · 只读</h2><div class="prose">{{split.plain_text}}</div></article></div>
<Assistance v-if="editor&&draft" ref="assistance" :book="book" :editor="editor" :draft="draft" :dirty="dirty" :composing="composing" :blocked="!!modal||!!conflict||focus||finding" :author="ai" :flush="flush" @view="viewCheck" @apply="render"/>
<footer class="row"><small>本章 {{words.toLocaleString()}} 字</small><small>{{chapters.length}} 章</small><small v-if="saved">布局已保存</small><button aria-label="本书自动调用" :disabled="busy" @click="show('automatic')"><Sparkles/>辅助</button><button class="right" @click="show('format')">{{size}} px <Type/></button></footer></section>
<div class="grip rightGrip" role="separator" aria-label="调整助手宽度" @pointerdown.prevent="resize('right',$event)"/>
<aside class="rightPane stack" @dragover.prevent @drop.prevent="$event.dataTransfer?.getData('text/x-lullomi-panel')==='left'&&swap()" :class="{opened:drawer==='right'}"><FindPanel v-if="finding&&editor&&draft" ref="findPanel" :key="editor.instanceId" :editor="editor" :draft="draft" :flush="flush" :path="path" :base="base" :composing="composing" @close="finding=false;drawer=''"/><Annotations v-if="marks&&editor&&draft" :editor="editor" :dirty="dirty" :draft="draft" :path="path" :flush="flush" :selection="selection" @close="marks=false" @locate="drawer=''"/><div v-show="!marks&&!finding" style="display:contents"><Assistant ref="assistant" v-if="book&&draft&&current" :book="book" :draft="draft" :chapter="current" :index="no" :ai="ai" :layout="mode" :selection="selection" :dirty="dirty" :flush="flush" :editor="editor" @switch="choose(ai?'assist':'author')" @hide="toggle('right')" @apply="render" @policy="book=$event"/></div></aside></div>
<Modal v-if="modal" :title="titles[modal]" :wide="modal==='history'||modal==='automatic'" @close="close"><form v-if="['new','volume','rename'].includes(modal)" @submit.prevent="update" class="stack"><p v-if="modal==='new'&&pendingChapter&&!busy">上次建章结果尚未确认。再次点击创建会核对原请求。</p><label>{{modal==='volume'?'分卷标题':'章节标题'}}<input autofocus :disabled="busy||(modal==='new'&&!!pendingChapter)" v-model.trim="name" maxlength="200" required></label><label v-if="volumes.length&&modal!=='volume'">所属分卷<select :disabled="busy||(modal==='new'&&!!pendingChapter)" v-model="volume"><option value="">未分卷</option><option v-for="v in volumes" :key="v.id" :value="v.id">{{v.title}}</option></select></label><button class="primary" :disabled="busy||!name">{{modal==='rename'?'保存':'创建'}}</button></form>
<Automatic v-if="modal==='automatic'&&book" :book="book" @saved="value=>{book=value;close()}"/>
<div class="stack" v-if="modal==='final'"><p>将《{{current?.title}}》的当前正文定稿。之后仍可另存修订稿。定稿不会开始下一章。</p><p v-if="assistance?.waiting">正在提交自动检查…</p><p v-if="assistance?.warning">{{assistance.warning}}</p><button v-if="assistance?.review" class="outline" @click="assistance.openReview()">先查看自动检查</button><button class="primary" @click="version()" :disabled="busy||assistance?.waiting">确认定稿</button></div>
<div v-if="modal==='split'" class="stack"><select v-model="compare"><option value="">选择对读章节</option><option v-for="ch in chapters" :value="ch.id" :key="ch.id">{{ch.title}}</option></select><button class="primary" :disabled="!compare||busy" @click="finishSplit">分屏对读</button></div>
<div class="stack" v-if="modal==='layout'"><div class="presets"><button class="item" :class="{chosen:mode===k}" v-for="(label,k) in modes" :key="k" @click="choose(k)">{{label}}</button></div><label>目录宽度 · {{settings.left}} px<input type="range" min="210" max="360" v-model.number="settings.left"></label><label>助手宽度 · {{settings.right}} px<input type="range" min="300" max="480" v-model.number="settings.right"></label><label class="row"><input type="checkbox" v-model="reverse">目录停靠在右侧</label><small>桌面端可拖动分隔线调整宽度，或将书名和助手标签拖到另一侧互换位置。</small><div class="row between"><button type="button" @click="Object.assign(settings,defaults)">重置布局与稿纸</button><button class="primary" v-if="!user.shared" :disabled="busy" @click="saveLayout">保存当前布局</button><small v-else>共享设备不保存布局</small></div></div>
<div v-if="modal==='format'" class="stack"><label>主题<select v-model="theme"><option value="light">浅色</option><option value="warm">暖纸</option><option value="night">深色</option></select></label><label>字体<select v-model="font"><option value="var(--serif)">宋体</option><option value="sans-serif">黑体</option></select></label><label>字号 {{size}} px<input type="range" min="14" max="32" v-model.number="size"></label><label>行高 {{height}}<input type="range" min="1.4" max="2.8" step="0.02" v-model.number="height"></label><label>段间距 {{spacing}} px<input type="range" min="0" max="32" v-model.number="spacing"></label><label class="row"><input type="checkbox" v-model="indent">首行缩进</label><label class="row"><input type="checkbox" v-model="typewriter">打字机模式</label><small v-if="!layout.remember">个人偏好中已关闭记住作品布局。下次打开将使用个人默认稿纸。</small><button v-if="!user.shared" class="primary" :disabled="busy" @click="saveLayout">保存当前布局</button><section class="rule stack" v-if="!user.shared&&draft"><h3>离线写作</h3><small>将最近打开的 5 章、目录、大纲、人物和世界观保存在此浏览器。仅在私人设备上启用，同一标签页 12 小时内可断网刷新。退出后清除已缓存资料。</small><button class="outline" :disabled="busy" @click="cachePaper">{{cached?'更新离线资料':'准备离线写作'}}</button><p role="status" v-if="offlineMessage">{{offlineMessage}}</p></section></div>
<div class="grid side" v-if="modal==='history'"><div class="scroll"><button class="item" v-for="v in history" :key="v.id" :class="{chosen:v.id===old?.id}" @click="run(async()=>{old=await api(path+'/revisions/'+v.id)})">第 {{v.seq}} 版 · {{v.word_count}} 字<br>{{new Date(v.created_at).toLocaleString()}}</button></div><div class="stack" v-if="old"><div class="prose scroll">{{old.plain_text||'空白稿'}}</div><button class="primary" @click="version(true)" :disabled="busy||old.id===draft?.revision_id">恢复为新草稿</button></div><p v-else>选择历史版本以查看正文。</p></div>
<p class="error" v-if="error">{{error}}</p></Modal>
<Modal wide v-if="conflict" title="核对两份稿件" @close="()=>{}"><div class="stack"><p>本机和服务器上的内容不同，请核对后决定如何保留。</p><div class="grid"><div class="card"><h3>本机稿件</h3><div class="scroll prose">{{conflict.local.paragraphs.map(p=>p.text).join('\n')}}</div></div><div class="card"><h3>服务器稿件</h3><div class="scroll prose">{{conflict.remote.plain_text}}</div></div></div><div class="row wrap"><button @click="saveText('本机副本.txt',conflict.local.paragraphs.map(p=>p.text).join('\n'))"><Download/>下载本机稿</button><button @click="resolve('remote')">使用服务器稿</button><button @click="resolve('local')">本机稿另存为新版</button><button class="primary" @click="resolve('both')">保留两份并合并</button></div></div></Modal>
</main></template>
<style src="./desk.css"></style>
