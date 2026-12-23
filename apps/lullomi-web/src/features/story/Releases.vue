<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {ArrowLeft,ArrowDown,ArrowUp,BookOpen,Check,Copy,ListOrdered,Plus,X,PenLine} from '@lucide/vue'
import {api,branch,chapter,list,project,useAction,type Book,type Chapter,type S} from '../../shared/http'
import Cover from '../../shared/Cover.vue'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{book:Book,chapters:Chapter[]}>()
const emit=defineEmits<{refresh:[]}>()
const b=branch(props.book),p=project(props.book),url=b+'/release-queue'
const {busy,error,run}=useAction(),queue=ref<S['ReleaseQueue']>(),records=ref<S['ReleaseHistory'][]>([])
const target=ref<number|null>(null),goal=ref<number|''>(''),editing=ref(false),slots=ref<(string|null)[]>([])
const preview=ref<S['ReleasePreview']>(),revision=ref<S['RevisionDetail']>(),registering=ref(false),dialog=ref(false)
const info=ref(''),channel=ref(''),note=ref(''),time=ref(''),now=()=>{const d=new Date();return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)}
const chapters=computed(()=>new Map(props.chapters.map(row=>[row.id,row.title])))
const finished=computed(()=>new Set(queue.value?.finalized_ids)),published=computed(()=>new Map(records.value.map(r=>[r.chapter_id,r])))
const continuous=computed(()=>new Set(queue.value?.continuous_chapters))
const next=computed(()=>queue.value?.next_chapter_id)
const blocker=computed(()=>queue.value?.chapter_ids.findIndex(id=>!id||(!published.value.has(id)&&!finished.value.has(id)))??-1)
const title=(id?:string|null)=>id?chapters.value.get(id)||'目录已更新':'缺章'
const write=(id:string)=>'/book/'+props.book.id+'/write/'+id
const status=(id:string)=>published.value.has(id)?'已发布':!finished.value.has(id)?'待定稿':continuous.value.has(id)?'连续可发':'缺口之后'
const reader=computed(()=>preview.value?.plain_text||'')
const showTarget=computed(()=>target.value!=null)
async function load(){
 const [stats,history]=await Promise.all([api<S['WritingStatistics']>(p+'/statistics'),list<S['ReleaseHistory']>(b+'/releases')])
 queue.value=stats.release;records.value=history
 target.value=stats.goals.find(g=>g.period==='daily'&&g.metric==='chapters')?.target??null
 goal.value=target.value??'';editing.value=false
}
onMounted(()=>run(load))
function saveGoal(){run(async()=>{await api(p+'/goals','PUT',{period:'daily',metric:'chapters',target:goal.value||null});await load();dialog.value=false})}
function edit(){slots.value=queue.value!.chapter_ids.slice();editing.value=true;info.value=''}
function move(index:number,step:number){const rows=slots.value;rows.splice(index+step,0,rows.splice(index,1)[0]??null)}
function reorder(){run(async()=>{queue.value=await api(url,'PUT',{chapter_ids:slots.value},queue.value!.etag);editing.value=false;info.value='已更新发布顺序'})}
function read(id:string){run(async()=>{
 const c=chapter(props.book,id),record=published.value.get(id)
 const data=record?{chapter_id:id,revision_id:record.revision_id,previous_tail:null,plain_text:''}:await api<S['ReleasePreview']>(c+'/releases/preview','POST',{})
 revision.value=await api(c+'/revisions/'+data.revision_id)
 preview.value={...data,plain_text:record?revision.value!.plain_text:data.plain_text};info.value='';registering.value=false;time.value=now();note.value='';channel.value='';window.scrollTo(0,0)
})}
function back(){preview.value=undefined;info.value=error.value='';registering.value=false}
function copy(){run(async()=>{if(!navigator.clipboard)throw Error('浏览器未允许剪贴板访问，请选中正文复制。');await navigator.clipboard.writeText(reader.value);info.value='已复制本章纯正文'})}
function register(){run(async()=>{
 const item=preview.value!;const date=new Date(time.value)
 if(!channel.value.trim()||!Number.isFinite(date.getTime())||date.getTime()>Date.now())throw Error('请填写渠道和实际发布时间。')
 await api(chapter(props.book,item.chapter_id)+'/releases','POST',{revision_id:item.revision_id,channel:channel.value,published_at:date.toISOString(),note:note.value})
 back();info.value='已登记《'+title(item.chapter_id)+'》';await load()
})}
</script>
<template>
<p class="error" v-if="error&&!dialog" role="alert">{{error}} <button @click="emit('refresh')">重新读取</button></p><p v-if="info" role="status">{{info}}</p>
<template v-if="queue&&!preview">
<header class="row between wrap"><div><h1>正文发布队列</h1><p>{{book.title}}　{{showTarget?'日更 '+target+' 章':'未设日更目标'}}　已发布 {{published.size}} 章</p></div>
<div v-if="!editing" class="row wrap"><button class="outline" @click="edit" :disabled="!chapters.size||busy"><ListOrdered/>调整顺序</button><button class="primary" v-if="next&&finished.has(next)" @click="read(next)" :disabled="busy"><BookOpen/>读者预览</button></div>
<div v-else class="row wrap"><button @click="editing=false" :disabled="busy">取消</button><button class="outline" @click="slots.push(null)"><Plus/>预留缺章</button><button class="primary" @click="reorder" :disabled="busy">保存顺序</button></div></header>
<div class="metrics" v-if="!editing">
<div><small>下一章应发</small><h2>{{next?title(next):blocker>=0?'缺章':'暂无'}}</h2></div>
<div><small>总库存</small><h2>{{queue.inventory}} 章</h2><small v-if="showTarget">库存折算 {{queue.inventory_days}} 天</small></div>
<div><small>连续可发</small><h2>{{continuous.size}} 章</h2></div>
<div v-if="showTarget"><small>可连续更新</small><h2>{{queue.continuous_days}} 天</h2></div></div>
<div :class="{grid:!editing,folio:!editing}"><section class="card stack"><h2>正文顺序</h2><p v-if="!chapters.size">尚无章节</p>
<div class="lines"><div v-for="(id,i) in editing?slots:queue.chapter_ids" :key="id||'slot-'+i" class="line row" :class="{gap:i===blocker&&!editing}">
<span class="number">{{String(i+1).padStart(2,'0')}}</span><div class="caption"><strong>{{title(id)}}</strong><p v-if="id"><small>{{status(id)}}{{!editing&&i===blocker?' · 首个缺口':''}}</small></p></div>
<div v-if="editing" class="right"><button v-if="!id" title="移除空位" @click="slots.splice(i,1)"><X/></button><button :disabled="!i" :title="'上移'+title(id)" @click="move(i,-1)"><ArrowUp/></button><button :disabled="i===slots.length-1" :title="'下移'+title(id)" @click="move(i,1)"><ArrowDown/></button></div>
<template v-else-if="id"><button class="right" v-if="published.has(id)||finished.has(id)" :disabled="busy" @click="read(id)"><BookOpen/>{{published.has(id)?'已发版本':'预览并复制'}}</button><RouterLink v-else class="right" :to="write(id)"><PenLine/>继续写</RouterLink></template></div></div></section>
<section v-if="!editing" class="card stack plan"><div class="row between"><h2>下一章</h2><small>手动登记</small></div>
<div class="row" v-if="next"><Cover :title="book.title" :cover-id="book.cover_id" style="width:78px;flex:none"/><h3>{{title(next)}}</h3></div>
<p v-if="blocker>=0" class="gap">第 {{blocker+1}} 个位置{{queue.blocked_reason==='missing_chapter'?'缺章':'尚未定稿'}}，跳发后面的章节仍会保留这个缺口。</p>
<p v-else-if="!next">{{chapters.size?'当前队列已全部登记。':'定稿后可在此核对发布顺序。'}}</p>
<div class="row between wrap"><button @click="goal=target??'';dialog=true">修改日更目标</button><button class="primary" v-if="next&&finished.has(next)" @click="read(next)" :disabled="busy">连读上章结尾</button><RouterLink v-else-if="next" class="outline" :to="write(next)">回到写作台</RouterLink></div></section></div>
<details v-if="records.length&&!editing"><summary>发布记录 · {{records.length}}</summary><div class="rule row wrap" v-for="row in records" :key="row.id"><strong>{{title(row.chapter_id)}}</strong><p>{{row.channel}} · {{new Date(row.published_at).toLocaleString()}}</p><small>{{row.note}}</small><button class="right" @click="read(row.chapter_id)">核对已发原文</button></div></details>
</template>
<template v-else-if="preview&&revision">
<header class="row wrap between"><button @click="registering?registering=false:back()" :disabled="busy"><ArrowLeft/>{{registering?'读者预览':'发布队列'}}</button>
<h1 v-if="registering">登记已发布</h1><div v-else class="row wrap"><button class="outline" @click="copy"><Copy/>复制本章纯正文</button><button class="primary" v-if="!published.has(preview.chapter_id)" @click="registering=true;time=now()"><Check/>登记已发布</button></div></header>
<div :class="registering?'grid folio':'single reading'"><article class="card stack reader">
<div v-if="preview.previous_tail&&!registering" class="tail"><small>上章结尾 · 已发布版本</small><blockquote class="prose">{{preview.previous_tail}}</blockquote></div>
<small>{{book.title}} · {{published.has(preview.chapter_id)?'已发版本':'定稿'}} R{{revision.seq}} · {{revision.word_count}} 字</small>
<h2>{{title(preview.chapter_id)}}</h2><div class="prose copy" :class="{short:registering}">{{reader}}</div></article>
<form v-if="registering" class="card plan stack" @submit.prevent="register"><h2>发布信息</h2><label>平台或渠道<input v-model.trim="channel" required maxlength="200"/></label><label>实际发布版本<input readonly :value="'R'+revision.seq+'　'+title(preview.chapter_id)"/></label>
<label>发布时间 · 本机时区<input type="datetime-local" required v-model="time"/></label><label>备注<textarea rows="3" v-model.trim="note"/></label>
<p v-if="preview.chapter_id!==next" class="gap">这是跳章登记，前面的未发布位置会保留。</p><small>仅登记已经发布的版本，不向平台投稿。</small>
<button class="primary" :disabled="busy||!channel">保存发布记录</button></form></div></template>
<Modal v-if="dialog" title="日更目标" @close="dialog=false"><form class="stack" @submit.prevent="saveGoal"><p class="error" v-if="error">{{error}}</p><label>每天发布几章<input v-model.number="goal" type="number" placeholder="不设目标" min="1" max="2147483647" step="1"/></label><div class="row between"><button type="button" @click="goal=''">清空目标</button><button :disabled="busy" class="primary">保存目标</button></div></form></Modal>
</template>
<style scoped>
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));padding:22px 0;border-block:1px solid var(--line);row-gap:18px}.metrics>div{border-left:1px solid var(--line);padding-inline:26px;min-width:0}.metrics>div:first-child{padding-left:0;border-left:0}.metrics h2{margin:5px 0;font-size:28px}.folio{grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);align-items:start}.lines{max-height:59vh;overflow:auto}.line{padding:14px 8px;border-bottom:1px solid var(--line)}.number{font:24px var(--serif);color:var(--primary)}.caption{min-width:0}.right{flex:none}.gap{color:#854623;background:#f4e4d2;border-radius:14px;padding:14px}.plan{background:#e3e8da;padding:30px;gap:26px}.reading{width:min(850px,100%);max-width:none}.reader{padding:36px 9%;background:var(--paper);text-align:center}.copy{font:19px/2.15 var(--serif);color:#25382f;text-align:left;white-space:pre-wrap;overflow-wrap:anywhere}.short{max-height:49vh;overflow:auto}.tail{text-align:left;border-bottom:1px dashed #c59d76}.tail blockquote{border-left:2px solid var(--primary);padding-left:15px;margin:14px 0 24px}
@media(max-width:820px){.folio{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr}.metrics>div{padding-inline:12px}.metrics>div:nth-child(odd){padding:0;border:0}.metrics h2{font-size:21px}.reader,.plan{padding:20px}.line{gap:8px}.line .right{font-size:13px}.copy{font-size:17px}}
</style>
