<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {useRoute} from 'vue-router'
import {Lock,LockOpen,PenLine,Flag,Plus,BookOpen,MapPin,FileText} from '@lucide/vue'
import {api,branch,chapter,list,useAction,type Book,type Chapter,type S,type Draft} from '../../shared/http'
import {describeRule,hintActions,ordered,statuses} from './story'
import CharacterMemory from './CharacterMemory.vue'
import Planning from './Planning.vue'
import Storyboard from './Storyboard.vue'
import OutlineHistory from './OutlineHistory.vue'
import MemoryPolicy from './MemoryPolicy.vue'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{book:Book,tab:string,chapters:Chapter[],heading:string}>()
const b=branch(props.book),u=b+'/'+props.tab,base='/book/'+props.book.id+'/write/'
const {busy,error,run}=useAction(),modal=ref(''),chosen=ref(String(useRoute().query.entry||'')),editing=ref(''),title=ref(''),body=ref(''),parent=ref(''),worldId=ref(''),chapterId=ref(''),action=ref('plant'),view=ref('tree'),query=ref('')
const worlds=ref<S['WorldInfo'][]>([]),people=ref<S['EntityInfo'][]>([]),types=ref<S['EntityTypeInfo'][]>([]),outlines=ref<S['OutlineNodeInfo'][]>([]),proposals=ref<S['PlanningInfo'][]>([]),facts=ref<S['FactInfo'][]>([]),hints=ref<S['ForeshadowInfo'][]>([]),events=ref<S['PlotEventInfo'][]>([]),sources=ref<S['FactEvidence'][]>([])
const extra=ref<{name:string,value:string}[]>([]),rules=ref<{name:string,normal:string,scene:string,exception:string}[]>([]),source=ref<S['RevisionDetail']>(),paragraph=ref('')
const selected=ref<string[]>([])
const eligible=computed(()=>facts.value.filter(f=>f.batch_allowed))
const tree=computed(()=>ordered(outlines.value)),node=computed(()=>outlines.value.find(o=>o.id===chosen.value)||tree.value[0]?.node)
const filtered=computed(()=>worlds.value.filter(w=>(w.name+w.description).includes(query.value))),world=computed(()=>filtered.value.find(w=>w.id===chosen.value)||filtered.value[0])
const person=computed(()=>people.value.find(x=>x.id===chosen.value)||people.value[0]),activeHints=computed(()=>hints.value.filter(h=>!['resolved','abandoned'].includes(h.status)))
const label=(id:string|null)=>props.chapters.find(c=>c.id===id)?.title||'未关联'
const draftPath=(id:string)=>chapter(props.book,id)
async function load(){
 if(props.tab==='outlines')[outlines.value,proposals.value]=await Promise.all([list<S['OutlineNodeInfo']>(u),list<S['PlanningInfo']>(b+'/outline-proposals')])
 if(props.tab==='entities'||props.tab==='worlds')[worlds.value,people.value,types.value]=await Promise.all([list<S['WorldInfo']>(b+'/worlds'),list<S['EntityInfo']>(b+'/entities'),list<S['EntityTypeInfo']>(b+'/entity-types')])
 if(props.tab==='foreshadows')hints.value=await list(u)
 if(props.tab==='facts'||props.tab==='worlds'){facts.value=await list(b+'/facts');selected.value=[]}
}
onMounted(()=>run(load))
function addRule(){rules.value.push({name:'',normal:'',scene:'',exception:''})}
const editingVersion=ref<number>()
function edit(id=''){
 editingVersion.value=id?[...outlines.value,...people.value,...hints.value].find(row=>row.id===id)?.lock_version:undefined
 error.value='';editing.value=id;modal.value='form';title.value=body.value=parent.value=chapterId.value=paragraph.value='';worldId.value=worlds.value[0]?.id||'';source.value=undefined;extra.value=[];rules.value=[];addRule()
 if(!id)return
 if(props.tab==='entities'&&person.value){const x=person.value;title.value=x.name;worldId.value=x.world_id;body.value=String(x.attributes.人物小传||'');extra.value=Object.entries(x.attributes).filter(([key])=>key!=='人物小传').map(([name,v])=>({name,value:String(v)}))}
 if(props.tab==='outlines'&&node.value){const x=node.value;title.value=x.title;body.value=x.body;chapterId.value=x.chapter_id||'';parent.value=x.parent_id||''}
 const h=hints.value.find(v=>v.id===id);if(h){title.value=h.title;body.value=h.note||'';chapterId.value=h.planned_chapter_id||''}
}
async function finalRevision(){const url=draftPath(chapterId.value),d=await api<Draft>(url+'/draft');if(!d.final_id)throw Error('该章尚未定稿，请选择已定稿章节。');return d.final_id}
function getSource(){source.value=undefined;paragraph.value='';if(chapterId.value)run(async()=>{const rev=await finalRevision();source.value=await api(draftPath(chapterId.value)+'/revisions/'+rev)})}
async function savePerson(){
 const attrs:Record<string,string>={人物小传:body.value}
 for(const field of extra.value){if(!field.name||field.name in attrs)throw Error('请填写不重复的字段名。');attrs[field.name]=field.value}
 if(editing.value)return {name:title.value,attributes:attrs}
 if(!worldId.value){const row=await api<S['WorldInfo']>(b+'/worlds','POST',{name:props.book.title});worldId.value=row.id;worlds.value.push(row)}
 let type=types.value.find(t=>t.world_id===worldId.value&&t.name==='人物'&&!Object.keys(t.schema_json).length)
 if(!type){type=await api<S['EntityTypeInfo']>(b+'/entity-types','POST',{name:'人物',world_id:worldId.value,schema_json:{}});types.value.push(type)}
 return {world_id:worldId.value,type_id:type.id,name:title.value,attributes:attrs}
}
function save(){run(async()=>{
 let data:object
 if(props.tab==='entities')data=await savePerson()
 else if(props.tab==='worlds'){
 const fields:Record<string,unknown>={}
 for(const r of rules.value){if(!r.name&&!r.normal&&!r.scene&&!r.exception)continue
 if(!r.name||!r.normal||r.name in fields||!!r.scene!==!!r.exception)throw Error('请填写不重复的规则名和通常规则。例外场景与例外规则须同时填写。')
 fields[r.name]=r.scene?{default:r.normal,exceptions:{[r.scene]:r.exception}}:r.normal}
 data={name:title.value,description:body.value,rules:fields}
 }else if(props.tab==='facts'){
 const row=source.value?.content_json.find(p=>p.id===paragraph.value)
 if(chapterId.value&&!row?.text)throw Error('请选择一段定稿原文。')
 data={body:title.value+'\n'+body.value,kind:'general',source:row?{chapter_id:chapterId.value,revision_id:source.value!.id,paragraph_id:row.id,quote:row.text}:undefined}
 }else if(props.tab==='foreshadows')data={title:title.value,note:body.value,planned_chapter_id:chapterId.value||null}
 else data={title:title.value,body:body.value,parent_id:parent.value||null,chapter_id:chapterId.value||null,position:editing.value?node.value?.position:outlines.value.length+1}
 const row=await api<{id:string}>(u+(editing.value?'/'+editing.value:''),editing.value?'PATCH':'POST',editing.value?{...data,lock_version:editingVersion.value}:data)
 chosen.value=row.id;query.value='';modal.value='';await load()
})}
function lock(row:{id:string,locked:boolean,lock_version:number}){run(async()=>{await api(u+'/'+row.id,'PATCH',{locked:!row.locked,lock_version:row.lock_version});await load()})}
function progress(id:string){run(async()=>{events.value=await list(u+'/'+id+'/events');chosen.value=id;action.value='plant';chapterId.value=body.value='';modal.value='progress'})}
function record(){run(async()=>{const revision_id=await finalRevision();await api(u+'/'+chosen.value+'/events','POST',{revision_id,chapter_id:chapterId.value,action:action.value,note:body.value});modal.value='';await load()})}
function evidence(id:string){run(async()=>{sources.value=await list(u+'/'+id+'/sources');modal.value='sources'})}
function decision(id:string,status:string){if(status==='revoked'&&!confirm('撤回后，依赖此记忆的结果将失效。确认撤回？'))return;run(async()=>{await api(u+'/decisions','POST',{fact_id:id,status,lock_version:facts.value.find(f=>f.id===id)?.lock_version});await load()})}
function batch(status:'accepted'|'rejected'){
 const items=eligible.value.filter(f=>selected.value.includes(f.id)).map(f=>({fact_id:f.id,lock_version:f.lock_version}))
 if(!items.length||!confirm('确认'+(status==='accepted'?'采纳':'拒绝')+'选中的 '+items.length+' 条普通记忆？'))return
 run(async()=>{await api(u+'/batch-decisions','POST',{items,status});await load()})
}
</script>
<template>
<header class="row between"><h1>{{heading}}</h1><button class="primary" @click="edit()" :disabled="busy"><Plus/>新增</button></header>
<p v-if="error&&!modal" role="alert" class="error">{{error}}</p>
<template v-if="tab==='outlines'">
<div class="tabs"><button :class="{active:view==='tree'}" @click="view='tree'">树形大纲</button><button :class="{active:view==='cards'}" @click="view='cards'">剧情卡片</button><button :class="{active:view==='lines'}" @click="view='lines'">剧情线</button><button v-if="view==='tree'" :disabled="busy" @click="run(load)" class="right">刷新提案</button></div>
<section class="stack" v-show="view==='tree'"><Planning :book="book" :items="proposals" :chapters="chapters" :outlines="outlines" :loading="busy" @changed="run(load)"/></section>
<Storyboard v-if="view!=='tree'" :view="view" :url="b+'/plotlines'" :outlines="outlines" :chapters="chapters" :base="base" @open="id=>{chosen=id;view='tree'}"/>
<p v-else-if="!node&&!busy">还没有大纲，可以从一张剧情卡开始。</p>
<div v-else-if="node" class="grid side"><section class="card"><button v-for="row in tree" :key="row.node.id" class="item" :style="{paddingLeft:12+Math.min(5,row.depth)*16+'px'}" :class="{chosen:node.id===row.node.id}" @click="chosen=row.node.id"><FileText/>{{row.node.title}}<Lock v-if="row.node.locked"/></button></section>
<article class="card stack"><div class="landscape stack"><small>第 {{node.revision_no}} 版</small><h2>{{node.title}}</h2></div><RouterLink v-if="node.chapter_id" :to="base+node.chapter_id"><BookOpen/>{{label(node.chapter_id)}}</RouterLink><div class="prose">{{node.body}}</div><div class="row wrap"><OutlineHistory :key="node.id+':'+node.lock_version" :node="node" :url="u" @changed="run(load)"/><button @click="lock(node)">{{node.locked?'解除锁定':'锁定大纲'}}</button><button v-if="!node.locked" class="right primary" @click="edit(node.id)"><PenLine/>编辑细纲</button></div></article></div></template>
<template v-if="tab==='entities'"><div class="grid side"><section class="card"><button v-for="e in people" :key="e.id" class="item" :class="{chosen:e.id===person?.id}" @click="chosen=e.id"><span class="spot">{{e.name.slice(0,1)}}</span>{{e.name}}<Lock v-if="e.locked"/></button><p v-if="!people.length&&!busy">还没有人物档案。</p></section>
<article class="card stack" v-if="person"><div class="row wrap"><div class="portrait" :style="{backgroundPosition:(people.indexOf(person)%2)*100+'% '+(people.indexOf(person)%4>=2?100:0)+'%'}"></div><div><small>{{worlds.find(w=>w.id===person?.world_id)?.name}}</small><h1>{{person.name}}</h1></div></div><div class="row wrap"><button @click="lock(person)" :disabled="busy"><LockOpen v-if="person.locked"/><Lock v-else/>{{person.locked?'解除锁定':'锁定人物'}}</button><button class="outline right" v-if="!person.locked&&types.some(t=>t.id===person?.type_id&&!Object.keys(t.schema_json).length)" @click="edit(person.id)"><PenLine/>编辑人物</button></div><CharacterMemory :key="person.id" :book="book" :person="person" :chapters="chapters"><div v-for="(v,k) in person.attributes" :key="k" class="rule"><h3>{{k}}</h3><p class="prose">{{v}}</p></div></CharacterMemory></article></div></template>
<template v-if="tab==='worlds'"><div class="grid side"><div class="card stack"><h3>全部设定</h3><input type="search" v-model.trim="query" placeholder="搜索世界设定"><button class="item" v-for="w in filtered" :key="w.id" :class="{chosen:world?.id===w.id}" @click="chosen=w.id"><MapPin/>{{w.name}}</button><p v-if="!filtered.length&&!busy">{{query?'没有匹配的设定':'新增世界，记录生效规则和例外场景。'}}</p></div>
<article class="card stack" v-if="world"><div class="landscape stack"><h2>{{world.name}}</h2></div><p class="prose">{{world.description}}</p><div class="row wrap rule"><small>相关人物</small><span class="badge" v-for="e in people.filter(v=>v.world_id===world?.id)" :key="e.id">{{e.name}}</span></div>
<section class="rule stack" v-for="(r,k) in world.rules" :key="k"><h3>{{k}}</h3><p class="prose">{{describeRule(r).normal}}</p><div class="panel row" v-for="(v,scene) in describeRule(r).exceptions" :key="scene"><strong>{{scene}}</strong><span>{{v}}</span></div></section></article></div>
<article v-for="f in facts.filter(v=>v.kind==='world')" :key="f.id" class="panel prose">{{f.body}}</article></template>
<template v-if="tab==='foreshadows'"><div class="row wrap"><p>待回收 {{activeHints.length}} 条</p><p>已回收 {{hints.filter(h=>h.status==='resolved').length}} 条</p></div><div class="card stack"><div class="row wrap rule" v-for="h in hints" :key="h.id"><Flag/><div class="hint"><h3>{{h.title}}</h3><p>{{h.note}}</p></div><span class="badge">{{statuses[h.status]}}</span><small>预计回收 · {{label(h.planned_chapter_id)}}</small><button @click="edit(h.id)">编辑</button><button class="outline" @click="progress(h.id)">更新进展</button></div><p v-if="!hints.length&&!busy">还没有记录伏笔。</p></div></template>
<template v-if="tab==='facts'"><MemoryPolicy :book="book" @saved="run(load)"/>
<div v-if="eligible.length" class="row wrap panel"><button :disabled="busy" @click="selected=selected.length?[]:eligible.slice(0,100).map(f=>f.id)">{{selected.length?'清空选择':'选中普通候选'}}</button><small>已选 {{selected.length}} 条 · 每批最多 100 条</small><button class="outline tiny right" :disabled="busy||!selected.length" @click="batch('rejected')">批量拒绝</button><button class="primary tiny" :disabled="busy||!selected.length" @click="batch('accepted')">批量采纳</button></div>
<p v-if="!busy&&!facts.length">还没有记忆。你可以手动新增，或在旧稿分析中选择要分析的章节。</p><article class="card stack" v-for="f in facts" :key="f.id"><div class="row wrap"><input type="checkbox" v-if="f.batch_allowed" :aria-label="'选择记忆 '+f.body" :disabled="busy||(selected.length>=100&&!selected.includes(f.id))" v-model="selected" :value="f.id"><small>{{f.origin==='manual'?'作者手记':'分析记录'}} · {{statuses[f.status]||'未生效'}}</small><small v-if="f.status==='pending'&&!f.batch_allowed" class="badge">逐条审核</small><button class="right" @click="evidence(f.id)">查看依据</button></div><p class="prose">{{f.body}}</p><div class="row wrap" v-if="f.status==='pending'"><button class="primary" @click="decision(f.id,'accepted')">采纳</button><button @click="decision(f.id,'rejected')">拒绝</button></div><button v-else-if="f.status==='accepted'" class="right danger" @click="decision(f.id,'revoked')">撤回</button></article></template>
<Modal v-if="modal==='form'" :title="(editing?'编辑':'新增')+' · '+heading" @close="!busy&&(modal='')"><form class="stack" @submit.prevent="save"><label>名称<input v-model.trim="title" required maxlength="200"></label>
<template v-if="tab==='entities'"><label v-if="worlds.length">所属世界<select v-model="worldId" :disabled="!!editing"><option v-for="w in worlds" :key="w.id" :value="w.id">{{w.name}}</option></select></label><p v-else>将以书名创建首个人物所在的世界。</p><div v-for="(field,i) in extra" :key="i" class="row"><input placeholder="字段名" aria-label="字段名" v-model.trim="field.name" required><input placeholder="字段值" aria-label="字段值" v-model.trim="field.value" required><button type="button" @click="extra.splice(i,1)">移除</button></div><button type="button" @click="extra.push({name:'',value:''})"><Plus/>添加字段</button></template>
<template v-if="tab==='worlds'"><section class="panel stack" v-for="(r,i) in rules" :key="i"><label>规则名称<input v-model.trim="r.name"></label><label>通常规则<input v-model.trim="r.normal"></label><div class="grid"><label>例外场景<input v-model.trim="r.scene"></label><label>例外规则<input v-model.trim="r.exception"></label></div><button v-if="rules.length>1" type="button" @click="rules.splice(i,1)">移除规则</button></section><button type="button" @click="addRule"><Plus/>添加规则</button></template>
<label v-if="tab==='outlines'">上级节点<select v-model="parent"><option value="">无</option><option v-for="o in outlines.filter(o=>o.id!==editing)" :key="o.id" :value="o.id">{{o.title}}</option></select></label>
<label v-if="['outlines','foreshadows','facts'].includes(tab)">{{tab==='facts'?'依据章节':tab==='outlines'?'关联章节':'计划回收章节'}}<select v-model="chapterId" :disabled="busy" @change="tab==='facts'&&getSource()"><option value="">未关联</option><option v-for="c in chapters" :key="c.id" :value="c.id">{{c.title}}</option></select></label>
<label v-if="source">选取原文<select v-model="paragraph" required><option value="">选择一段定稿原文</option><option v-for="r in source.content_json.filter(p=>p.text?.trim())" :key="r.id" :value="r.id">{{r.text}}</option></select></label>
<label>内容<textarea required v-model.trim="body" rows="4"/></label><p class="error" v-if="error">{{error}}</p><button class="primary" :disabled="busy||!title||!body">保存</button></form></Modal>
<Modal v-if="modal==='progress'" title="更新伏笔进展" @close="!busy&&(modal='')"><form class="stack" @submit.prevent="record"><p v-for="e in events" :key="e.id">{{hintActions[e.action]}} · {{label(e.chapter_id)}}{{e.current?'':' · 依据已变化'}}　{{e.note}}</p><label>依据章节<select v-model="chapterId" required><option value="">选择定稿章</option><option v-for="c in chapters" :key="c.id" :value="c.id">{{c.title}}</option></select></label><label>事件<select v-model="action"><option v-for="(name,k) in hintActions" :key="k" :value="k">{{name}}</option></select></label><label>备注<textarea v-model="body"/></label><p class="error" v-if="error">{{error}}</p><button class="primary" :disabled="busy">记录事件</button></form></Modal>
<Modal v-if="modal==='sources'" title="原文依据" @close="modal=''"> <p v-if="!sources.length">这则手记没有关联原文。</p><article class="stack" v-for="s in sources" :key="s.id"><RouterLink :to="base+s.chapter_id">{{label(s.chapter_id)}} · 打开当前章</RouterLink><p class="prose">{{s.quote}}</p></article></Modal>
</template>
<style scoped>.portrait{width:132px;aspect-ratio:1;border-radius:22px;background:url('../../assets/people.png') 0 0/200% 200%}.landscape{min-height:148px;justify-content:center;border-radius:16px;padding:20px 26px}.landscape h2{max-width:64%;font-size:28px}.landscape small{color:var(--ink)}.hint{flex:1;min-width:130px}.hint h3{font-size:17px}.card .rule{padding-top:16px}button.card{align-items:flex-start}.card .item{overflow-wrap:anywhere}</style>
