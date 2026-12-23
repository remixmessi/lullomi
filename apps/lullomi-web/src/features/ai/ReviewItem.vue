<script setup lang="ts">
import {ref,computed} from 'vue'
import {ArrowUpRight} from '@lucide/vue'
import type {S} from '../../shared/http'
const props=defineProps<{issue:S['ReviewInfo'],stale:boolean,busy:boolean}>()
const emit=defineEmits<{locate:[start:number,end:number],decide:[action:string,reason:string]}>()
const reason=ref(''),e=computed(()=>props.issue.evidence_refs)
const status:Record<string,string>={accepted:'已采纳',rejected:'已拒绝',ignored:'已忽略',exception:'合理例外',pending:'待核实'}
</script>
<template><article class="stack review">
<div class="row between"><small>{{issue.kind}}</small><small>{{status[issue.disposition]}}</small></div>
<strong>{{e.comment}}</strong>
<template v-if="e.verified"><blockquote class="prose">{{e.quote}}</blockquote><button class="right" :disabled="stale" @click="emit('locate',Number(e.start),Number(e.end))"><ArrowUpRight/>定位原文</button></template>
<small v-else>缺少能唯一定位的引文，仅供参考。</small>
<template v-if="e.verified&&typeof e.replacement==='string'"><small>建议修改</small><div class="prose suggested">{{e.replacement||'删除这段文字'}}</div></template>
<p v-if="issue.reason">{{issue.reason}}</p>
<template v-if="issue.disposition==='pending'"><small v-if="stale">稿件已变化，请重新审稿。</small>
<template v-else><button v-if="e.verified&&typeof e.replacement==='string'" class="primary tiny" :disabled="busy" @click="emit('decide','apply','')">采纳修改</button>
<details><summary>记录处理意见</summary><div class="stack"><input v-model.trim="reason" placeholder="填写理由（选填）"><div class="row wrap"><button v-for="action in ['accepted','exception','rejected','ignored']" :key="action" :disabled="busy" @click="emit('decide',action,reason)">{{action==='accepted'?'仅标记采纳':action==='exception'?'合理例外':action==='ignored'?'忽略':'拒绝'}}</button></div></div></details></template></template>
</article></template>
<style scoped>.review{gap:10px;border-top:1px solid var(--line);padding-top:16px}.review blockquote{margin:0;border-left:2px solid #ad8750;padding-left:12px}.suggested{color:var(--primary);background:var(--paper);border-radius:12px;padding:10px}summary{font-size:13px;margin:4px 0}</style>
