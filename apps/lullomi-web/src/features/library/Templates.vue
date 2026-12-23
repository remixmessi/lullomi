<script setup lang="ts">
import {onMounted,ref,computed} from 'vue'
import {api,list,useAction,type S} from '../../shared/http'
import Modal from '../../shared/Modal.vue'
const props=defineProps<{templates:S['TemplateWithDimensions'][],initial?:string}>(),emit=defineEmits<{saved:[id:string],close:[]}>()
const {run,busy,error}=useAction(),dims=ref<S['DimensionInfo'][]>([]),selected=ref<string[]>([]),title=ref(''),name=ref(''),question=ref(''),example=ref(''),format=ref('引文、观察与练习')
const base=computed(()=>props.templates.find(t=>t.id===props.initial))
const newest=computed(()=>!base.value||!props.templates.some(t=>t.definition_id===base.value?.definition_id&&t.version>base.value!.version))
onMounted(()=>run(async()=>{title.value=base.value?.title||'';selected.value=[...base.value?.dimension_ids||[]];dims.value=await list('/study-dimensions')}))
function add(){run(async()=>{
 const d=await api<S['DimensionInfo']>('/study-dimensions','POST',{name:name.value,question:question.value,output_schema:{format:format.value},example:example.value||null})
 dims.value.push(d);selected.value.push(d.id);name.value=question.value=example.value=''
})}
function save(asNew=false){run(async()=>{
 const ids=selected.value;const names=dims.value.filter(d=>ids.includes(d.id)).map(d=>d.name)
 if(new Set(names).size!==ids.length)throw Error('同一模板不能同时勾选两个同名维度。')
 const previous=!asNew&&base.value
 const t=await api<S['TemplateInfo']>('/study-templates'+(previous?'/'+previous.id:''),previous?'PATCH':'POST',{title:title.value,dimension_ids:ids})
 emit('saved',t.id)
})}
</script>
<template><Modal title="自定义分析模板" wide @close="emit('close')"><div class="stack"><div class="grid">
<section class="panel stack"><h3>选择研究维度</h3><label>模板名称<input v-model.trim="title"></label><div class="scroll"><label v-for="d in dims" :key="d.id" class="row rule"><input type="checkbox" :value="d.id" v-model="selected"><span>{{d.name}}<br><small>{{d.question}}</small></span></label><p v-if="!dims.length">先添加一个研究维度，保存后可在其他模板中复用。</p></div></section>
<form class="stack" @submit.prevent="add"><h3>新增维度</h3><label>维度名称<input required maxlength="100" v-model.trim="name"></label><label>我想知道<textarea required v-model.trim="question" rows="3" maxlength="10000"/></label><label>输出格式<input v-model.trim="format"></label><label>回答示例<textarea v-model.trim="example" rows="2" maxlength="10000"/></label><button class="outline right" :disabled="busy||!question||!name">保存维度</button></form></div>
<p class="error" v-if="error">{{error}}</p><div class="row wrap"><p>只将勾选的维度加入模板。原报告保留当时的版本。</p><button class="right" v-if="base" @click="save(true)" :disabled="busy||!selected.length||!title">另存为新模板</button><button v-if="newest" class="primary right" :disabled="busy||!selected.length||!title" @click="save()">{{base?'保存新版本并选用':'保存并选用'}}</button></div></div></Modal></template>
