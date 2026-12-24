<script setup lang="ts">
import {computed,onMounted,ref,watch} from 'vue'
import {useRoute} from 'vue-router'
import {History,RefreshCw,BookOpen} from '@lucide/vue'
import {api,list,branch,chapter,useAction,profiles,taskLabels,type Chapter,type Draft,type S} from '../../shared/http'
import {useTask} from './useTask'
import Modal from '../../shared/Modal.vue'
import AnalysisProgress from './AnalysisProgress.vue'
import ReviewItem from '../ai/ReviewItem.vue'
const props=defineProps<{book:S['BookSettings'],chapters:Chapter[],review:boolean}>()
const emit=defineEmits<{select:[key:string]}>()
const b=branch(props.book),route=useRoute(),review=props.review,endpoint=b+(review?'/reviews':'/analysis'),kind=review?'review':'analyze_history'
const {error,busy,run}=useAction(),scope=ref(review?'selected':'all'),ids=ref<string[]>([]),volume=ref(''),volumes=ref<S['VolumeInfo'][]>([])
const models=ref<Awaited<ReturnType<typeof profiles>>>([]),model=ref(''),checks=ref<string[]>([]),chosen=ref(['基础校对']),history=ref<S['TaskInfo'][]>([])
const items=ref<S['AnalysisProgress'][]>([]),coverage=ref<S['AnalysisCoverage']>(),issues=ref<S['ReviewInfo'][]>([]),changed=ref<string[]>([])
const confirmation=ref<{key:string,body:object,chapters:string[],reused:string[],model:string,checks:string[],scope:string,volume:string}>()
let previewSequence=0
watch(()=>JSON.stringify([model.value,scope.value,volume.value,ids.value,chosen.value]),()=>{previewSequence++;confirmation.value=undefined})
const quote=ref<{title:string,before:string,match:string,after:string}>(),filter=ref('all')
const selected=computed(()=>props.chapters.filter(c=>scope.value==='all'||(scope.value==='volume'?c.volume_id===volume.value:ids.value.includes(c.id))))
const connection=computed(()=>models.value.find(m=>m.id===model.value))
const taskHistory=b+'/tasks?kind='+kind
const title=(id:string)=>props.chapters.find(c=>c.id===id)?.title||'不在当前目录'
const {task,monitor,failure,act}=useTask(b,async t=>{
 const url=b+'/tasks/'+t.id
 const finished=t.status==='completed'
 const past=await list<S['TaskInfo']>(taskHistory)
 if(review){
  const all=(await list<S['ReviewInfo']>(endpoint)).filter(i=>i.task_id===t.id)
  return ()=>{issues.value=all;history.value=past}
 }
 const rows=await list<S['AnalysisProgress']>(url+'/items')
 const info=finished?await api<S['AnalysisCoverage']>(url+'/coverage'):undefined
 return ()=>{items.value=rows;coverage.value=info;history.value=past}
})
const progress=computed(()=>new Map(items.value.map(i=>[i.chapter_id,i.status])))
const itemLabels:Record<string,string>={completed:'已分析',reused:'已复用',queued:'等待分析',empty:'空章',failed:'分析失败',stale:'依据失效'}
const actions:Record<string,string>={pause:'暂停',resume:'继续',retry_node:'重试失败项',cancel:'取消任务'}
const resultList=computed(()=>issues.value.filter(i=>filter.value==='all'||i.disposition===filter.value))
async function show(id:string){coverage.value=undefined;issues.value=[];items.value=[];changed.value=[];filter.value='all';await monitor(id)}
onMounted(()=>run(async()=>{
 [models.value,volumes.value,history.value]=await Promise.all([profiles(),list<S['VolumeInfo']>(b+'/volumes'),list<S['TaskInfo']>(taskHistory)])
 model.value=models.value[0]?.id||'';volume.value=volumes.value[0]?.id||''
 if(review)checks.value=(await api<S['AvailableChecks']>('/review-checks')).items
 const row=history.value.find(t=>t.id===route.query.task)||history.value[0];if(row)await show(row.id)
}))
function preview(){run(async()=>{
 const request=++previewSequence
 const scopeAtRequest=scope.value,volumeAtRequest=volume.value,modelAtRequest=model.value
 const chaptersAtRequest=selected.value.map(c=>c.id),checksAtRequest=[...chosen.value]
 const common={scope:scopeAtRequest,chapter_ids:scopeAtRequest==='selected'?chaptersAtRequest:[],model_profile_id:modelAtRequest}
 const data=review?{...common,volume_id:scopeAtRequest==='volume'?volumeAtRequest:null,checks:checksAtRequest}:common
 const result=await api<S['BatchReviewPlan']|S['AnalysisPlan']>(endpoint+'/preview','POST',data)
 if(request!==previewSequence)return
 const chapters='items' in result?result.items.map(i=>i.chapter_id):result.chapter_ids
 if(chapters.length!==chaptersAtRequest.length||chaptersAtRequest.some(id=>!chapters.includes(id)))throw Error('目录已变化，请刷新作品并重新选择章节。')
 confirmation.value={key:crypto.randomUUID(),body:Object.freeze({...data,preview_hash:result.preview_hash}),chapters:chaptersAtRequest,reused:'items' in result?result.items.filter(i=>i.reused).map(i=>i.chapter_id):[],model:modelAtRequest,checks:checksAtRequest,scope:scopeAtRequest,volume:volumeAtRequest}
})}
function start(){run(async()=>{const plan=confirmation.value!;const receipt=await api<S['TaskReceipt']>(endpoint,'POST',plan.body,undefined,plan.key);confirmation.value=undefined;await show(receipt.task_id)})}
async function current(issue:S['ReviewInfo']){const d=await api<Draft>(chapter(props.book,issue.chapter_id)+'/draft');if(d.revision_id!==issue.revision_id){changed.value.push(issue.revision_id);throw Error('正文已换版，请重新审稿。')}return d}
function locate(issue:S['ReviewInfo'],start:number,end:number){run(async()=>{
 const chars=Array.from((await current(issue)).plain_text);quote.value={title:title(issue.chapter_id),before:chars.slice(Math.max(0,start-240),start).join(''),match:chars.slice(start,end).join(''),after:chars.slice(end,end+240).join('')}
})}
function decide(issue:S['ReviewInfo'],action:string,reason:string){run(async()=>{
 const d=await current(issue);const url=endpoint+'/'+issue.id
 if(action==='apply'){await api(url+'/apply','POST',undefined,d.etag);changed.value.push(d.revision_id)}
 else await api(url+'/decisions','POST',{disposition:action,reason})
 await monitor(issue.task_id)
})}
</script>
<template>
 <div class="row between wrap"><p>{{review?'逐项检查当前草稿，由你决定是否修改。':'优先分析定稿，未定稿的章节使用当前草稿。'}}</p><label class="row" v-if="history.length"><History/><select aria-label="历次任务" :disabled="busy" :value="task?.id" @change="run(()=>show(($event.target as HTMLSelectElement).value))"><option v-for="r in history" :key="r.id" :value="r.id">{{new Date(r.updated_at).toLocaleString()}} · {{taskLabels[r.status]}}</option></select></label></div>
 <p v-if="failure||error" role="alert" class="error">{{failure||error}}</p>
 <div v-if="!review" class="grid"><label v-for="(name,k) in {all:'全书分析',selected:'手动选章'}" :key="k" class="row range" :class="{chosen:scope===k}"><input type="radio" v-model="scope" :value="k" :aria-label="name"><span>{{name}}<br><small>{{k==='all'?'按相同版本和模型复用已有分析':'可同时选取不连续的章节'}}</small></span></label></div>
 <div class="grid"><section class="card stack"><header class="row between"><h2>{{review?'审核对象':'分析范围'}}</h2><small>已选 {{selected.length}} 章</small></header>
 <select v-if="review" v-model="scope" aria-label="审核范围"><option value="selected">指定章节</option><option value="volume" :disabled="!volumes.length">按卷选择</option><option value="all">全书</option></select>
 <select v-if="scope==='volume'" v-model="volume" aria-label="选择分卷"><option v-for="v in volumes" :key="v.id" :value="v.id">{{v.title}}</option></select>
 <div class="scroll"><label v-for="(c,i) in chapters" :key="c.id" class="row rule"><input v-if="scope==='selected'" type="checkbox" :value="c.id" v-model="ids"><BookOpen v-else/><small>第 {{i+1}} 章</small><span class="cut">{{c.title}}</span><span class="badge right" v-if="!review&&progress.has(c.id)">{{coverage?.active===false?'待核实':itemLabels[progress.get(c.id)!]}}</span></label><p v-if="!chapters.length">请先新建或导入章节。</p></div>
 </section>
 <section class="card stack"><h2>{{review?'审核项':'本次分析'}}</h2><div v-if="review" class="checks"><label v-for="s in checks" :key="s" class="row rule"><input v-model="chosen" type="checkbox" :value="s">{{s}}</label></div>
 <label v-if="models.length">{{review?'审稿模型':'分析模型'}}<select v-model="model"><option v-for="m in models" :value="m.id" :key="m.id">{{m.title}}</option></select></label><RouterLink v-else to="/models">配置个人模型</RouterLink>
 <p v-if="connection">服务地址　{{connection.endpoint}}</p><p>用量和费用按实际调用统计。{{review?'':'预览可查看哪些章节需要重新分析。'}}</p>
 <button v-if="!book.external_allowed" @click="emit('select','settings')">在作品设置中授权外发</button>
 <button class="primary" @click="preview" :disabled="!selected.length||!book.external_allowed||!model||busy||review&&!chosen.length">{{review?'预览审稿范围':'预览分析范围'}}</button>
 </section></div>
 <section v-if="task" class="card stack"><header class="row between wrap"><h2>{{review?'审稿结果':'分析记录'}}</h2><span class="badge">{{taskLabels[task.status]}}</span><button class="right" :disabled="busy" @click="run(()=>monitor(task!.id))"><RefreshCw/>刷新进度</button><button v-for="a in task.allowed_actions.filter(x=>actions[x])" :key="a" :disabled="busy" @click="run(()=>act(a))">{{actions[a]}}</button></header>
 <AnalysisProgress v-if="!review" :task="task" :chapters="chapters" :items="items" :coverage="coverage" @facts="emit('select','facts')"/>
 <template v-else><div class="tabs"><button v-for="(name,k) in {all:'全部结果',pending:'待核实',exception:'例外记录'}" :key="k" :class="{active:filter===k}" @click="filter=k">{{name}}</button></div>
 <div class="grid"><section v-for="issue in resultList" :key="issue.id" class="stack panel"><h3>{{title(issue.chapter_id)}}</h3><ReviewItem :issue="issue" :stale="changed.includes(issue.revision_id)" :busy="busy||task.status!=='completed'" @locate="(a,z)=>locate(issue,a,z)" @decide="(a,r)=>decide(issue,a,r)"/></section></div><p v-if="!resultList.length">当前没有对应的审稿意见。</p></template>
 </section>
 <Modal v-if="confirmation" :title="review?'确认审稿范围':'确认分析范围'" @close="confirmation=undefined;error=''">
  <div class="stack"><p>{{models.find(m=>m.id===confirmation!.model)?.title||'模型已失效'}} · {{models.find(m=>m.id===confirmation!.model)?.endpoint||''}}</p><p>本次共 {{confirmation!.chapters.length}} 章，{{review?'检查 '+confirmation!.checks.length+' 项':'可复用 '+confirmation!.reused.length+' 章'}}。</p>
  <div class="scroll"><div class="row rule" v-for="id in confirmation!.chapters" :key="id">{{title(id)}}<span class="badge right">{{confirmation!.reused.includes(id)?'复用，不发送':review?'审核草稿':'分析正文'}}</span></div></div>
  <p v-if="error" class="error">{{error}}</p><button class="primary" :disabled="busy" @click="start">{{review?'确认开始审稿':'确认开始分析'}}</button></div>
 </Modal>
 <Modal v-if="quote" :title="quote.title" @close="quote=undefined"><article class="prose">{{quote.before}}<mark>{{quote.match}}</mark>{{quote.after}}</article></Modal>
</template>
<style scoped>.range{padding:16px 22px;border-radius:19px;border:1px solid var(--line);background:var(--paper)}.range.chosen{background:var(--soft);border-color:var(--primary)}.checks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:20px}.badge,small{flex:none}.rule{min-width:0}.scroll{max-height:45vh}.checks label{font-size:13px}</style>
