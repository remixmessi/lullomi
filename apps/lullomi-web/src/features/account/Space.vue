<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {SlidersHorizontal,ArrowLeft,BookOpen,CloudCheck,Download,FolderOpen,Monitor,UserRound,Upload,Clock,ChartNoAxesColumn,Type,Library} from '@lucide/vue'
import {api,list,saveText,useAction,type S} from '../../shared/http'
import {allowOffline,copies,discardCopy,papers,session,type Copy} from '../../shared/session'
import Profile from './Profile.vue'
import Preferences from './Preferences.vue'
import Usage from './Usage.vue'
import Automatic from '../ai/Automatic.vue'
import Transfer from './Transfer.vue'
import CloseAccount from './CloseAccount.vue'
import { offlineCopyLocation } from './offlineLocation'
const titles:Record<string,string>={profile:'账号资料',preferences:'写作偏好',usage:'用量与费用',automatic:'AI 自动调用',account:'个人空间与数据',devices:'账号与设备',export:'导出个人空间',restore:'备份与恢复','close-account':'注销账号'}
const route=useRoute(),router=useRouter(),section=String(route.params.space),user=session(),me=user.me!
const {busy,run,error}=useAction(),storage=ref<S['StorageUsage']>(),local=ref<Copy[]>([]),devices=ref<S['DeviceInfo'][]>([])
function size(value:number){if(!value)return '0 B';if(value<1024)return value+' B';const n=Math.min(Math.floor(Math.log(value)/Math.log(1024)),3);return (value/1024**n).toFixed(1)+' '+['B','KB','MB','GB'][n]}
async function load(){if(section==='account')storage.value=await api('/me/storage');if(section==='devices'){devices.value=await list('/me/devices');if(!user.shared)local.value=await copies.where('owner').equals(me.id).toArray()}}
onMounted(()=>run(load))
function checkOffline(copy:Copy){run(async()=>{if(user.shared)throw Error('请在个人设备登录后核对本机稿件。');const cache=await papers.get(me.id+':'+copy.path.split('/')[2]);if(!cache)throw Error('请先进入本书写作台，重新准备离线资料。');await router.replace(offlineCopyLocation(cache,copy));allowOffline(me.id);user.offline=cache})}
function toggleExternal(){
 const enabled=user.me?.preferences.external_allowed===false
 if(enabled&&!confirm('开启账号外发后，已授权的作品和已开启的自动辅助可重新使用模型。确认开启？'))return
 run(async()=>{
  const result=await api<S['AuthorProfile']>('/me/preferences','PATCH',{external_allowed:enabled})
  if(user.me?.id===result.id)user.me=result
 })
}
function discard(copy:Copy){if(confirm('永久移除此份本机修改？请先确认已备份。'))run(async()=>{const removed=await discardCopy(copy);await load();if(!removed)throw Error('本机副本已变化，请核对后再移除。')})}
function revoke(id:string){if(confirm('确定要撤销该设备的会话？'))run(async()=>{await api('/me/devices/'+id+'/revoke','POST');await load()})}
</script>
<template>
<main class="workspace">
<aside class="rail stack"><h2>个人设置</h2><div>
<RouterLink class="item" to="/profile" :class="{chosen:section==='profile'}"><UserRound/>账号资料</RouterLink>
<RouterLink class="item" to="/preferences" :class="{chosen:section==='preferences'}"><Type/>写作偏好</RouterLink>
<RouterLink class="item" to="/account" :class="{chosen:['account','export','restore','close-account'].includes(section)}"><Library/>个人空间与数据</RouterLink>
<RouterLink class="item" to="/automatic" :class="{chosen:section==='automatic'}"><SlidersHorizontal/>AI 自动调用</RouterLink>
<RouterLink class="item" to="/devices" :class="{chosen:section==='devices'}"><Monitor/>设备与离线</RouterLink>
<RouterLink class="item" to="/usage" :class="{chosen:section==='usage'}"><ChartNoAxesColumn/>用量与费用</RouterLink>
<RouterLink class="item" to="/tasks"><Clock/>任务与通知</RouterLink>
</div><RouterLink to="/" class="item back"><ArrowLeft/>返回书架</RouterLink></aside>
<section class="stack"><header class="row between wrap"><div><h1>{{titles[section]}}</h1><p>{{me.username}}　·　{{user.shared?'共享设备':'个人设备'}}</p></div><RouterLink v-if="section!=='account'" to="/account"><ArrowLeft/>个人空间</RouterLink></header>
<p class="error" role="alert" v-if="error">{{error}}</p>
<Usage v-if="section==='usage'"/>
<Profile v-if="section==='profile'"/>
<Preferences v-if="section==='preferences'"/>
<Automatic v-if="section==='automatic'"/>
<div class="grid" v-if="section==='account'&&storage">
<article class="card stack"><div class="row wrap between"><h2>已用空间</h2><span class="badge">单个文件 {{size(storage.upload_limit_bytes)}}</span></div>
<div><span class="volume">{{size(storage.used_bytes)}}</span>　共 {{size(storage.limit_bytes)}}</div><progress aria-label="存储空间用量" :value="storage.used_bytes" :max="storage.limit_bytes||1"/>
<div v-for="row in storage.by_media_type" :key="row.media_type" class="row between rule"><FolderOpen/><span class="cut">{{row.media_type}}</span><small class="right">{{size(row.bytes)}}</small></div>
<p v-if="!storage.by_media_type.length">还没有上传文件。</p><small>统计服务器上的文件和备份包，可用 {{size(Math.max(0,storage.available_bytes))}}。</small>
<div class="row wrap between rule"><RouterLink to="/tasks"><Clock/>排队及执行中 {{storage.queued_tasks}} 项</RouterLink><RouterLink to="/usage">用量与费用</RouterLink></div>
</article>
<article class="card tint stack"><h2>导出与恢复</h2>
<RouterLink class="rule row" to="/export"><Download/><div>导出个人空间<p>选择作品与个人资料包</p></div><span class="right">选择内容</span></RouterLink>
<RouterLink class="rule row" to="/restore?type=personal"><Upload/><div>恢复个人资料<p>先检查重名和缺失原件</p></div><span class="right">选择文件</span></RouterLink>
<RouterLink class="rule row" to="/restore"><BookOpen/><div>恢复整本作品<p>创建独立的作品副本</p></div><span class="right">选择作品包</span></RouterLink>
<h3>账号外发权限</h3>
<p>关闭后暂停整个账号向外部模型发送内容。各作品的授权设置会保留，已经发出的请求无法撤回。</p>
<button type="button" class="outline" @click="toggleExternal" :disabled="busy">{{user.me?.preferences.external_allowed===false?'开启账号外发':'关闭账号外发'}}</button>
<h3>账号管理</h3><p>先查看本机未同步稿件、影响范围和备份保留期。</p><RouterLink to="/close-account" class="outline">查看注销影响</RouterLink><RouterLink to="/devices">本机稿件与账号安全</RouterLink></article></div>
<template v-if="section==='devices'"><div class="grid"><section class="card stack"><h2>{{me.display_name}}</h2><small>账号 ID　{{me.id}}</small><RouterLink to="/export">导出个人空间</RouterLink><RouterLink to="/restore">备份与恢复</RouterLink></section><section class="card stack"><h2>登录设备</h2><div class="row between rule" v-for="d in devices" :key="d.id"><span>{{d.device_label}}　{{new Date(d.last_seen).toLocaleString()}}</span><button v-if="!d.revoked_at" :disabled="busy" class="danger" @click="revoke(d.id)">撤销</button><small v-else>已撤销</small></div></section></div><h2>本机稿件</h2><p class="panel" v-if="user.shared">共享设备不会读取个人设备的离线正文。</p><div class="panel row" v-else-if="!busy&&!local.length"><CloudCheck/>没有待同步的本机稿件。</div><article class="card stack" v-for="r in local" :key="r.key"><p>{{new Date(r.time).toLocaleString()}}</p><div class="prose scroll">{{r.paragraphs.map(p=>p.text).join('\n')}}</div><div class="row wrap"><button v-if="r.newChapter" @click="checkOffline(r)">核对离线新章 · {{r.newChapter.title}}</button><RouterLink v-else :to="'/book/'+r.path.split('/')[2]+'/write/'+r.path.split('/').at(-1)+'?copy='+r.key">核对稿件</RouterLink><button @click="saveText('本机稿件.txt',r.paragraphs.map(p=>p.text).join('\n'))">下载</button><button class="danger" @click="discard(r)">移除副本</button></div></article></template>
<Transfer v-if="section==='restore'||section==='export'" :exporting="section==='export'"/>
<CloseAccount v-if="section==='close-account'"/>
</section></main>
</template>
<style scoped>.volume{font:38px var(--serif);color:var(--ink)}progress{width:100%;accent-color:var(--primary);height:10px}.back{margin-top:auto}.tint{background:linear-gradient(135deg,#dfe6d7,#ebeee1)}.tint .rule{justify-content:flex-start}.tint .rule p{font-size:12px}.rule .right{flex-shrink:0}.rail h2{padding:0 14px}@media(max-width:820px){.rail h2,.back{display:none}}</style>
