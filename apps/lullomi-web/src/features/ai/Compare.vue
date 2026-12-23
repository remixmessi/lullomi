<script setup lang="ts">
import {ref,computed} from 'vue'
import type {S} from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import {ArrowUp,ArrowDown,X} from '@lucide/vue'
const props=defineProps<{rows:S['ChapterCandidate'][],original:string,busy:boolean,error:string}>()
const emit=defineEmits<{close:[],apply:[data:S['CandidateMerge']]}>()
type Piece={suggestion_id:string,start:number,end:number,text:string,source:string}
const groups=computed(()=>props.rows.map((row,n)=>{
 let pos=0;return row.candidate_ref.split('\n').map((text,i)=>{const start=pos;pos+=Array.from(text).length+1;return {suggestion_id:row.id,start,end:pos-1,text,source:'第 '+(n+1)+' 稿第 '+(i+1)+' 段'}}).filter(x=>x.text.trim())
}))
const parts=ref<Piece[]>([]),separator=ref<'\n'|''|'\n\n'>('\n'),replace=ref(false)
const target=computed(()=>props.rows[0].selection||(replace.value?[0,Array.from(props.original).length]:null))
const preview=computed(()=>parts.value.map(row=>row.text).join(separator.value))
function move(index:number,delta:number){parts.value.splice(index+delta,0,...parts.value.splice(index,1))}
function merge(){emit('apply',{base_revision_id:props.rows[0].base_revision,target:target.value as [number,number]|null,parts:parts.value.map(({suggestion_id,start,end})=>({suggestion_id,start,end})),separator:separator.value,finalize:false})}
</script>
<template><Modal wide title="精修比稿" @close="!busy&&emit('close')"><div class="stack">
<details open v-if="original"><summary>{{target?'原文范围':'当前草稿'}}</summary><p class="prose scroll">{{target?Array.from(original).slice(...target).join('')||'在原光标处插入':original}}</p></details>
<div class="grid choices"><section class="panel stack" v-for="(group,n) in groups" :key="n"><h3>第 {{n+1}} 稿</h3><label v-for="piece in group" :key="piece.start" class="row prose"><input type="checkbox" :aria-label="piece.source" :value="piece" v-model="parts">{{piece.text}}</label></section></div>
<header class="row wrap"><h3>合并预览</h3><label v-if="original&&!rows[0].selection" class="row"><input type="checkbox" v-model="replace">替换整章</label><select class="right" v-model="separator" aria-label="段落间隔"><option value="">连续文字</option><option :value="'\n'">换行</option><option :value="'\n\n'">空一行</option></select></header>
<div v-if="parts.length" class="stack"><div class="row wrap"><div v-for="(part,i) in parts" class="row" :key="part.source">{{part.source}}<button :disabled="i===0" @click="move(i,-1)" title="向前"><ArrowUp/></button><button :disabled="i===parts.length-1" @click="move(i,1)" title="向后"><ArrowDown/></button><button @click="parts.splice(i,1)" title="移除"><X/></button></div></div><article class="card prose scroll">{{preview}}</article></div><p v-else>勾选候选段落，按选择顺序拼接。</p>
<p class="error" v-if="error">{{error}}</p><div class="row between wrap"><small>{{rows[0].selection?'仅更新原选区':replace?'替换整章':'追加到章末'}}，原稿保留为历史版本。</small><button class="primary" :disabled="busy||!parts.length||parts.length>100" @click="merge">确认合并到草稿</button></div></div></Modal></template>
<style scoped>.choices{max-height:35vh;overflow:auto}.choices section{gap:8px}.choices label{cursor:pointer;align-items:baseline}.choices label:has(:checked){color:var(--primary);background:var(--soft)}select{width:auto}</style>
