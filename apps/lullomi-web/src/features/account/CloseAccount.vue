<script setup lang="ts">
import {ref} from 'vue'
import {useRouter} from 'vue-router'
import {BookOpen,Files,Clock,UserRound,TriangleAlert} from '@lucide/vue'
import {api,Problem,useAction,type S} from '../../shared/http'
import {copies,session} from '../../shared/session'
const user=session(),me=user.me!,router=useRouter(),{error,busy,run}=useAction()
const preview=ref<S['DeletionPreview']>(),verify=ref(false),pending=ref(0),name=ref(''),password=ref(''),saved=ref(false),confirmed=ref(false),expired=ref(false)
function reset(){password.value=name.value='';saved.value=confirmed.value=verify.value=false}
async function local(){pending.value=await copies.where('owner').equals(me.id).count()}
function inspect(){run(async()=>{await local();preview.value=await api('/me/deletion/preview','POST');reset();expired.value=false})}
function cancel(){run(async()=>{reset();if(preview.value)await api('/me/deletion/'+preview.value.request_id+'/cancel','POST');await router.replace('/account')})}
function submit(){run(async()=>{
 if(!verify.value||!preview.value||!saved.value||!confirmed.value||expired.value||name.value!==me.username||!password.value)return
 try{
 await local();if(pending.value){reset();return}
 const {request_id,impact_version}=preview.value
 const result=await api<S['DeletionResult']>('/me/deletion/confirm','POST',{request_id,impact_version,password:password.value})
 if(result.status==='revoked'){user.endSession(me.id);await router.replace('/')}
 }catch(e){if(e instanceof Problem&&e.code==='stale_preview'){reset();expired.value=true;throw Error('影响范围已变更或预览已过期，请重新核对。')}if(e instanceof Problem&&e.code==='invalid_credentials')throw Error('当前登录密码有误，账号已保留。');throw e}
 finally{password.value=''}
})}
</script>
<template>
<article v-if="!preview" class="card stack"><h2>注销影响预览</h2><p>先核对这台设备的稿件和服务器数据。查看预览不会注销账号。</p><div class="row wrap between"><RouterLink to="/account">返回个人空间</RouterLink><button class="outline" @click="inspect" :disabled="busy">查看影响清单</button></div></article>
<template v-else>
<p v-if="pending" class="panel danger">本机还有 {{pending}} 份未同步稿件。<RouterLink to="/devices">先核对本机稿件</RouterLink></p>
<div v-if="!verify" class="grid"><section class="card stack"><h2>将失去访问权限</h2>
<div class="rule row"><BookOpen/><div><strong>作品和全部稿件版本</strong><p>{{preview.impact.project}} 部作品</p></div><RouterLink class="right" to="/export">导出</RouterLink></div>
<div class="rule row"><Files/><div><strong>个人素材、笔记和拆书</strong><p>{{preview.impact.asset}} 则资料 · {{preview.impact.study}} 本拆书 · {{preview.impact.file_object}} 份文件</p></div></div>
<div class="rule row"><UserRound/><div><strong>账号与创作工具</strong><p>撤销设备会话、模型凭据和下载权限</p></div></div>
<div class="rule row"><Clock/><div><strong>后台任务</strong><p>共 {{preview.impact.task}} 项，未完成的任务将停止</p></div></div></section>
<section class="card stack tint"><h2>副本与保留期</h2><h3>站点备份</h3><p>按日保留 {{preview.backup_retention.daily??14}} 天，按周保留 {{preview.backup_retention.weekly??8}} 周，按月保留 {{preview.backup_retention.monthly??6}} 个月。</p><h3>设备与下载文件</h3><p>{{preview.notice}}。请分别检查其他设备和浏览器。</p><small>本次预览有效期 10 分钟。范围发生变化时需要重新预览。</small>
<div class="row wrap between"><button class="outline" :disabled="busy" @click="cancel">取消</button><button v-if="expired||pending" class="outline" :disabled="busy" @click="inspect">重新核对</button><button v-else class="outline" :disabled="busy" @click="verify=true">继续验证身份</button></div></section></div>
<div class="grid" v-else><form class="card stack" @submit.prevent="submit"><h2>重新验证身份</h2>
<label>当前登录密码<input required autocomplete="current-password" v-model="password" type="password"></label><label>输入用户名确认<input required autocomplete="off" v-model="name" :placeholder="me.username"></label>
<label class="row"><input type="checkbox" v-model="saved" required>我已核对设备，并保存需要保留的稿件。</label><label class="row"><input type="checkbox" v-model="confirmed" required>我理解注销后无法再登录或下载原有文件。</label>
<p class="row warn"><TriangleAlert/>确认后立即撤销会话并开始清理，此操作无法撤销。</p>
<div class="row between wrap"><button class="outline" type="button" :disabled="busy" @click="cancel">取消并保留账号</button><button class="primary delete" type="submit" :disabled="busy||!password||name!==me.username||!saved||!confirmed">确认注销账号</button></div></form>
<aside class="card stack tint"><h2>最后核对</h2><p>注销账号　{{me.username}}</p><p>本机未同步 {{pending}} 份</p><RouterLink to="/export">再次导出</RouterLink><button @click="reset();error=''" :disabled="busy">返回影响预览</button></aside></div>
</template><p role="alert" v-if="error" class="error">{{error}}</p>
</template>
<style scoped>.tint{background:linear-gradient(135deg,#e1e8d9,#ebeee1)}.warn{background:#f5e5d5;padding:14px;color:#8c472c;border-radius:14px}.delete{background:#9f492b}.delete:hover{background:#87351e}input[type=checkbox]{flex:none}</style>
