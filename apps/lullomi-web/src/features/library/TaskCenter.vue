<script setup lang="ts">
import {computed,ref,onMounted} from 'vue'
import {useRoute} from 'vue-router'
import {ArrowRight,Check,RefreshCw,Clock} from '@lucide/vue'
import {api,branch,list,useAction,taskLabels,type Book,type S} from '../../shared/http'
import Trace from '../ai/Trace.vue'
import {useTask} from '../story/useTask'
import RetryReview from '../ai/RetryReview.vue'
import {checkRetry,reviewRetry,type RetrySnapshot} from '../ai/retry'
const retry=ref<RetrySnapshot>()
const props=defineProps<{book?:Book,books:Book[]}>()
const route=useRoute(),notifying=computed(()=>route.query.notice==='1')
const {busy,error,run}=useAction(),tasks=ref<S['TaskInfo'][]>([]),notices=ref<S['NotificationInfo'][]>([]),filter=ref('all')
const path=props.book?branch(props.book):''
const kinds:Record<string,string>={write:'单章写作',inline:'续写',review:'审稿',analyze_history:'旧稿分析',analysis:'旧稿分析',book_discussion:'新书策划对话',planning:'策划提案',extract:'提取记忆',study:'拆书',question:'问这本书',debug:'节点调试'}
const labels:Record<string,string>={pause:'暂停',resume:'继续任务',cancel:'取消任务',retry_node:'重试失败节点'}
const reasons:Record<string,string>={model_error:'模型服务拒绝了本次请求',waiting_for_worker:'等待后台接单',author_queue_limit:'定稿已保存，记忆提取未排入队列。请等排队任务少于 20 项后，在任务详情中重试。',author_worker_limit:'你已有 2 项任务正在运行，空出后会自动开始。',worker_limit:'站点的执行位已满，空出后会自动开始',site_restored:'站点刚完成恢复，请核对版本和授权后再继续',stale_revision:'原文已换版',external_forbidden:'外发授权已关闭',uncertain:'外部请求结果不明，请先核对服务商的记录。'}
const trace=ref<S['TraceEntry'][]>([])
const {task,monitor,reset,failure,act}=useTask(path,async detail=>{
 const rows=await list<S['TraceEntry']>(path+'/tasks/'+detail.id+'/trace')
 return ()=>{trace.value=rows;const row=tasks.value.find(t=>t.id===detail.id);if(row){row.status=detail.status;row.generation=detail.generation;row.queue_reason=detail.queue_reason;row.updated_at=detail.updated_at}}
})
const unread=computed(()=>notices.value.filter(n=>!n.read_at).length)
const rows=computed(()=>tasks.value.filter(t=>filter.value==='all'||(filter.value==='active'?['running','queued'].includes(t.status):['paused','awaiting_confirmation','uncertain','stale','failed'].includes(t.status))))
const work=(id:string|null)=>props.books.find(b=>b.id===id)
const kind=(k:string|null,ch:string|null)=>k==='review'?(ch?'单章审稿':'批量审稿'):k&&kinds[k]||'后台任务'
function destination(id:string,kind:string|null,ch:string|null,project?:string|null,study?:string|null){
 if(kind==='book_discussion')return '/new?mode=dialogue&discussion='+id
 if(study)return '/study/'+study+'?task='+id
 if(!project||!work(project))return ''
 const base='/book/'+project
 if(kind==='resource_organize')return '/library?book='+project
 if(kind==='debug')return '/models?tab=workflows'
 if(ch&&['write','inline','review'].includes(kind||''))return base+'/write/'+ch+'?task='+id+(kind==='review'?'&mode=review':'')
 const key=kind==='review'?'reviews':kind==='analyze_history'?'analysis':kind==='question'?'questions':kind==='planning'?'outlines':'facts'
 return base+'?tab='+key+'&task='+id
}
async function load(){
 const [jobs,items]=await Promise.all([path?list<S['TaskInfo']>(path+'/tasks'):[],list<S['NotificationInfo']>('/me/notifications')]);tasks.value=jobs;notices.value=items
 if(task.value)await monitor(task.value.id)
}
onMounted(()=>run(load))
function mark(n:S['NotificationInfo']){run(async()=>{const r=await api<S['ReadNotification']>('/me/notifications/'+n.id+'/read','POST',{});n.read_at=r.read_at})}
function confirmRetry(){
 const snapshot=retry.value
 if(!snapshot||busy.value)return
 retry.value=undefined
 run(async()=>{checkRetry(snapshot,task.value);await act('retry_node')})
}
function control(key:string){
 if(key==='retry_node')return run(async()=>{const snapshot=await reviewRetry(path,task.value!,undefined,trace.value);checkRetry(snapshot,task.value);retry.value=snapshot})
 if(key==='cancel'&&!confirm('确定取消这次任务？已完成的模型调用仍会计入统计。'))return
 if(key==='resume'&&!confirm('继续使用本次任务的模型与资料，可能产生新的调用。确认继续？'))return
 run(async()=>{await act(key)})
}
</script>
<template>
<nav class="tabs" aria-label="任务与通知">
  <RouterLink
    :aria-current="!notifying ? 'page' : undefined"
    :class="{active:!notifying}"
    :to="{path:'/tasks',query:{book:book?.id}}"
  >作品任务</RouterLink>
  <RouterLink
    :aria-current="notifying ? 'page' : undefined"
    :class="{active:notifying}"
    :to="{path:'/tasks',query:{notice:'1',book:book?.id}}"
  >站内通知 · {{unread}} 条未读</RouterLink>
  <button class="right" @click="run(load)" :disabled="busy"><RefreshCw/>刷新</button>
</nav>
<p v-if="error||failure" class="error" role="alert">{{error||failure}}</p>
<template v-if="notifying"><p v-if="!notices.length&&!busy" class="empty">暂无通知。</p>
<article v-for="n in notices" :key="n.id" class="card row wrap"><span class="spot" :class="{read:n.read_at}"><Check v-if="n.read_at"/><Clock v-else/></span>
<div><h3>{{kind(n.kind,n.chapter_id)}} · {{taskLabels[n.event_kind||'']||'任务更新'}}</h3><small>{{n.kind==='book_discussion'?'个人策划':n.study_id?'拆书资料':work(n.project_id)?.title||'原作品不可用'}}　{{new Date(n.created_at).toLocaleString()}}</small></div>
<div class="right wrap"><button v-if="!n.read_at" :disabled="busy" @click="mark(n)">标为已读</button><small v-else>已读</small>
<RouterLink v-if="destination(n.task_id,n.kind,n.chapter_id,n.project_id,n.study_id)" :to="destination(n.task_id,n.kind,n.chapter_id,n.project_id,n.study_id)">查看来源<ArrowRight/></RouterLink></div></article></template>
<template v-else><div class="row wrap"><button v-for="(v,k) in {all:'全部',active:'进行中',attention:'需要处理'}" :key="k" :class="['outline tiny',{chosen:filter===k}]" @click="filter=k">{{v}}</button></div>
<p class="empty" v-if="!rows.length&&!busy">当前没有符合条件的任务。</p>
<article v-for="t in rows" :key="t.id" class="card stack"><div class="row wrap"><span class="badge">{{taskLabels[t.status]||t.status}}</span><strong>{{kind(t.kind,t.chapter_id)}}</strong><small>{{new Date(t.updated_at).toLocaleString()}}</small><div class="right wrap"><button @click="task?.id===t.id?reset():run(()=>monitor(t.id))" :disabled="busy">{{task?.id===t.id?'收起详情':'任务详情'}}</button><RouterLink :to="destination(t.id,t.kind,t.chapter_id,book?.id)">查看来源<ArrowRight/></RouterLink></div></div>
<p v-if="t.status==='uncertain'">{{reasons.uncertain}}</p><p v-else-if="t.queue_reason">{{reasons[t.queue_reason]||'请回到来源页面核对任务状态'}}</p>
<div v-if="task?.id===t.id" class="panel stack"><div class="row between wrap"><h3>第 {{task.generation}} 次执行</h3><small>已记录 {{task.last_seq}} 条事件</small></div>
<p v-if="task.status==='paused'&&!task.allowed_actions.includes('resume')">外部请求尚未确认，请先核对服务商记录。系统不会自动重发。</p>
<Trace :task="task" :rows="trace"/>
<p v-if="task.waiting">等待作者确认，请回到写作台核对内容。</p>
<div class="row wrap" v-if="task.allowed_actions.length"><template v-for="k in task.allowed_actions" :key="k"><button class="outline" :disabled="busy" v-if="labels[k]" @click="control(k)">{{labels[k]}}</button></template></div></div></article></template>
<RetryReview v-if="retry" :snapshot="retry" :busy="busy" @close="retry=undefined" @confirm="confirmRetry"/>
</template>
<style scoped>.read{background:#e8e7df;color:#758276}.right{flex-shrink:0}.tabs{max-width:100%}.panel{gap:8px}@media(max-width:480px){.tabs{gap:14px;font-size:13px}.card{gap:14px}.card .right{width:100%;justify-content:flex-end}}</style>
