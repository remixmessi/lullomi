<script setup lang="ts">
import {ref,computed,onMounted,onBeforeUnmount,watch,nextTick} from 'vue'
import {useRoute} from 'vue-router'
import {Feather,PanelRightClose,Sparkles,ArrowUpRight,PenLine,ShieldCheck} from '@lucide/vue'
import type {Editor} from '@tiptap/vue-3'
import {api,list,branch,chapter as url,project,profiles,useAction,taskLabels,type S,type Draft,type Chapter} from '../../shared/http'
import {session} from '../../shared/session'
import {follow} from '../../shared/events'
import {stepsOf,labels,writerCount} from './workflow'
import Trace from './Trace.vue'
import RetryReview from './RetryReview.vue'
import {checkRetry,reviewRetry,type RetrySnapshot} from './retry'
import RunOptions from './RunOptions.vue'
import {origins} from './agentManagement'
import {toolLabel,sources,type Source} from './permissions'
import References from './References.vue'
import ReviewItem from './ReviewItem.vue'
import Compare from './Compare.vue'
import type {Mode} from '../writing/layout'
import {offset,position,paragraphs} from '../writing/document'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{book:S['BookSettings'],draft:Draft,chapter:Chapter,index:number,ai:boolean,layout:Mode,selection?:[number,number],dirty:boolean,flush:()=>Promise<boolean>,editor?:Editor}>()
type PreviewInput={instruction:string,asset_ids:string[],viewpoint_id?:string,candidate_profile_ids?:string[],fallback_profile_id?:string,[key:string]:unknown}
const emit=defineEmits<{hide:[],switch:[],apply:[Draft],policy:[S['BookSettings']]}>()
const tab=ref('write'),models=ref<Awaited<ReturnType<typeof profiles>>>([]),prompt=ref(''),preview=ref<S['ContextPreview']>(),task=ref<S['TaskDetail']>(),count=ref(1),workflows=ref<S['WorkflowDetail'][]>([]),workflow=ref(''),outlines=ref<S['OutlineNodeInfo'][]>([]),checks=ref<string[]>([]),selected=ref(['基础校对']),issues=ref<S['ReviewInfo'][]>([]),input=ref<PreviewInput>(),proof=ref<S['Proofreading']>(),{busy,error,run}=useAction()
const b=branch(props.book),c=url(props.book,props.chapter.id),route=useRoute(),active=computed(()=>task.value&&['running','queued'].includes(task.value.status)),review=computed(()=>tab.value==='review')
const user=session(),accountAllowed=computed(()=>user.me?.preferences.external_allowed!==false)
const writerModel=ref(''),reviewModel=ref('')
const model=computed({get:()=>review.value?reviewModel.value:writerModel.value,set:(value:string)=>{if(review.value)reviewModel.value=value;else writerModel.value=value}})
function initialModel(bound:string|null){
 const id=bound||props.book.auto_trigger.model_profile_id
 return models.value.find(p=>p.id===id)?.id||(bound?'':models.value[0]?.id||'')
}
const passage=ref<{anchor:S['ReferencePassage'],title:string,text:string}>()
const refs=ref<{asset_ids:string[],asset_query?:string,reference_chapter_ids:string[],fact_ids:string[],world_ids:string[],scene:string,style_profile_id?:string,viewpoint_id?:string}>({asset_ids:[],reference_chapter_ids:[],fact_ids:[],world_ids:[],scene:''})
const included=computed(()=>{const r=refs.value;return Number(!!passage.value)+r.asset_ids.length+r.reference_chapter_ids.length+r.world_ids.length+r.fact_ids.length+Number(!!r.style_profile_id)})
const options=ref<InstanceType<typeof RunOptions>>(),agents=ref<S['AgentVersionDetail'][]>([])
const selectedFlow=computed(()=>workflows.value.find(w=>w.id===workflow.value))
const flow=computed(()=>workflows.value.find(w=>w.id===task.value?.flow_version_id))
const nodes=computed(()=>stepsOf(flow.value?.definition)),gate=computed(()=>nodes.value.find(n=>n.id===task.value?.waiting))
const editable=computed(()=>gate.value?.type==='author_confirm'&&Object.keys(gate.value.inputs||{}).length===1&&!!gate.value.inputs?.text&&typeof task.value?.outputs[gate.value.inputs.text]==='string')
const approval=ref(''),trace=ref<S['TraceEntry'][]|null>(null),control=ref('')
const retry=ref<RetrySnapshot>()
const captured=ref<S['TaskDetail']>()
function inspect(){run(async()=>{const snapshot=task.value!;const rows=await list<S['TraceEntry']>(b+'/tasks/'+snapshot.id+'/trace');if(task.value?.id===snapshot.id){captured.value=snapshot;trace.value=rows}})}
const actions:Record<string,string>={pause:'暂停',cancel:'取消任务',retry_node:'重试节点',resume:'继续',confirm:'确认继续'}
const comparing=ref(false),liveText=ref(''),pending=computed(()=>task.value?.candidates.filter(x=>x.status==='pending'&&x.base_revision===props.draft.revision_id)||[])
function locate(start:number,end:number){const e=props.editor;if(!e)return;const rows=paragraphs(e.getJSON());e.chain().focus().setTextSelection({from:position(rows,start),to:position(rows,end)}).scrollIntoView().run()}
async function applyChange(base:string,request:()=>Promise<Draft>){
 await synced();if(props.draft.revision_id!==base)throw Error('稿件已变化，无法应用旧建议。')
 const e=props.editor;e?.setEditable(false,false)
 try{emit('apply',await request())}finally{await nextTick();if(e&&!e.isDestroyed)e.setEditable(true,false)}
}
function decide(issue:S['ReviewInfo'],action:string,reason:string){run(async()=>{
 const url=b+'/reviews/'+issue.id
 if(action==='apply')await applyChange(issue.revision_id,()=>api<Draft>(url+'/apply','POST',undefined,props.draft.etag))
 else await api(url+'/decisions','POST',{disposition:action,reason})
 await reload(issue.task_id)
})}
function merge(data:S['CandidateMerge']){run(async()=>{
 await applyChange(data.base_revision_id,async()=>(await api<S['MergedDraft']>(c+'/suggestions/merge','POST',data,props.draft.etag)).draft)
 comparing.value=false;await reload(task.value!.id)
})}
let serial=0,previewSerial=0
let stop:(()=>void)|undefined,key=''
watch(()=>props.layout,m=>{if(m==='focus')return;tab.value=route.query.mode==='review'?'review':m==='review'?'review':m==='plan'?'info':'write';if(m==='polish'&&count.value===1)count.value=2},{immediate:true});watch(()=>props.dirty,()=>{preview.value=undefined;proof.value=undefined;previewSerial++});watch([tab,model,selected,prompt,count,workflow,()=>props.ai,()=>props.layout,()=>options.value?.settings],()=>{preview.value=undefined;input.value=undefined;previewSerial++},{deep:true})
async function reload(id:string,request=serial){
 const next=await api<S['TaskDetail']>(b+'/tasks/'+id);if(request!==serial)return false
 if(next.chapter_id&&next.chapter_id!==props.chapter.id)throw Error('任务属于其他章节')
 const fresh=task.value?.id!==next.id||task.value?.generation!==next.generation||task.value?.waiting!==next.waiting
 task.value=next
 if(fresh){control.value='';approval.value=editable.value?String(next.outputs[gate.value!.inputs!.text]):''}
 if(next.kind==='review'&&!active.value){const rows=await list<S['ReviewInfo']>(b+'/reviews');if(request===serial)issues.value=rows.filter(r=>r.task_id===id&&r.chapter_id===props.chapter.id)}
 return !!active.value
}
async function watchTask(id:string){
 const request=++serial;stop?.();liveText.value='';issues.value=[]
 if(await reload(id,request)&&request===serial)stop=follow(b+'/tasks/'+id,()=>reload(id,request),event=>{
 if(event.type==='delta'&&event.payload.generation===task.value?.generation&&typeof event.payload.data.text==='string')liveText.value+=event.payload.data.text
 })
}
onBeforeUnmount(()=>{serial++;stop?.()});onMounted(()=>run(async()=>{models.value=await profiles();writerModel.value=initialModel(props.book.writer_model_id);reviewModel.value=initialModel(props.book.review_model_id);agents.value=await list('/agents');const available=(await list<S['WorkflowDetail']>('/workflows')).filter(w=>!w.definition.requires_binding&&(!w.project_id||w.project_id===props.book.id));workflows.value=available.filter(w=>writerCount(stepsOf(w.definition),available)===1);outlines.value=await list(b+'/outlines');checks.value=(await api<S['AvailableChecks']>('/review-checks')).items;const latest=(await list<S['TaskInfo']>(b+'/tasks')).find(t=>t.chapter_id===props.chapter.id&&['inline','write','review'].includes(t.kind));const id=String(route.query.task||latest?.id||'');if(id)await watchTask(id)}))
function viewCheck(id:string){run(async()=>{tab.value='review';await watchTask(id)})}
function cite(anchor:S['ReferencePassage'],title:string,text:string){
 passage.value={anchor,title,text};preview.value=undefined;tab.value='info'
}
defineExpose({viewCheck,cite})
function authorize(){run(async()=>emit('policy',await api<S['BookSettings']>(project(props.book),'PATCH',{external_allowed:true})))}
async function synced(){if(!await props.flush())throw Error('请先结束输入并确认同步。');await nextTick()}
function deepFreeze<T>(value:T):T{if(value&&typeof value==='object'){Object.freeze(value);Object.values(value).forEach(deepFreeze)}return value}
function prepare(){run(async()=>{await synced();const request=++previewSerial;const data={...refs.value,reference_passage:passage.value?.anchor,asset_query:refs.value.asset_ids.length?refs.value.asset_query?.trim()||undefined:undefined,...(!review.value?options.value?.settings:{}),scene:refs.value.scene||'general',kind:review.value?'review':'generate_chapter',chapter_id:props.chapter.id,base_revision_id:props.draft.revision_id,model_profile_id:model.value,instruction:prompt.value.trim()||(review.value?'检查本章并给出修改意见':props.ai?'按本章要求创作候选稿':'从当前光标处续写一段'),candidate_count:review.value?1:count.value,checks:review.value?[...selected.value]:[],workflow_version_id:review.value?undefined:workflow.value||undefined,selection:props.selection,cursor:!review.value&&!props.ai&&!props.selection&&props.editor?offset(props.editor.getJSON(),props.editor.state.selection.from):undefined};
 // 引用与选项可能包含 Vue 代理。按实际发送的 JSON 固定本次预览，确认时复用同一份数据。
 const snapshot=deepFreeze(JSON.parse(JSON.stringify(data)) as PreviewInput)
 const result=await api<S['ContextPreview']>(b+'/context/preview','POST',snapshot)
 if(request!==previewSerial)return
 input.value=snapshot;preview.value=result;key=crypto.randomUUID()
})}
function submit(){run(async()=>{if(!preview.value||props.dirty||preview.value.revision_id!==props.draft.revision_id)throw Error('草稿已变化，请重新预览');const result=await api<S['TaskReceipt']>(b+'/tasks','POST',{...input.value,context_hash:preview.value.context_hash},undefined,key);preview.value=undefined;prompt.value='';await watchTask(result.task_id)})}
function controlAction(action:string){
 if(action==='cancel'&&!confirm('确认取消本次任务？已发送的请求可能产生用量，后续结果不会写入正文。'))return
 if(action==='resume'&&!confirm('继续使用本次任务获准的模型和资料？后续调用将计入用量。'))return
 if(action!=='retry_node')return act(action)
 run(async()=>{const snapshot=await reviewRetry(b,task.value!,flow.value);checkRetry(snapshot,task.value);retry.value=snapshot})
}
function confirmRetry(){
 const snapshot=retry.value
 if(!snapshot||busy.value)return
 retry.value=undefined
 act('retry_node',snapshot)
}
function act(action:string,snapshot?:RetrySnapshot){run(async()=>{if(snapshot)checkRetry(snapshot,task.value);const t=task.value!;if(action==='confirm')await synced();await api(b+'/tasks/'+t.id+'/actions','POST',{action,expected_generation:t.generation,node_id:action==='confirm'?t.waiting:action==='rewind'||action==='skip'?control.value:undefined,approved_text:action==='confirm'&&editable.value?approval.value:undefined});await watchTask(t.id)})}
function adopt(row:S['ChapterCandidate'],mode:'append'|'replace'|'reject'){
 if(mode!=='reject'&&row.selection)return merge({base_revision_id:row.base_revision,target:row.selection as [number,number],parts:[{suggestion_id:row.id,start:0}],separator:'',finalize:false})
 run(async()=>{
 const u=b+'/suggestions/'+row.id
 if(mode==='reject')await api(u+'/reject','POST')
 else{if(mode==='replace'&&props.draft.plain_text&&!confirm('将当前章节正文另存为历史版本，并用这份候选稿替换？'))return
 await applyChange(row.base_revision,()=>api<Draft>(u+'/apply','POST',{mode},props.draft.etag))}
 await reload(task.value!.id)
 })
}
function localCheck(){run(async()=>{await synced();proof.value=await api(c+'/proofreading','POST',{base_revision_id:props.draft.revision_id})})}
</script>
<template><div class="tabs" draggable="true" @dragstart="$event.dataTransfer?.setData('text/x-lullomi-panel','right')"><button :class="{active:tab==='write'}" @click="tab='write'">{{ai?'AI 主笔':'AI 助手'}}</button><button :class="{active:tab==='info'}" @click="tab='info'">本章资料</button><button :class="{active:review}" @click="tab='review'">审稿</button><button class="right" @click="emit('hide')" title="收起侧栏"><PanelRightClose/></button></div>
<div class="stack flexScroll assist"><div class="row between"><h3>{{review?'单章审稿':tab==='info'?'本章资料':ai?'生成第 '+index+' 章':'写作助手'}}</h3><span class="badge" v-if="ai&&tab==='write'">仅本章</span></div>
<template v-if="tab==='info'"><section v-if="passage" class="panel stack"><strong>定稿引用 · {{passage.title}}</strong><p class="prose scroll">{{passage.text}}</p><button class="right" @click="passage=undefined">移除段落引用</button></section>
<References :pinned="passage?.anchor.chapter_id" v-model="refs" :book="book" :chapter="chapter" :outline="outlines" @back="tab='write'"/></template>
<template v-else><template v-if="review"><button class="outline" @click="localCheck" :disabled="busy">本地校对</button><div class="panel" v-if="proof"><p>发现 {{proof.items.length}} 处</p><div v-for="(row,i) in proof.items" :key="i">{{Object.values(row).join(' · ')}}</div></div><div class="checks"><label class="row" v-for="item in checks" :key="item"><input type="checkbox" v-model="selected" :value="item">{{item}}</label></div></template>
<div class="row" v-else-if="!ai"><span class="spot"><Feather/></span><div><strong>{{layout==='polish'?'精修比稿':'手写模式'}}</strong><p>{{selection?'已选中正文，可以改写选中片段。':'在正文中选取文字改写，或从光标处续写。'}}</p></div></div>
<div v-if="layout==='polish'&&!review" class="row wrap"><button v-for="action in ['润色','扩写','缩写','改写']" :key="action" class="tiny outline" @click="prompt='请'+action+'选中片段，保留人物、情节与叙事视角。'">{{action}}</button></div>
<div v-if="task" class="panel stack"><div class="row between"><strong>{{task.kind==='review'?'审稿':'候选稿'}} · {{taskLabels[task.status]}}</strong><button @click="run(()=>watchTask(task!.id))">刷新</button></div><small v-if="flow">{{flow.title}} · 第 {{flow.version}} 版</small><button @click="inspect" :disabled="busy">运行记录</button><template v-if="task.waiting"><strong>等待确认 · {{task.waiting}}</strong><label v-if="editable">确认内容<textarea v-model="approval" rows="6" maxlength="100000"/></label><div v-else v-for="(id,k) in gate?.inputs" :key="k"><small>{{k}}</small><article class="prose">{{task.outputs[id]}}</article></div></template>
<template v-if="task.allowed_actions.includes('rewind')&&nodes.length"><label>选择节点<select v-model="control"><option value="">选择恢复位置</option><option v-for="n in nodes" :key="n.id" :value="n.id">{{labels[n.type]}} · {{n.id}}</option></select></label><div class="row wrap"><button v-if="control" :disabled="busy" @click="act('rewind')">从这里重跑</button><button v-if="task.allowed_actions.includes('skip')&&nodes.find(n=>n.id===control)?.optional" :disabled="busy" @click="act('skip')">跳过此项</button></div></template><div v-if="task.allowed_actions.length" class="row wrap"><button v-for="a in task.allowed_actions.filter(x=>actions[x])" :key="a" class="outline tiny" @click="controlAction(a)" :disabled="busy||a==='confirm'&&editable&&!approval.trim()">{{actions[a]}}</button></div>
<p v-if="task.status==='paused'&&!task.allowed_actions.includes('resume')||task.status==='uncertain'" role="status">外部请求尚未确认，请先核对服务商记录。已发送的内容可能产生用量，系统不会自动重发。</p>
<p v-if="active&&task.kind==='write'&&liveText" class="prose scroll">{{liveText}}</p>
<button v-if="pending.length&&!dirty&&task.kind==='write'" class="outline" @click="comparing=true">对照与合并</button>
<article v-for="(row,i) in task.candidates" :key="row.id" class="stack"><small>第 {{i+1}} 稿 · {{row.status==='pending'?'待审核':row.status==='applied'?'已采纳':'已拒绝'}}</small><div class="prose">{{row.candidate_ref}}</div><div class="row wrap" v-if="row.status==='pending'"><template v-if="row.base_revision===draft.revision_id&&!dirty"><button class="primary tiny" @click="adopt(row,'replace')" :disabled="busy">{{row.selection?'采纳到选区':'采纳为草稿'}}</button><button v-if="!row.selection&&draft.plain_text" @click="adopt(row,'append')" :disabled="busy">追加</button></template><small v-else>原稿已变化</small><button @click="adopt(row,'reject')" :disabled="busy">拒绝</button></div></article>
<ReviewItem v-for="issue in issues" :key="issue.id" :issue="issue" :busy="busy" :stale="dirty||draft.revision_id!==issue.revision_id" @locate="locate" @decide="(action,reason)=>decide(issue,action,reason)"/></div>
<label>{{review?'审稿要求':ai?'本章要求':'写作要求'}}<textarea rows="4" v-model="prompt" placeholder="写下你希望保留的细节和情节方向…"/></label>
<div class="row" v-if="!review"><label style="flex:1">执行流程<select v-model="workflow"><option value="">直接生成</option><option v-for="w in workflows" :key="w.id" :value="w.id">{{w.title}} · v{{w.version}}</option></select></label><label>候选数量<select v-model.number="count"><option v-for="i in 4" :value="i" :key="i">{{i}} 版</option></select></label></div>
<button v-if="included||refs.viewpoint_id" class="outline tiny" @click="tab='info'">核对本章资料 · {{Array.isArray(input?.asset_ids)?input.asset_ids.length:0}} 项{{input?.viewpoint_id?' · 人物视角':''}}</button>
<label v-if="models.length">{{review?'审稿模型':'主笔模型'}}<select v-model="model"><option v-if="!model" disabled value="">原连接不可用，请重新选择</option><option v-for="m in models" :key="m.id" :value="m.id">{{m.title}}</option></select></label>
<RouterLink v-else class="outline" to="/models"><ArrowUpRight/>配置个人模型</RouterLink>
<RunOptions v-if="models.length&&!review" ref="options" :flow="selectedFlow" :agents="agents" :models="models" :count="count" :model="model" />
<p v-if="!accountAllowed" class="panel">账号已禁止外发，仍可手写和保存。</p>
<div v-else-if="models.length&&!book.external_allowed" class="panel stack"><p>模型将收到你确认的正文和资料。可在作品设置中撤回授权。</p><button @click="authorize" :disabled="busy"><ShieldCheck/>允许本书使用外部模型</button></div>
<p v-else-if="ai" class="panel">生成后仅进入候选区，等待你审核。</p>
<p v-if="layout==='polish'&&!selection&&!review">先选中要精修的正文。</p><p v-if="error" role="alert" class="error">{{error}}</p><div class="stack bottom"><button v-if="model&&accountAllowed&&book.external_allowed" class="primary" @click="prepare" :disabled="busy||active||review&&!selected.length||layout==='polish'&&!review&&!selection"><Sparkles/>预览输入</button>
<button v-if="!review" @click="emit('switch')"><PenLine/>{{ai?'切换手写':'切换为主笔'}}</button></div></template></div>
<RetryReview v-if="retry" :snapshot="retry" :busy="busy" @close="retry=undefined" @confirm="confirmRetry"/>
<Modal wide v-if="trace&&captured" title="运行记录" @close="trace=null"><Trace :task="captured" :flow="workflows.find(w=>w.id===captured?.flow_version_id)" :rows="trace"/></Modal>
<Compare v-if="comparing&&pending.length" :rows="pending" :original="draft.plain_text" :busy="busy" :error="error" @apply="merge" @close="comparing=false"/>
<Modal v-if="preview" title="确认本次模型输入" @close="preview=undefined"><div class="stack"><strong>{{chapter.title}} · {{preview.model_name}}</strong><p>仅本章 · 共 {{preview.characters}} 字符{{preview.truncated?' · 部分资料已截断':''}} · 按服务商实际用量统计</p><div class="prose scroll">{{preview.draft||'本章暂无正文'}}</div><p v-if="included">已选 {{included}} 项，未定稿、过期或视角不可见的材料可能被排除。请核对下方内容。</p><div class="stack" v-if="preview.nodes.length"><div v-for="n in preview.nodes" :key="n.id" class="rule"><strong>{{labels[n.type]}} · {{n.id}}</strong><p v-if="n.disabled">已停用</p><p v-if="n.agent_title">{{n.agent_title}} · v{{n.agent_version}}</p><p v-if="n.model_source">模型来源 · {{origins[n.model_source]}}</p><p v-if="n.models.length">可读资料 · {{n.context_sources.map(s=>sources[s as Source]).join('、')||'不附加'}}</p><p v-if="n.declared_tools.some(t=>!n.tools.includes(t))">本次未启用 · {{n.declared_tools.filter(t=>!n.tools.includes(t)).map(toolLabel).join('、')}}</p><p v-if="n.dependencies.length">依赖 · {{n.dependencies.join('、')}}</p><p v-if="!n.disabled&&['author_confirm','author_review'].includes(n.type)">执行至此等待作者确认</p><p v-if="n.type==='revise'&&!n.disabled">本次最多修订 {{n.rounds}} 轮</p><p v-if="n.tools.length">{{n.tools.map(toolLabel).join('、')}} · 最多 {{n.max_tool_rounds}} 轮</p><p v-if="n.fallback">备用 · {{n.fallback.connection_name}} · {{n.fallback.model_name}}</p><p v-for="(m,i) in n.models" :key="i">{{n.models.length>1?'第 '+(i+1)+' 稿 · ':''}}{{m.connection_name}} · {{m.model_name}}</p><small v-if="n.skill_ids.length">技能 · {{n.skill_labels.join('、')}}</small></div></div><template v-if="!preview.nodes.length&&!review"><p v-for="(id,i) in input?.candidate_profile_ids" :key="i">第 {{i+1}} 稿 · {{models.find(m=>m.id===id)?.title}}</p><p v-if="input?.fallback_profile_id">备用 · {{models.find(m=>m.id===input?.fallback_profile_id)?.title}}</p></template><details :open="included>0"><summary>查看发送的资料与节点</summary><pre>{{JSON.stringify({context:preview.context,nodes:preview.nodes},null,2)}}</pre></details><p>要求 · {{input?.instruction}}</p><p class="error" v-if="error">{{error}}</p><button class="primary" :disabled="busy" @click="submit">{{review?'开始单章审稿':'生成第 '+index+' 章候选稿'}}</button></div></Modal>
</template>
<style scoped>.assist{padding-top:10px;gap:20px}.assist h3{font-size:23px}.assist .prose{font-size:15px;line-height:1.85}.assist .row label{min-width:0}.assist label{font-size:13px}.checks{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}.bottom{margin-top:auto;gap:6px}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:32vh;overflow:auto}</style>
