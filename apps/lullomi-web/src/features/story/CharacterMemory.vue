<script setup lang="ts">
import {computed,ref} from 'vue'
import {Plus} from '@lucide/vue'
import Modal from '../../shared/Modal.vue'
import {api,branch,list,type Book,type Chapter,type S,useAction} from '../../shared/http'
const props=defineProps<{book:Book,person:S['EntityInfo'],chapters:Chapter[]}>()
const b=branch(props.book),u=b+'/entities/'+props.person.id
const {error,busy,run}=useAction()
const tabs=['人物档案','历史状态','角色所知'] as const
const tab=ref<typeof tabs[number]>('人物档案'), open=ref(false)
const facts=ref<S['FactInfo'][]>([]),known=ref<S['CharacterKnowledge'][]>([]),states=ref<S['StateHistory']['states']>([]),sources=ref<S['FactEvidence'][]>([])
const fact=ref(''),chapter=ref(''),belief=ref('known'),source=ref(''),title=ref(''),value=ref(''),from=ref<number|string>(1),until=ref<number|string>('')
const beliefs:Record<string,string>={known:'知晓',suspected:'怀疑',mistaken:'误信'}
const isState=computed(()=>tab.value==='历史状态')
const chapterName=(id:string)=>props.chapters.find(c=>c.id===id)?.title
const factText=computed(()=>new Map(facts.value.map(f=>[f.id,f.body])))
async function refresh(){
 const [all,knowledge,history]=await Promise.all([list<S['FactInfo']>(b+'/facts?status=accepted'),list<S['CharacterKnowledge']>(u+'/knowledge'),api<S['StateHistory']>(u+'/state')])
 facts.value=all;known.value=knowledge;states.value=history.states
}
function choose(k:typeof tabs[number]){tab.value=k;error.value='';if(k!=='人物档案')run(refresh)}
function create(){error.value='';open.value=true;fact.value=chapter.value=source.value=title.value=value.value='';belief.value='known';sources.value=[];from.value=1;until.value=''}
function selectFact(){sources.value=[];source.value='';if(isState.value&&fact.value)run(async()=>{sources.value=await list(b+'/facts/'+fact.value+'/sources');source.value=sources.value[0]?.id||''})}
function save(){run(async()=>{
 if(isState.value){
 if(props.person.locked)throw Error('请先解除人物锁定。')
 if(until.value!==''&&Number(until.value)<=Number(from.value))throw Error('结束时刻须晚于起始时刻。')
 await api(u+'/state','POST',{source_id:source.value,title:title.value,state_json:{[title.value]:value.value},valid_from:Number(from.value),valid_to:until.value===''?null:Number(until.value)})
 }else await api(u+'/knowledge','POST',{fact_id:fact.value,learned_at:chapter.value,belief:belief.value})
 open.value=false;await refresh()
})}
</script>
<template>
<div class="tabs"><button v-for="k in tabs" :key="k" :class="{active:k===tab}" :disabled="busy" @click="choose(k)">{{k}}</button></div>
<slot v-if="tab==='人物档案'"/>
<template v-else>
<div class="row wrap between"><p>{{isState?'按故事时间排列，只保留有定稿依据的状态。':'记录人物从哪一章起知道或相信这件事。'}}</p><button class="outline tiny" :disabled="busy||!facts.length||(isState?person.locked:!chapters.length)" @click="create"><Plus/>{{isState?'记录状态':'记录认知'}}</button></div>
<p v-if="!open&&error" class="error" role="alert">{{error}}</p>
<template v-else-if="!busy"><small v-if="isState&&person.locked">人物已锁定，解锁后可新增状态。</small>
<small v-if="!facts.length">请先在「记忆与来源」中确认一条记忆。</small>
<template v-if="isState"><p v-if="!states.length">暂无有效状态</p><div class="rule stack" v-for="s in states" :key="s.id"><small>故事时间 {{s.valid_from}} 起 · {{s.valid_to===null?'持续有效':'至 '+s.valid_to+' 前'}}</small><div v-for="(v,key) in s.state_json" :key="key"><h3>{{key}}</h3><p class="prose">{{v}}</p></div></div></template>
<template v-else><p v-if="!known.length">暂无有效认知</p><div class="rule" v-for="row in known" :key="row.id"><div class="row"><span class="badge">{{beliefs[row.belief]}}</span><small>{{chapterName(row.learned_at)}}</small></div><p class="prose">{{factText.get(row.fact_id)}}</p></div></template></template>
</template>
<Modal v-if="open" :title="person.name+' · '+(isState?'记录状态':'记录认知')" @close="!busy&&(open=false)">
<form class="stack" @submit.prevent="save">
<label>已确认记忆<select v-model="fact" required :disabled="busy" @change="selectFact"><option value="">选择记忆</option><option v-for="f in facts" :key="f.id" :value="f.id">{{f.body}}</option></select></label>
<template v-if="isState"><label v-if="sources.length">定稿依据<select v-model="source" required><option v-for="s in sources" :key="s.id" :value="s.id">{{chapterName(s.chapter_id)}} · {{s.quote}}</option></select></label><p v-else-if="fact&&!busy">这条记忆没有定稿依据，请选择关联了原文的记忆。</p>
<label>状态名称<input required maxlength="300" placeholder="例如，所在地点" v-model.trim="title"></label><label>状态描述<textarea rows="3" required v-model.trim="value"/></label><div class="grid"><label>起始时刻<input type="number" required v-model.number="from"></label><label>结束时刻（不含）<input type="number" v-model.number="until" placeholder="留空则持续有效"></label></div></template>
<template v-else><label>获知章节<select v-model="chapter" required><option value="">选择章节</option><option v-for="c in chapters" :key="c.id" :value="c.id">{{c.title}}</option></select></label><label>认知程度<select v-model="belief"><option v-for="(name,k) in beliefs" :key="k" :value="k">{{name}}</option></select></label></template>
<p v-if="error" role="alert" class="error">{{error}}</p><button class="primary right" :disabled="busy||!fact||(isState?!source||!title||!value:!chapter)">{{isState?'保存状态':'保存认知'}}</button>
</form></Modal>
</template>
<style scoped>.rule{padding-top:16px}.tabs{flex-wrap:wrap}select{max-width:100%}</style>
