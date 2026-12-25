<script setup lang="ts">
import {ref,computed,onMounted,watch,nextTick} from 'vue'
import {BookOpen,Search} from '@lucide/vue'
import {useRoute} from 'vue-router'
import Modal from '../../shared/Modal.vue'
import {api,branch,chapter,list,profiles,Problem,taskLabels,useAction,type Chapter,type S} from '../../shared/http'
import {useTask} from './useTask'
const props=defineProps<{book:S['BookSettings'],chapters:Chapter[]}>()
const b=branch(props.book),url=b+'/questions',{busy,run,error}=useAction()
const route=useRoute()
const question=ref(''),through=ref(props.chapters.at(-1)?.id||''),person=ref(''),model=ref(''),models=ref<Awaited<ReturnType<typeof profiles>>>([]),people=ref<S['EntityInfo'][]>([])
const plan=ref<S['QuestionPlan']>(),result=ref<S['AnswerResult']>(),saved=ref(false),quote=ref<{title:string,before:string,match:string,after:string}>()
const title=(id:string)=>props.chapters.find(c=>c.id===id)?.title
const connection=computed(()=>models.value.find(m=>m.id===model.value))
const payload=computed(()=>({through_chapter_id:through.value,viewpoint_id:person.value||null,question:question.value,model_profile_id:model.value||null}))
let request='',questionId=''
const {monitor,task,reset,failure}=useTask(b,async t=>{
 const answer=t.status==='completed'?await api<S['AnswerResult']>(url+'/'+questionId):undefined
 return ()=>result.value=answer
})
watch(payload,()=>{reset();result.value=undefined;plan.value=undefined;saved.value=false;error.value=''})
onMounted(()=>run(async()=>{
 [models.value,people.value]=await Promise.all([profiles(),list<S['EntityInfo']>(b+'/entities')])
 if(route.query.task){
 const row=await api<S['AnswerResult']>(b+'/tasks/'+encodeURIComponent(String(route.query.task))+'/answer')
 questionId=row.question_id;question.value=row.question;through.value=row.through_chapter_id;person.value=row.viewpoint_id||''
 await nextTick()
 if(row.status==='completed')result.value=row
 else await monitor(row.task_id)
 }
}))
function preview(){run(async()=>{
 reset();result.value=undefined;saved.value=false;request=crypto.randomUUID()
 plan.value=await api(url+'/preview','POST',payload.value)
})}
function ask(){run(async()=>{
 const answer=await api<S['AnswerResult']>(url,'POST',{...payload.value,preview_id:plan.value!.preview_id},undefined,request).catch(e=>{
   if(e instanceof Problem && e.code==='stale_question')plan.value=undefined
   throw e
 })
 plan.value=undefined;questionId=answer.question_id
 if(answer.status==='completed')result.value=answer
 else await monitor(answer.task_id)
})}
function inspect(row:S['AnswerResult']['evidence'][number]){run(async()=>{
 const answer=await api<S['AnswerResult']>(url+'/'+questionId)
 if(!answer.evidence.some(e=>e.id===row.id))throw Error('依据已变化，请重新提问。')
 const source=await api<S['RevisionDetail']>(chapter(props.book,row.chapter_id)+'/revisions/'+row.revision_id)
 const chars=Array.from(source.content_json.find(p=>p.id===row.paragraph_id)?.text||'')
 const match=chars.slice(row.range_start,row.range_end).join('');if(match!==row.quote)throw Error('未能核对引文。')
 quote.value={title:title(row.chapter_id)||'原文证据',before:chars.slice(0,row.range_start).join(''),match,after:chars.slice(row.range_end).join('')}
})}
function save(){run(async()=>{await api(url+'/'+questionId+'/notes','POST',{title:question.value,body:[result.value!.answer,...result.value!.evidence.map(e=>title(e.chapter_id)+' · '+e.quote)].join('\n')});saved.value=true})}
</script>
<template>
<section class="landscape stack"><h2>{{person?'这个人此时知道多少？':'从定稿中查找答案'}}</h2><p>截至《{{title(through)||'未选章节'}}》</p></section>
<p v-if="error||failure" class="error" role="alert">{{error||failure}}</p>
<form class="grid two" @submit.prevent="preview"><fieldset class="card stack" :disabled="busy">
<label>我的问题<textarea v-model.trim="question" maxlength="500" rows="4" required placeholder="请输入问题或原文关键词"/></label>
<div class="grid"><label>截止章节<select v-model="through"><option v-for="(c,i) in chapters" :key="c.id" :value="c.id">第 {{i+1}} 章　{{c.title}}</option></select></label>
<label>视角<select v-model="person"><option value="">读者视角</option><option v-for="e in people" :value="e.id" :key="e.id">{{e.name}}</option></select></label></div>
<label>回答方式<select v-model="model"><option value="">仅查原文，不使用模型</option><option v-for="m in models" :key="m.id" :value="m.id" :disabled="!book.external_allowed">{{m.title}}</option></select></label>
<button class="primary right" :disabled="!through||!question"><Search/>预览提问范围</button></fieldset>
<section class="panel stack"><h3>本次查询</h3><p>第 1 章至第 {{chapters.findIndex(c=>c.id===through)+1}} 章，只读当前有效的定稿。</p><p v-if="person">限于此人当时已知、且仍有依据的事实引文。</p><p>{{connection?'将问题与检索片段发往 '+connection.endpoint:'在本站查找原文，多个关键词用空格分隔。'}}</p><RouterLink :to="'/search?book='+book.id"><BookOpen/>搜索草稿全文</RouterLink></section></form>
<section v-if="task&&!result" class="panel row between"><strong>{{taskLabels[task.status]}}</strong><button @click="run(()=>monitor(task!.id))">刷新结果</button></section>
<section v-if="result" class="card stack"><h2>{{result.unknown?'暂时无法确认':result.answer}}</h2>
<p v-if="result.unknown">当前范围没有可核实的引文。可以换用原文关键词，或调整截止章节与视角。</p>
<template v-else><div class="row rule wrap" v-for="e in result.evidence" :key="e.id"><small>{{title(e.chapter_id)}}</small><strong>{{e.quote}}</strong><button type="button" class="right" @click="inspect(e)" :disabled="busy">查看原文</button></div>
<p v-if="saved">已保存到创作资源</p><button v-else class="outline right" @click="save" :disabled="busy">保存为手记</button></template></section>
<Modal v-if="plan" title="确认查询范围" @close="plan=undefined;error='' ">
 <div class="stack">
  <p>截至《{{title(through)}}》，可引用 {{plan.sources.length}} 份定稿。</p>
  <strong>{{question}}</strong>
  <div v-if="plan.target" class="panel stack target">
   <p><strong>{{plan.target.model_name}}</strong> · {{plan.target.endpoint}}</p>
   <p>上下文窗口 {{plan.target.settings.context_window ?? '未设置'}} · 最大输出 {{plan.target.settings.max_tokens ?? '未设置'}}</p>
   <p>原生联网搜索{{plan.target.settings.native_web_search?'开启':'关闭'}} · Fast 模式{{plan.target.settings.fast_mode?'开启':'关闭'}}</p>
   <small v-if="plan.target.settings.native_web_search || plan.target.settings.fast_mode">联网搜索或 Fast 模式可能产生额外费用。</small>
  </div>
  <p v-else>仅检索，不调用模型</p>
  <p v-if="error" class="error">{{error}}</p>
  <button class="primary" @click="ask" :disabled="busy">{{model?'确认提问':'确认查询'}}</button>
 </div>
</Modal>
<Modal v-if="quote" :title="quote.title" @close="quote=undefined"><article class="prose">{{quote.before}}<mark>{{quote.match}}</mark>{{quote.after}}</article></Modal>
</template>
<style scoped>.landscape{padding:34px 42px}.landscape>*{max-width:60%;color:var(--ink)}fieldset{margin:0;min-width:0}.target{overflow-wrap:anywhere}</style>
