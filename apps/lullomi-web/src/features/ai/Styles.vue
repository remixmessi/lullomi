<script setup lang="ts">
import {ref,computed,onMounted} from 'vue'
import {api,list,useAction,type S,type Book} from '../../shared/http'
const {error,busy,run}=useAction(),books=ref<Book[]>([]),book=ref(''),scene=ref('general'),text=ref(''),proposals=ref<S['StyleProposalInfo'][]>([]),styles=ref<S['StyleInfo'][]>([]),index=ref(0)
const proposal=computed(()=>proposals.value[index.value]),status:Record<string,string>={approved:'已授权',revoked:'已撤销',pending:'待审核',rejected:'已拒绝'}
const url=computed(()=>'/projects/'+book.value+'/style-profiles')
const savedScene = ref(scene.value)
function allowLeave() {
  const dirty = text.value || scene.value !== savedScene.value
  return !dirty || confirm('文风有未保存的修改，确定离开吗？')
}
defineExpose({ allowLeave })
async function load(){
 const selectedId=proposal.value?.id;proposals.value=(await list<S['StyleProposalInfo']>('/style-proposals')).filter(s=>s.status==='pending');index.value=Math.max(0,proposals.value.findIndex(s=>s.id===selectedId))
 styles.value=book.value?await list(url.value):[]
}
onMounted(()=>run(async()=>{books.value=await list('/projects');book.value=books.value[0]?.id||'';await load()}))
function decide(decision: string) {
  run(async () => {
    const submitted = { decision, project_id: book.value || null, scene: scene.value }
    await api('/style-proposals/' + proposal.value.id + '/decisions', 'POST', submitted)
    if (decision === 'approve') savedScene.value = submitted.scene
    await load()
  })
}
function approve(id:string,decision:string){run(async()=>{await api(url.value+'/'+id+'/approve','POST',{decision});await load()})}
function create() {
  run(async () => {
    const submitted = { method_text: text.value, scene: scene.value }
    await api(url.value, 'POST', submitted)
    savedScene.value = submitted.scene
    if (text.value === submitted.method_text) text.value = ''
    await load()
  })
}
</script>
<template>
<p v-if="error" class="error">{{error}}</p><div class="grid"><section class="card stack"><h2>待审核文风 · {{proposals.length}}</h2><template v-if="proposal"><select v-if="proposals.length>1" v-model="index" aria-label="待审候选"><option v-for="(p,i) in proposals" :key="p.id" :value="i">{{p.method_text.slice(0,32)}}</option></select><article class="prose">{{proposal.method_text}}</article><p>仅授权这段摘编。拆书原文、原书人物和设定不会作为文风内容发送。</p><button @click="decide('reject')" class="danger" :disabled="busy">拒绝候选</button></template><p v-else>暂无待审摘编。可从拆书报告摘编写法，或手动建立个人文风。</p><RouterLink to="/study">我的拆书</RouterLink></section>
<section class="card stack"><h2>应用范围</h2><label>指定作品<select v-model="book" @change="run(load)" :disabled="busy"><option v-for="b in books" :key="b.id" :value="b.id">{{b.title}}</option></select></label><label>适用场景<input v-model.trim="scene" maxlength="100" placeholder="填写场景名称"></label><small>general 为通用场景。仅在本章资料中选择相同场景后才可引用。</small><button v-if="proposal" class="primary" @click="decide('approve')" :disabled="busy||!book||!scene">确认并授权</button><RouterLink v-if="!books.length" to="/new">新建作品</RouterLink></section></div>
<details class="card"><summary>手动添加文风</summary><div class="stack"><label>写作方法<textarea rows="4" v-model.trim="text"/></label><button class="outline right" :disabled="busy||!book||!scene||!text" @click="create">保存待审核文风</button></div></details>
<h2>本书文风</h2><section v-for="s in styles" :key="s.id" class="card stack"><header class="row"><h3>{{s.scene==='general'?'通用场景':s.scene}}</h3><small>第 {{s.version}} 版</small><span class="badge right">{{status[s.approval]}}</span></header><p class="prose">{{s.method_text}}</p><div class="row right"><button v-if="s.approval==='pending'" :disabled="busy" @click="approve(s.id,'reject')">拒绝</button><button v-if="s.approval==='pending'" :disabled="busy" @click="approve(s.id,'approve')">批准使用</button><button v-if="s.approval==='approved'" class="danger" :disabled="busy" @click="approve(s.id,'revoke')">撤销授权</button></div></section>
</template>
