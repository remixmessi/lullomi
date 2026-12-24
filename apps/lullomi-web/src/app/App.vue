<script setup lang="ts">
import {ref,defineAsyncComponent} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {ListChecks,Bell,Menu} from '@lucide/vue'
import {session} from '../shared/session'
import Logo from '../shared/Logo.vue'
import HeaderSearch from '../features/library/HeaderSearch.vue'
import Auth from '../features/account/Auth.vue'
import {message} from '../shared/http'
const OfflineDesk=defineAsyncComponent(()=>import('../features/writing/OfflineDesk.vue'))
const user=session(),route=useRoute(),router=useRouter(),error=ref(''),menu=ref(false)
user.init().catch(e=>error.value=message(e));router.afterEach(()=>{menu.value=false;error.value=''})
async function leave(){try{await user.logout();await router.replace('/')}catch(e){error.value=message(e)}}
</script>
<template><div v-if="error||user.lockWarning" class="alert error" role="alert" @click="error='';user.lockWarning=''">{{error||user.lockWarning}}</div>
<div v-if="!user.ready" class="loading">正在打开书架…</div>
<OfflineDesk v-else-if="user.offline" :cache="user.offline"/>
<Auth v-else-if="!user.me"/>
<template v-else><header class="top page row" v-if="route.name!=='write'">
<Logo/><nav class="row"><RouterLink to="/" :class="{active:['/new','/import','/'].includes(route.path)||route.params.id&&route.path.startsWith('/book')}">作品书架</RouterLink><RouterLink to="/library">创作资源</RouterLink><RouterLink to="/stats">创作数据</RouterLink><RouterLink to="/models">AI 工具</RouterLink><RouterLink to="/study">拆书</RouterLink></nav>
<div class="row right"><HeaderSearch :key="user.me.id" @open="menu=false"/><RouterLink to="/tasks" aria-label="任务"><ListChecks/><span>任务</span></RouterLink><RouterLink to="/tasks?notice=1" aria-label="通知"><Bell/></RouterLink><button class="avatar" :class="String(user.me.preferences.avatar||'initial')" aria-label="账号菜单" :aria-expanded="menu" @click="menu=!menu"><Menu class="smallOnly"/>{{!user.me.preferences.avatar||user.me.preferences.avatar==='initial'?Array.from(user.me.display_name)[0]:''}}</button></div>
<div class="popover stack" v-if="menu" @keydown.esc="menu=false"><strong>{{user.me.display_name}}</strong><RouterLink to="/profile">账号资料</RouterLink><RouterLink to="/preferences">写作偏好</RouterLink><RouterLink to="/account">个人空间与数据</RouterLink><RouterLink to="/devices">账号与设备</RouterLink><RouterLink to="/restore">恢复作品包</RouterLink><RouterLink v-if="user.me.is_staff" to="/admin">站点管理</RouterLink><button @click="leave">退出登录</button></div>
</header><RouterView :key="user.me.id+route.path+(route.name==='write'?String(route.query.copy??''):'')"/></template></template>
