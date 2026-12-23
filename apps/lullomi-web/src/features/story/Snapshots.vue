<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {Archive,ShieldCheck,Upload} from '@lucide/vue'
import {api,branch,list,type S,type Book,useAction} from '../../shared/http'
import {copies,session} from '../../shared/session'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{book:Book}>()
const emit=defineEmits<{restored:[]}>()
const user=session(),base=branch(props.book),url=base+'/snapshots'
const {busy,error,run}=useAction(),tab=ref('导出作品'),snapshots=ref<S['SnapshotInfo'][]>([]),target=ref<S['SnapshotInfo']>(),diff=ref<S['SnapshotDiff']>(),notice=ref(''),pending=ref(false),key=ref('')
const labels={chapters:'正文与其他章节',finals:'定稿章节',volumes:'分卷',accepted:'已确认记忆',entities:'人物与实体',worlds:'世界设定',outlines:'大纲节点'}
const groups={removed:'从当前目录移除',restored:'重新加入',changed:'正文、定稿或编排变化'}
const visible=computed(()=>snapshots.value.filter(s=>s.reason==='before_restore'||(tab.value==='整书备份'&&s.reason==='manual')))
const time=(row:S['SnapshotInfo'])=>new Date(row.created_at).toLocaleString()
function name(id:string){const pair=diff.value!.titles[id];if(pair.current&&pair.target&&pair.current!==pair.target)return pair.current+' → '+pair.target;return pair.current||pair.target}
async function load(){snapshots.value=await list(url)}
onMounted(()=>run(load))
async function check(){pending.value=!!await copies.where('owner').equals(user.me!.id).filter(r=>r.path.startsWith(base+'/')).count()}
function create(){run(async()=>{notice.value='';await check();if(pending.value)return;await api(url,'POST',{});notice.value='整书备份已创建';await load()})}
function preview(row:S['SnapshotInfo']){run(async()=>{notice.value='';await check();if(pending.value)return;const result=await api<S['SnapshotDiff']>(url+'/'+row.id+'/preview','POST',{});diff.value=result;target.value=row;key.value=crypto.randomUUID()})}
function restore(){run(async()=>{
 await check();if(pending.value){target.value=undefined;return}
 await api<S['SnapshotRestored']>(url+'/'+target.value!.id+'/restore','POST',{preview:diff.value!.preview},undefined,key.value)
 target.value=undefined;tab.value='恢复记录';notice.value='整书已恢复，操作前的版本已单独保存。';emit('restored');await load()
})}
</script>
<template>
<div class="tabs"><button v-for="k in ['导出作品','整书备份','恢复记录']" :key="k" :class="{active:tab===k}" @click="tab=k;notice=''">{{k}}</button></div>
<slot v-if="tab==='导出作品'"/>
<template v-else>
<p v-if="notice" class="panel" role="status">{{notice}}</p><p v-if="pending" class="error">本机还有未同步稿件，请先到<RouterLink to="/devices">设备与离线</RouterLink>核对。</p>
<div class="row wrap between"><p class="row"><ShieldCheck/>{{tab==='整书备份'?'备份保存在服务器，包含已同步的卷章、设定、大纲和记忆。':'这里保留每次整书恢复前的版本。'}}</p><button v-if="tab==='整书备份'" class="primary" :disabled="busy" @click="create"><Archive/>创建整书备份</button></div>
<div class="card stack"><p v-if="!visible.length&&!busy">暂无{{tab}}</p><div class="row rule wrap" v-for="row in visible" :key="row.id"><Archive/><span>{{time(row)}}</span><span class="badge">{{row.reason==='manual'?'手动备份':'恢复前自动保留'}}</span><small>目录第 {{row.order_version}} 版</small><button class="right" @click="preview(row)" :disabled="busy">预览并恢复</button></div></div>
<section class="row wrap between card"><div><h3>从本机恢复</h3><p>上传作品包，恢复为独立副本。</p></div><RouterLink class="outline" to="/restore"><Upload/>选择作品包</RouterLink></section></template>
<p v-if="error&&!target" role="alert" class="error">{{error}}</p>
<Modal v-if="target&&diff" title="确认整书恢复" wide @close="!busy&&(target=undefined,error='')">
<div class="grid"><section class="stack"><h3>恢复点 · {{time(target)}}</h3><table><thead><tr><th>内容</th><th>当前</th><th>恢复后</th></tr></thead><tbody><tr v-for="(label,k) in labels" :key="k"><td>{{label}}</td><td>{{diff.counts[k].current}}</td><td>{{diff.counts[k].target}}</td></tr></tbody></table><p v-if="diff.needs_review" class="danger">{{diff.needs_review}} 条记忆曾撤回或失效，恢复后需重新审核。</p></section>
<section class="panel stack"><h3>恢复范围</h3><p>卷章目录{{diff.directory_changed?'有变化':'无变化'}} · 设定、大纲与记忆{{diff.story_changed?'有变化':'无变化'}}</p><div class="scroll"><template v-for="(label,k) in groups" :key="k"><div class="rule" v-if="diff[k].length"><strong>{{label}} {{diff[k].length}} 章</strong><p v-for="ch in diff[k]" :key="ch">{{name(ch)}}</p></div></template></div>
<p>恢复将一并切换正文、定稿、设定、大纲和记忆。系统会先保存当前版本，不会自动继续旧任务。</p>
<p v-if="error" role="alert" class="error">{{error}}</p><div class="row wrap between"><button class="outline" :disabled="busy" @click="target=undefined;error=''">取消</button><button class="primary" v-if="error" :disabled="busy" @click="preview(target)">重新预览</button><button v-else class="primary" :disabled="busy" @click="restore">创建快照并恢复</button></div></section></div>
</Modal>
</template>
<style scoped>table{border-collapse:collapse;text-align:left}th,td{padding:10px;border-bottom:1px solid var(--line)}th{background:var(--soft);color:var(--ink)}.scroll{max-height:245px}.tabs{flex-wrap:wrap}</style>
