<script setup lang="ts">
import {computed,ref,onMounted,watch} from 'vue'
import {useRoute} from 'vue-router'
import {ArrowUp,ArrowDown,History,Plus,RefreshCw,Lock,Trash2} from '@lucide/vue'
import {branch,chapter,api,list,useAction,type Draft,type Chapter,type S} from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import {names,occurrences,splitDraft,type Kind} from './operations'
const props=defineProps<{book:S['BookSettings']}>()
const emit=defineEmits<{updated:[Chapter[]]}>()
const b=branch(props.book),url=b+'/chapter-operations',base='/book/'+props.book.id,{run,error,busy}=useAction()
const categories:Record<string,string>={body:'正文',prologue:'序章',epilogue:'尾声',extra:'番外'}
const labels:Record<string,string>={...names,import:'导入',undo:'撤销'}
const chapters=ref<Chapter[]>([]),order=ref(0),volumes=ref<S['VolumeInfo'][]>([]),vol=ref(''),picked=ref<string[]>([]),kind=ref<Kind>(useRoute().query.operation==='replace'?'replace':'move'),heading=ref(''),category=ref('body'),volumeTitle=ref('')
const notice=ref(''),mode=ref(''),op=ref<S['EditPreview']>(),history=ref<S['ChapterOperationInfo'][]>([]),undo=ref<S['UndoPreview']>(),target=ref(''),key=ref('')
const find=ref(''),replacement=ref(''),offset=ref(1),drafts=ref<Record<string,Draft>>({}),ordered=ref<string[]>([]),hits=ref<Record<string,ReturnType<typeof occurrences>>>({}),locked=ref<string[]>([]),checked=ref(false)
const title=(id:string)=>chapters.value.find(c=>c.id===id)?.title||'历史章节'
const volumeName=(id:string|null)=>volumes.value.find(v=>v.id===id)?.title||'未分卷'
const selected=computed(()=>chapters.value.filter(c=>picked.value.includes(c.id)))
const part=computed(()=>kind.value==='split'&&selected.value[0]?splitDraft(drafts.value[selected.value[0].id]?.plain_text||'',offset.value):undefined)
const total=computed(()=>Object.values(hits.value).flat().length)
const replacements=computed(()=>Object.values(hits.value).flat().filter(x=>x.selected).length)
const ids=computed(()=>kind.value==='reorder'?ordered.value:selected.value.filter(c=>kind.value!=='replace'||hits.value[c.id]?.some(hit=>hit.selected)).map(c=>c.id))
const allowed=computed(()=>{
 if(!ids.value.length||busy.value)return false
 switch(kind.value){
  case 'replace':return checked.value&&find.value!==replacement.value&&replacements.value>0
  case 'split':return ids.value.length===1&&part.value&&heading.value&&!locked.value.length
  case 'merge':return ids.value.length>=2&&checked.value&&!locked.value.length
  case 'rename':return !!heading.value
  case 'reorder':return ids.value.some((id,i)=>id!==selected.value[i]?.id)
  default:return true
 }
})
function reset(){checked.value=false;hits.value={};locked.value=[];drafts.value={};ordered.value=selected.value.map(c=>c.id);notice.value=''}
watch([kind,picked,find],reset,{flush:'sync'})
async function load(){
 const page=await api<S['Chapters']>(b+'/chapters?limit=200');order.value=page.order_version
 chapters.value=page.next_cursor===null?page.items:await list(b+'/chapters');volumes.value=await list(b+'/volumes');picked.value=[];emit('updated',chapters.value)
}
onMounted(()=>run(load))
function choose(k:Kind){kind.value=k;reset();error.value='';heading.value=k==='rename'?'第{n}章':'';if(['split','merge'].includes(k))inspect()}
function inspect(){run(async()=>{
 reset();const rows=[...selected.value];const search=find.value
 // Limit concurrent requests on low-power deployments. Only keep excerpts for replacements.
 for(let i=0;i<rows.length;i+=4)await Promise.all(rows.slice(i,i+4).map(async c=>{
  const path=chapter(props.book,c.id)
  const [draft,locks]=await Promise.all([api<Draft>(path+'/draft'),api<S['ProtectedTextPage']>(path+'/protected-ranges?limit=1')])
  if(locks.items.length)locked.value.push(c.id)
  if(kind.value==='replace'){
    if(!locks.items.length)hits.value[c.id]=occurrences(draft.plain_text,search)
    drafts.value[c.id]={...draft,plain_text:'',content_json:[]}
  }else drafts.value[c.id]=draft
 }))
 checked.value=true
})}
function move(i:number,n:number){const rows=ordered.value;rows.splice(i+n,0,...rows.splice(i,1))}
function renamed(i:number){return heading.value.replaceAll('{n}',String(i+1))}
function preview(){run(async()=>{
 const data:Record<string,unknown>={kind:kind.value,chapter_ids:ids.value,order_version:order.value}
 if(checked.value)data.etags=Object.fromEntries(ids.value.map(id=>[id,drafts.value[id]!.etag]))
 switch(kind.value){
  case 'split':Object.assign(data,{offset:offset.value,title:heading.value});break
  case 'rename':data.title=heading.value;break
  case 'classify':data.chapter_kind=category.value;break
  case 'move':data.volume_id=vol.value||null;break
  case 'replace':Object.assign(data,{find:find.value,replacement:replacement.value,occurrences:Object.fromEntries(ids.value.map(id=>[id,hits.value[id]!.flatMap((x,i)=>x.selected?[i]:[])]))});break
 }
 op.value=await api(url+'/preview','POST',data);mode.value='批量调整预览';key.value=crypto.randomUUID()
})}
function commit(){run(async()=>{
 const reversing=mode.value==='撤销预览'
 if(reversing)await api(url+'/'+target.value+'/undo','POST',{},undefined,key.value)
 else await api(url+'/'+op.value!.id+'/commit','POST',{preview:op.value!.preview},undefined,key.value)
 mode.value='';kind.value='move';await load();notice.value=reversing?'已撤销操作':'批量调整已保存'
})}
function removeChapter(){
 const item=selected.value[0]
 if(!item||selected.value.length!==1||!confirm('将《'+item.title+'》移入回收站？正文与版本会保留，关联的定稿证据需重新核对。'))return
 run(async()=>{
  await api(chapter(props.book,item.id),'DELETE',undefined,'"'+order.value+'"')
  await load()
  notice.value='《'+item.title+'》已移入回收站。'
 })
}
function records(){run(async()=>{history.value=await list(url);mode.value='操作记录'})}
function checkUndo(id:string){run(async()=>{undo.value=await api(url+'/'+id+'/undo-preview','POST',{});target.value=id;key.value=crypto.randomUUID();mode.value='撤销预览'})}
function newVolume(){run(async()=>{const result=await api<S['VolumeInfo']>(b+'/volumes','POST',{title:volumeTitle.value,sort_key:volumes.value.length+1});await load();vol.value=result.id;mode.value='';volumeTitle.value=''})}
</script>
<template>
<header class="row wrap"><strong>共 {{chapters.length}} 章</strong><RouterLink :to="'/import?book='+book.id">追加旧稿</RouterLink><RouterLink to="/trash?kind=chapter"><Trash2/>章节回收站</RouterLink><button @click="records" :disabled="busy"><History/>操作记录</button><button class="right" @click="run(load)" :disabled="busy"><RefreshCw/>刷新目录</button><RouterLink class="outline" :to="base+'/write'">返回写作台</RouterLink></header>
<p v-if="notice" role="status" class="panel">{{notice}}</p><p v-if="error&&!mode" role="alert" class="error">{{error}}</p>
<fieldset class="grid directory" :disabled="busy">
<section class="card stack"><header class="row between"><h2>章节目录</h2><button @click="picked=picked.length===chapters.length?[]:chapters.map(c=>c.id)">{{picked.length===chapters.length?'取消全选':'全选章节'}}</button></header>
<div class="scroll"><template v-for="(c,i) in chapters" :key="c.id"><h3 v-if="c.volume_id!==chapters[i-1]?.volume_id">{{volumeName(c.volume_id)}}</h3><label class="row rule"><input type="checkbox" v-model="picked" :value="c.id"><i>{{String(i+1).padStart(2,'0')}}</i><span class="cut">{{c.title}}</span><span class="badge right">{{categories[c.chapter_kind]}}</span></label></template></div>
<button @click="mode='新建分卷'"><Plus/>新建分卷</button></section>
<section class="card stack arrange"><h2>整理选中章节 · {{selected.length}} 章</h2>
<div class="row wrap"><button v-for="(name,k) in names" :key="k" @click="choose(k)" :class="[kind===k?'primary':'outline','tiny']" :disabled="k==='split'?selected.length!==1:k==='merge'&&selected.length<2">{{name}}</button></div>
<label v-if="kind==='move'">移至分卷<select v-model="vol"><option value="">未分卷</option><option v-for="v in volumes" :key="v.id" :value="v.id">{{v.title}}</option></select></label>
<label v-if="kind==='classify'">章节类型<select v-model="category"><option v-for="(n,k) in categories" :key="k" :value="k">{{n}}</option></select></label>
<label v-if="kind==='rename'">改名规则<input v-model.trim="heading" maxlength="180"><small>用 {n} 代表选中章节的顺序号，从 1 开始。</small></label>
<template v-if="kind==='reorder'"><p>仅调整选中的位置，其余章节不动。</p><div class="scroll"><div class="row rule" v-for="(id,i) in ordered" :key="id">{{title(id)}}<button class="right" title="上移" :disabled="i===0" @click="move(i,-1)"><ArrowUp/></button><button title="下移" :disabled="i===ordered.length-1" @click="move(i,1)"><ArrowDown/></button></div></div></template>
<template v-if="kind==='split'"><label>新章节标题<input v-model.trim="heading" maxlength="200"></label><label>在第几字后拆分<input type="number" min="1" v-model.number="offset"></label><div v-if="part" class="prose scroll">{{part[0]}}<hr>{{part[1]}}</div><p v-else>选择一章并在正文中间拆分，换行计作一个字。</p></template>
<template v-if="kind==='merge'"><p>按目录顺序合并到《{{selected[0]?.title}}》，其余选中章会移出目录。请核对涉及的定稿与引用。</p><div class="scroll"><div class="rule" v-for="c in selected" :key="c.id"><strong>{{c.title}}</strong><span v-if="drafts[c.id]?.final_id" class="badge">有定稿</span><p class="prose">{{drafts[c.id]?.plain_text}}</p></div></div></template>
<template v-if="kind==='replace'"><label>查找文字<input v-model="find"></label><label>替换为<input v-model="replacement" placeholder="留空时删除已勾选的文字"></label><button class="outline" @click="inspect" :disabled="!find||!selected.length">逐处核对</button>
<div v-if="checked" class="stack"><div class="row between"><strong>匹配 {{total}} 处</strong><small>已选 {{replacements}} 处</small></div>
<div class="scroll"><template v-for="(c,n) in chapters" :key="c.id"><strong v-if="hits[c.id]?.length">{{c.title}}</strong><label class="row rule" v-for="(x,i) in hits[c.id]" :key="i"><input type="checkbox" v-model="x.selected" :aria-label="'第 '+(n+1)+' 章第 '+(i+1)+' 处'"><span>{{x.before}}<del>{{find}}</del><ins>{{replacement}}</ins>{{x.after}}</span></label></template></div></div></template>
<p v-for="id in locked" :key="id" class="row"><Lock/>{{title(id)}} 含保护文字，{{kind==='replace'?'已排除':'暂不能调整'}}。</p>
<p v-if="!checked&&['merge','split'].includes(kind)"><button @click="inspect">重新读取选中章节</button></p>
<div class="row wrap"><button class="danger" :disabled="selected.length!==1" @click="removeChapter" title="选择一章后移入回收站"><Trash2/>移入回收站</button><button class="primary right" :disabled="!allowed" @click="preview">预览批量调整</button></div>
</section></fieldset>
<Modal v-if="mode" :title="mode" @close="mode='';error=''">
<div class="stack"><p v-if="error" role="alert" class="error">{{error}}</p>
<form class="stack" v-if="mode==='新建分卷'" @submit.prevent="newVolume"><label>分卷标题<input v-model.trim="volumeTitle" required></label><button class="primary" :disabled="busy||!volumeTitle">创建分卷</button></form>
<template v-if="mode==='操作记录'"><p v-if="!history.length">还没有批量调整记录。</p><div v-for="h in history" :key="h.id" class="rule"><div class="row between"><strong>{{labels[h.kind]}} · {{h.affected_ids.length}} 章</strong><button v-if="!h.inverse_of" @click="checkUndo(h.id)" :disabled="busy">预览撤销</button></div><small>{{new Date(h.created_at).toLocaleString()}}</small></div></template>
<template v-if="mode==='撤销预览'&&undo"><p v-if="!undo.can_undo">目录或稿件有新变化，不能撤销此操作。</p><p v-else>将恢复本次操作前的目录与草稿，涉及 {{undo.affected_ids.length}} 章。</p><p>{{undo.affected_ids.map(title).join('、')}}</p><button class="primary" :disabled="busy||!undo.can_undo" @click="commit">确认撤销</button></template>
<template v-if="mode==='批量调整预览'&&op"><h3>{{names[kind]}} · {{ids.length}} 章</h3><p v-if="kind==='replace'">将“{{find}}”替换为“{{replacement}}”，只处理选中位置。</p><p v-if="kind==='merge'">合并到《{{title(ids[0]!)}}》，后续选中章节将移出目录。</p>
<div class="scroll"><div v-for="(id,i) in ids" :key="id" class="row rule between"><span>{{title(id)}}</span><strong>{{kind==='rename'?renamed(i):kind==='classify'?categories[category]:kind==='move'?volumeName(vol):kind==='replace'?hits[id]!.filter(x=>x.selected).length+' 处':kind==='split'?'第 '+offset+' 字后另起《'+heading+'》':(i+1)+' / '+ids.length}}</strong></div></div><p>将保留修改前快照。确认前版本变化会暂停整批操作。</p>
<button class="primary" :disabled="busy" @click="commit">{{kind==='replace'?'确认替换 '+replacements+' 处':kind==='split'?'确认拆分':kind==='merge'?'确认合并':'确认调整'}}</button></template></div></Modal>
</template>
<style scoped>.directory{border:0;margin:0;padding:0}.arrange{background:#e0e6d7}.scroll{max-height:54vh}.arrange .scroll{max-height:30vh}.badge{flex:none}.rule{overflow-wrap:anywhere}.rule i{font:italic 20px var(--serif);color:var(--primary)}.scroll h3{margin:12px auto}ins,del{padding:1px 3px;background:#c6debd;color:#164631}del{background:#efcaba;color:#903a23}.arrange .row{gap:8px}</style>
