<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {PanelRightClose,MapPin} from '@lucide/vue'
import {api,list,useAction,type S,type Draft} from '../../shared/http'
import {anchorFor,paragraphs,position} from './document'
import Modal from '../../shared/Modal.vue'
import type {Editor} from '@tiptap/vue-3'
const props=defineProps<{path:string,draft:Draft,editor:Editor,dirty:boolean,selection?:[number,number],flush:()=>Promise<boolean>}>()
const emit=defineEmits<{close:[],locate:[]}>()
type Mark=S['AnnotationInfo']
const kinds={comment:'批注',bookmark:'书签',lock:'保护'}
const kind=ref<keyof typeof kinds>('comment'),body=ref(''),marks=ref<Mark[]>([]),locks=ref<S['ProtectedText'][]>([])
const original=ref<{seq:number,before:string,text:string,after:string}>(),{error,run,busy}=useAction()
const label=computed(()=>kinds[kind.value])
const selected=computed(()=>props.selection&&anchorFor(paragraphs(props.editor.getJSON()),props.selection))
const rows=computed(()=>marks.value.filter(m=>m.kind===kind.value))
let loadId=0
async function refresh(){
 const id=++loadId
 const [data,protectedRows]=await Promise.all([list<Mark>(props.path+'/annotations'),list<S['ProtectedText']>(props.path+'/protected-ranges')])
 if(loadId!==id)return
 marks.value=data;locks.value=protectedRows
}
watch(()=>props.draft.revision_id,()=>refresh().catch(e=>error.value=e.message),{immediate:true})
watch(kind,()=>{body.value='';error.value=''})
function locate(anchor:unknown){
 if(!anchor||props.dirty)return
 const a=anchor as {paragraph_id:string,range_start:number,range_end:number}
 const fromRows=paragraphs(props.editor.getJSON());let start=0
 for(const [i,row] of fromRows.entries()){
  const chars=Array.from(row.text)
  if(row.id===a.paragraph_id&&a.range_end<=chars.length)return {index:i+1,text:chars.slice(a.range_start,a.range_end).join(''),from:position(fromRows,start+a.range_start),to:position(fromRows,start+a.range_end)}
  start+=chars.length+1
 }
}
function target(m:Mark){return m.status==='located'&&m.current_revision_id===props.draft.revision_id?locate(m.current_anchor):undefined}
function jump(range?:ReturnType<typeof locate>){if(range){emit('locate');props.editor.chain().focus().setTextSelection({from:range.from,to:range.to}).scrollIntoView().run()}}
function save(mark?:Mark){run(async()=>{
 if(!await props.flush()||!selected.value)throw Error('请同步稿件并选取同一段内的文字。')
 const data={...selected.value,revision_id:props.draft.revision_id}
 if(kind.value==='lock')await api(props.path+'/protected-ranges','POST',{...data,reason:body.value},props.draft.etag)
 else if(mark)await api(props.path+'/annotations/'+mark.id,'PATCH',data)
 else await api(props.path+'/annotations','POST',{...data,kind:kind.value,body:body.value})
 if(!mark)body.value='';await refresh()
})}
function remove(id:string){if(!confirm('确定移除此处'+label.value+'？'))return
 run(async()=>{const lock=kind.value==='lock';await api(props.path+(lock?'/protected-ranges/':'/annotations/')+id,'DELETE',undefined,lock?props.draft.etag:undefined);await refresh()})}
function inspect(m:Mark){run(async()=>{
 const v=await api<S['RevisionDetail']>(props.path+'/revisions/'+m.revision_id)
 const chars=Array.from(v.content_json.find(x=>x.id===m.paragraph_id)?.text||'')
 original.value={seq:v.seq,before:chars.slice(0,m.range_start).join(''),text:chars.slice(m.range_start,m.range_end).join(''),after:chars.slice(m.range_end).join('')}
})}
</script>
<template>
 <div class="tabs"><button v-for="(name,k) in kinds" :class="{active:kind===k}" :key="k" @click="kind=k">{{name}} {{k==='lock'?locks.length:marks.filter(m=>m.kind===k).length}}</button><button class="right" title="返回助手" @click="emit('close')"><PanelRightClose/></button></div>
 <section class="stack flexScroll annotations">
 <p v-if="!rows.length&&kind!=='lock'">本章暂无{{label}}。</p>
 <template v-if="kind==='lock'"><p>保护范围内的文字不能被改写。拆分、合并和批量替换会跳过或阻止涉及保护的章节。</p>
 <article v-for="l in locks" :key="l.id" class="card stack"><blockquote>{{locate(l)?.text}}</blockquote>{{l.reason}}<div class="row between"><button :disabled="!locate(l)" @click="jump(locate(l))">定位原文</button><button @click="remove(l.id)" :disabled="busy">解除保护</button></div></article></template>
 <article v-for="m in rows" :key="m.id" class="card stack">
  <div class="row between"><span class="badge" v-if="target(m)">第 {{target(m)?.index}} 段</span><small v-else class="row"><MapPin/>{{dirty?'待同步':'待定位'}}</small><button @click="remove(m.id)" :disabled="busy">移除{{label}}</button></div>
  <blockquote v-if="target(m)">{{target(m)?.text}}</blockquote><strong>{{m.body}}</strong>
  <div class="row between"><button @click="inspect(m)" :disabled="busy">回看原文</button><button v-if="target(m)" @click="jump(target(m))">定位原文</button><button v-else :disabled="busy||!selected" @click="save(m)">绑定到选区</button></div>
 </article></section>
 <p class="error" v-if="error" role="alert">{{error}}</p>
 <form class="stack" @submit.prevent="save()"><small>{{selected?'已选中 '+(selected.range_end-selected.range_start)+' 字':'在正文的同一段内选取文字'}}</small><textarea v-model.trim="body" rows="3" :aria-label="label+'内容'" :placeholder="kind==='comment'?'写下批注…':label+'说明（选填）'"/><button class="primary right" :disabled="!selected||busy||(kind==='comment'&&!body)">添加{{label}}</button></form>
 <Modal v-if="original" :title="'初始引文 · 第 '+original.seq+' 版'" @close="original=undefined"><p class="prose">{{original.before}}<mark>{{original.text}}</mark>{{original.after}}</p></Modal>
</template>
<style scoped>.annotations .card{padding:16px;gap:10px}.annotations blockquote{font:16px/1.85 var(--serif);margin:5px 0;border-left:2px solid #9aaa87;padding-left:12px;overflow-wrap:anywhere}.annotations{min-height:10em}.annotations button{font-size:13px}form{gap:9px}</style>
