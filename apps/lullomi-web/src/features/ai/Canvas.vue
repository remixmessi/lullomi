<script setup lang="ts">
import {ref,computed,nextTick,watch} from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import {ArrowLeft,Plus,Trash2,Unplug,Waypoints,Check,Move,Search,GitBranch,FilePenLine,BookOpen,UserRoundCheck,ScanText,NotebookPen,LibraryBig,Boxes} from '@lucide/vue'
import { modelTitle,api,useAction,type S} from '../../shared/http'
import {connect,disconnect,orderedGraph,initialFlow,writerCount,inputAncestors,modelNodes,labels,type Graph,type Step} from './workflow'
const props=defineProps<{source?:S['WorkflowDetail'],flows:S['WorkflowDetail'][],agents:S['AgentVersionDetail'][],connections:S['ConnectionInfo'][]}>()
const emit=defineEmits<{close:[],saved:[S['WorkflowDetail']]}>()
const graph=ref<Graph>(props.source?JSON.parse(JSON.stringify(props.source.definition)):initialFlow())
const initialSignature=ref('')
const dirty=computed(()=>JSON.stringify([props.source?.id,name.value,graph.value])!==initialSignature.value)
onBeforeRouteLeave(()=>!dirty.value||confirm('工作流有未保存的修改，确定离开吗？'))
defineExpose({allowLeave:()=>!dirty.value||confirm('工作流有未保存的修改，确定关闭吗？')})
graph.value.edges??=[]
const name=ref(props.source?.title||''),chosen=ref(graph.value.nodes.find(n=>n.id==='writer')?.id||graph.value.nodes[0]?.id||''),selected=computed(()=>graph.value.nodes.find(n=>n.id===chosen.value)),source=ref(''),port=ref(''),board=ref<HTMLElement>()
const {run,busy,error}=useAction(),note=ref(''),zoom=ref(100)
initialSignature.value=JSON.stringify([props.source?.id,name.value,graph.value])
const available=['outline','author_confirm','write_candidate','review','compare','revise','context','knowledge','memory','author_review','condition','custom','subflow']
const query=ref('')
const matches=computed(()=>available.filter(k=>labels[k].includes(query.value.trim())))
const icons:Record<string,typeof Move>={condition:GitBranch,outline:NotebookPen,author_confirm:UserRoundCheck,write_candidate:FilePenLine,review:ScanText,author_review:UserRoundCheck,knowledge:LibraryBig,context:BookOpen,subflow:Boxes}
const caption=(n:Step)=>props.agents.find(a=>a.id===n.agent_version_id)?.title||props.flows.find(f=>f.id===n.version_id)?.title||n.prompt||n.id
watch(graph,()=>{note.value=''}, {deep:true})
function reveal(){nextTick(()=>board.value?.querySelector('.chosen')?.scrollIntoView({block:'nearest',inline:'nearest'}))}
const upstream=computed(()=>inputAncestors(graph.value,chosen.value))
const permitted=computed(()=>props.flows.filter(f=>!f.definition.requires_binding&&(!f.project_id||f.project_id===props.source?.project_id)))
const total=computed(()=>writerCount(graph.value.nodes,permitted.value))
const fragment=ref(total.value===0)
function setType(event:Event){const n=selected.value;if(!n)return;const type=(event.target as HTMLSelectElement).value;n.equals=type==='boolean'?true:type==='number'?0:''}
function operation(){const n=selected.value;if(n?.operation==='context'){delete n.agent_version_id;delete n.model_profile_id;delete n.prompt;delete n.optional}}
function allowedAsModel(n:Step){return modelNodes.includes(n.type)||n.type==='custom'&&n.operation!=='context'}
const width=computed(()=>Math.max(450,...graph.value.nodes.map(n=>Number(n.x)+194)))
const height=computed(()=>Math.max(560,...graph.value.nodes.map(n=>Number(n.y)+114)))
const incoming=computed(()=>graph.value.edges.filter(([,b])=>b===chosen.value))
function arrange(){const groups=orderedGraph(graph.value);const columns=Math.max(...groups.map(s=>s.length),2);groups.forEach((rows,y)=>rows.forEach((n,x)=>{n.x=26+(columns-rows.length)*102+x*204;n.y=36+y*123}))}
if(graph.value.nodes.some(n=>!Number.isFinite(n.x)||!Number.isFinite(n.y)))arrange()
function add(type:string,x=128,y=Math.max(36,...graph.value.nodes.map(n=>Number(n.y)+115))){if(type==='write_candidate'&&graph.value.nodes.some(n=>n.type===type)){error.value='单章流程只允许一个主笔节点。';return}
 const id=type+'_'+crypto.randomUUID().slice(0,8);graph.value.nodes.push({type,id,x,y,inputs:{},...(type==='revise'?{rounds:1}:type==='custom'?{operation:'review'}:type==='condition'?{equals:true}:{})});pick(id);reveal()}
function pick(id:string){chosen.value=id;source.value=port.value=error.value=note.value=''}
function remove(){const id=chosen.value;for(const [a,b] of [...graph.value.edges])if(a===id||b===id)disconnect(graph.value,a,b);graph.value.nodes=graph.value.nodes.filter(n=>n.id!==id);pick(graph.value.nodes[0]?.id||'')}
function link(){try{connect(graph.value,source.value,chosen.value,port.value);pick(chosen.value)}catch(e){error.value=(e as Error).message}}
function suggestion(from:string){if(['condition','subflow'].includes(selected.value?.type||''))return '';return selected.value?.type==='author_confirm'?'text':graph.value.nodes.find(n=>n.id===from)?.type==='write_candidate'?'candidate':from}
function drag(event:PointerEvent,node:Step){
 if(event.button!==0)return;const el=event.currentTarget as HTMLElement;el.setPointerCapture(event.pointerId);const x=node.x!,y=node.y!
 const scale=zoom.value/100
 el.onpointermove=e=>{node.x=Math.max(4,Math.round(x+(e.clientX-event.clientX)/scale));node.y=Math.max(4,Math.round(y+(e.clientY-event.clientY)/scale))}
 el.onlostpointercapture=()=>{el.onpointermove=null}
}
function drop(e:DragEvent){const type=e.dataTransfer?.getData('text/plain')||'';if(!available.includes(type))return;const rect=board.value!.getBoundingClientRect();add(type,Math.max(4,(e.clientX-rect.left)*100/zoom.value-84),Math.max(4,(e.clientY-rect.top)*100/zoom.value-34))}
function path(a:string,b:string){const from=graph.value.nodes.find(n=>n.id===a),to=graph.value.nodes.find(n=>n.id===b);if(!from||!to)return '';const x=from.x!+84,y=from.y!+68,z=to.x!+84,w=to.y!;return 'M'+x+','+y+' C'+x+','+(y+46)+' '+z+','+(w-46)+' '+z+','+w}
const latest = computed(() => props.source && props.flows
  .filter((flow) => flow.definition_id === props.source?.definition_id)
  .reduce((head, flow) => flow.version > head.version ? flow : head, props.source))
function save(check=false){run(async()=>{
 note.value='';if(!Number.isFinite(total.value))throw Error('请绑定可用的子流程，嵌套最多四层。')
 if(!graph.value.nodes.length||total.value!==(fragment.value?0:1))throw Error(fragment.value?'可复用片段内不能有主笔。':'单章流程必须包含一个正文生成节点，包含子流程在内。')
 for(const n of graph.value.nodes){const parents=inputAncestors(graph.value,n.id).map(p=>p.id)
 if(n.agent_version_id&&!props.agents.some(a=>a.id===n.agent_version_id))throw Error('请替换已停用或不可用的智能体。')
 if(n.type==='condition'&&(!n.source||!parents.includes(n.source)||n.equals===''||n.equals==null))throw Error('请核对条件分支的上游输入和比较值。')
 if(n.when&&!parents.includes(n.when))throw Error('执行条件已断开，请重新选择。')
 }
 const definition=JSON.parse(JSON.stringify(graph.value))
 const result=await api<S['FlowGroups']>('/workflows/validate','POST',{definition})
 if(check){note.value='结构有效，共 '+result.groups.length+' 个执行阶段';return}
 const created=await api<S['WorkflowDetail']>('/workflows'+(latest.value?'/'+latest.value.id+'/versions':''),'POST',{definition,title:name.value,project_id:props.source?.project_id||null});initialSignature.value=JSON.stringify([props.source?.id,name.value,graph.value]);emit('saved',created)
})}
</script>
<template><main class="page stack"><header class="row wrap"><button @click="emit('close')"><ArrowLeft/>工作流</button><input v-model.trim="name" aria-label="流程名称" placeholder="流程名称" maxlength="160" style="width:min(270px,85vw)"><label class="row"><input v-model="fragment" type="checkbox"/>保存为无主笔的流程片段</label><small v-if="source||props.source">{{props.source?'基于第 '+props.source.version+' 版':''}}</small><button class="right outline" @click="save(true)" :disabled="busy">检查连线</button><button class="primary" @click="save()" :disabled="!name||busy"><Check/>保存版本</button></header>
<p v-if="latest && props.source && latest.id !== props.source.id">正在查看历史版本，保存会将当前画布追加为第 {{latest.version+1}} 版。已绑定的版本保持不变。</p>
<p class="error" role="alert" v-if="error">{{error}}</p><p v-if="note" role="status">{{note}}</p>
<div class="workbench"><aside class="palette"><h3>添加节点</h3><label class="field"><input type="search" aria-label="搜索节点" placeholder="搜索节点" v-model="query"><Search/></label><div class="choices"><p v-if="!matches.length">未找到匹配节点</p><button class="item" v-for="k in matches" :key="k" draggable="true" @dragstart="$event.dataTransfer?.setData('text/plain',k)" @click="add(k)" :aria-label="'添加'+labels[k]"><component :is="icons[k]||Plus"/>{{labels[k]}}</button></div></aside>
<section class="canvas stack"><div class="viewport"><div class="board" ref="board" @dragover.prevent @drop.prevent="drop" :style="{width:width+'px',height:height+'px',zoom:zoom+'%'}">
<svg :width="width" :height="height" class="links"><path v-for="([a,z]) in graph.edges" :key="a+z" :d="path(a,z)" fill="none" stroke="#819785" stroke-width="1.8"/></svg>
<button v-for="n in graph.nodes" :key="n.id" @pointerdown="drag($event,n)" @click="pick(n.id)" class="node" :class="{chosen:n.id===chosen}" :style="{left:n.x+'px',top:n.y+'px'}" :aria-label="labels[n.type]||n.type"><component :is="icons[n.type]||Move"/><span class="cut">{{labels[n.type]||n.type}}<small class="cut" :title="caption(n)">{{caption(n)}}</small></span></button></div></div>
<footer class="row between"><select v-model.number="zoom" aria-label="缩放比例"><option v-for="v in [60,80,100,120]" :key="v" :value="v">{{v}}%</option></select><button @click="arrange();reveal()"><Waypoints/>自动布局</button></footer></section>
<aside v-if="selected" class="stack inspector"><header class="row between"><h3>{{labels[selected.type]}}</h3><button @click="remove" title="删除节点"><Trash2/></button></header>
<label>当前节点<select :value="chosen" @change="pick(($event.target as HTMLSelectElement).value);reveal()"><option v-for="n in graph.nodes" :key="n.id" :value="n.id">{{labels[n.type]}} · {{n.id}}</option></select></label>
<template v-if="selected.type==='subflow'"><label>引用流程版本<select v-model="selected.version_id"><option :value="undefined">请选择已保存的版本</option><option v-for="f in permitted" :key="f.id" :value="f.id">{{f.title}} · v{{f.version}}</option></select></label><p>子流程继承前置依赖。作为其他节点输入时，只能有一个末端。</p></template>
<template v-else><label v-if="selected.type==='custom'">节点操作<select v-model="selected.operation" @change="operation"><option value="review">审稿</option><option value="outline">章纲策划</option><option value="context">上下文</option></select></label>
<label v-if="selected.type==='memory'">记忆处理方式<select v-model="selected.operation"><option :value="undefined">读取</option><option value="read">读取已确认记忆</option><option value="propose">按定稿提取候选</option></select></label>
<template v-if="selected.type==='condition'"><label>比较来源<select v-model="selected.source"><option :value="undefined">先连接上游节点</option><option v-for="n in upstream" :key="n.id" :value="n.id">{{labels[n.type]}} · {{n.id}}</option></select></label>
<label>比较类型<select :value="typeof selected.equals" @change="setType"><option value="boolean">布尔值</option><option value="string">文本</option><option value="number">数字</option></select></label>
<label>比较值<select v-if="typeof selected.equals==='boolean'" v-model="selected.equals"><option :value="true">真</option><option :value="false">假</option></select><input v-else-if="typeof selected.equals==='number'" type="number" step="any" v-model.number="selected.equals"/><input v-else type="text" v-model="selected.equals"/></label></template>
<label v-if="selected.when||upstream.some(n=>n.type==='condition')">执行条件<select v-model="selected.when"><option :value="undefined">始终执行</option><option v-for="n in upstream.filter(n=>n.type==='condition')" :key="n.id" :value="n.id">{{n.id}} 为真</option></select></label></template>
<template v-if="allowedAsModel(selected)"><p class="error" v-if="selected.agent_version_id&&!agents.some(a=>a.id===selected?.agent_version_id)">原智能体不可用，请替换绑定。</p><label>绑定智能体<select v-model="selected.agent_version_id"><option :value="undefined">节点提示词</option><option v-for="a in agents.filter(a=>!a.project_id||a.project_id===props.source?.project_id)" :key="a.id" :value="a.id">{{a.title}} · v{{a.version}}</option></select></label>
<p class="panel" v-if="selected.agent_version_id">使用该智能体的角色提示词及绑定技能。</p><label v-else>节点提示词<textarea rows="4" v-model="selected.prompt"/></label>
<label>使用模型<select v-model="selected.model_profile_id"><option :value="undefined">沿用角色或任务模型</option><optgroup v-for="c in connections" :label="c.name" :key="c.id"><option v-for="m in c.profiles" :key="m.id" :value="m.id">{{modelTitle(m)}}</option></optgroup></select></label>
<label v-if="selected.type==='revise'">最多修订轮数<input type="number" v-model.number="selected.rounds" min="1" max="5"></label>
<label class="row" v-if="['review','compare','outline'].includes(selected.type)"><input type="checkbox" v-model="selected.optional">允许手动跳过</label></template>
<p v-if="selected.revision_checks?.length">授权修订 · {{selected.revision_checks.join('、')}}</p><h3>输入映射</h3><div class="row rule between" v-for="[a,z] in incoming" :key="a"><span class="cut">{{a}} · {{Object.entries(selected.inputs||{}).filter(([,v])=>v===a).map(([k])=>k).join('、')||'先后顺序'}}</span><button title="断开连接" @click="disconnect(graph,a,z)"><Unplug/></button></div>
<form class="stack" @submit.prevent="link"><label>前置节点<select v-model="source" @change="port=suggestion(source)"><option value="">选择一个节点</option><option v-for="n in graph.nodes.filter(n=>n.id!==chosen)" :value="n.id" :key="n.id">{{labels[n.type]}} · {{n.id}}</option></select></label><label v-if="selected.type!=='subflow'">输入名称<input v-model.trim="port" placeholder="留空仅约定先后顺序"></label><button :disabled="!source" class="outline">连接到当前节点</button></form><p>保存后保留原版本。每次只写授权的一章，候选由作者审核。</p></aside></div></main></template>
<style scoped>.workbench{display:grid;grid-template-columns:155px minmax(0,1fr) 265px;gap:22px}.workbench aside{padding:12px 0;min-width:0}.workbench h3{margin-bottom:12px}.palette .field{margin-bottom:14px}.palette input{padding:8px 30px 8px 12px;border-radius:30px}.palette .field svg{right:10px;pointer-events:none}.choices .item{font-size:14px;min-height:38px;padding:7px 10px}.inspector label{min-width:0}.inspector select{max-width:100%}.canvas{height:calc(100dvh - 215px);min-height:520px;background-color:#e1e6d8;background-image:radial-gradient(#a8b59b77 .9px,transparent .9px);background-size:16px 16px;border-radius:24px;padding:12px}.viewport{overflow:auto;flex:1;min-height:0;overscroll-behavior:contain}.board{margin:auto;position:relative}.links{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.node{width:168px;position:absolute;height:68px;background:var(--paper);border:1px solid var(--line);border-radius:16px;touch-action:none;user-select:none;cursor:grab;padding:9px 15px;justify-content:flex-start}.node.chosen{background:var(--soft);border-color:var(--primary)}.node:before,.node:after{content:'';position:absolute;top:-5px;left:79px;border-radius:9px;border:1px solid #658e75;background:var(--paper);width:8px;height:8px}.node:after{top:auto;bottom:-5px}.node small{display:block;font-weight:400}.canvas footer select{width:100px}@media(max-width:990px){.workbench{grid-template-columns:minmax(0,1fr);gap:10px}.palette{display:grid;align-items:center;grid-template-columns:auto minmax(0,1fr);column-gap:20px}.choices{display:flex;grid-column:1/-1;overflow:auto;gap:6px}.choices .item{white-space:nowrap;flex:none;width:auto;background:var(--paper);border-radius:20px;padding-inline:14px}.canvas{min-width:0;height:55dvh;min-height:330px}.workbench aside:last-child{display:flex}}</style>
