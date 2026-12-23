<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {api,project,type Book,type S,useAction} from '../../shared/http'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{book:Book}>()
const emit=defineEmits<{saved:[]}>()
const choices=[['strict','严谨','每条记忆都由你审核。'],['balanced','平衡','有定稿依据的普通候选可由你批量确认。'],['automatic','自动','自动确认能逐字核实的普通事实。']] as const
const path=project(props.book)+'/memory-policy'
const {run,busy,error}=useAction(),mode=ref('balanced'),chosen=ref(''),open=ref(false),loaded=ref(false)
onMounted(()=>run(async()=>{const data=await api<S['MemoryPolicies']>(path);mode.value=data.items.find(r=>r.fact_kind==='general')?.mode||'balanced';loaded.value=true}))
function save(){run(async()=>{const result=await api<S['PolicyInfo']>(path,'PUT',{mode:chosen.value,fact_kind:'general'});mode.value=result.mode;open.value=false;emit('saved')})}
</script>
<template><div class="row between wrap"><p>确认后的记忆可在写作台选择引用。</p><button class="outline" :disabled="busy||!loaded" @click="chosen=mode;open=true">记忆审核策略 · {{choices.find(x=>x[0]===mode)?.[1]}}</button></div><p class="error" v-if="error&&!open">{{error}}</p>
<Modal v-if="open" title="记忆审核策略" wide @close="!busy&&(open=false)"><div class="stack"><p>{{book.title}} · 本书默认审核方式</p><div class="options"><label class="panel stack" v-for="[key,name,desc] in choices" :key="key" :class="{chosen:chosen===key}"><span class="row"><input type="radio" v-model="chosen" :value="key" :aria-label="name">{{name}}</span><small>{{desc}}</small></label></div>
<div class="row between rule"><strong>普通事实</strong><span>{{chosen==='strict'?'逐条确认':chosen==='balanced'?'可批量确认':'通过校验后自动确认'}}</span></div><div class="row between rule"><strong>重大变化、冲突与锁定项</strong><span>人工复核</span></div>
<small>仅影响后续提取。已有待审核记忆会保留，定稿后的自动提取开关不变。</small><p v-if="error" class="error">{{error}}</p><button class="primary right" @click="save" :disabled="busy">保存策略</button></div></Modal></template>
<style scoped>.options{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.options label{cursor:pointer;justify-content:flex-start;border:1px solid var(--line)}.options .chosen{border-color:var(--primary)}@media(max-width:680px){.options{grid-template-columns:1fr}.options label{gap:5px}}</style>
