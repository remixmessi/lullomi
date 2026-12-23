<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {api,useAction,type S} from '../../shared/http'
import Modal from '../../shared/Modal.vue'
import {splitAt,joinNext} from '../import/boundaries'
const props=defineProps<{base:string}>(),emit=defineEmits<{close:[],saved:[]}>()
const data=ref<S['StudySource']>(),index=ref(0),line=ref(0),current=computed(()=>data.value?.chapters[index.value]),{busy,error,run}=useAction()
onMounted(()=>run(async()=>{data.value=await api(props.base+'/manifest')}))
function split(){run(async()=>{splitAt(data.value!.chapters,index.value,line.value-1);index.value++})}
function save(){run(async()=>{const d=data.value!;await api(props.base+'/manifest','PUT',{chapters:d.chapters},'"'+d.version_id+'"');emit('saved')})}
</script>
<template><Modal wide title="重新分章" @close="emit('close')"><div class="stack">
<p>已从上传原件重新识别章节。保存将建立新目录，先前手工划分不会带入，历次报告仍按旧目录回看。</p><p class="error" v-if="error">{{error}}</p>
<div v-if="current&&data" class="grid side"><div class="scroll"><button v-for="(row,i) in data.chapters" :key="row.start" class="item" :class="{chosen:i===index}" @click="index=i">{{i+1}}　{{row.title}}</button></div>
<section class="stack"><label>章节名称<input v-model.trim="current.title"></label><div class="scroll prose"><button class="item" v-for="(text,i) in data.lines.slice(current.start,current.end)" :key="i" @click="line=current.start+i+1"><small>{{current.start+i+1}}</small>{{text}}</button></div>
<label class="row">拆分行号<input type="number" min="1" v-model.number="line" style="width:110px"><small>在该行之前拆开</small></label>
<div class="row between"><button @click="split">在此分章</button><button :disabled="index===data.chapters.length-1" @click="joinNext(data.chapters,index)">合并下一章</button></div></section></div>
<button class="primary right" :disabled="busy||!data||data.chapters.some(c=>!c.title)" @click="save">保存新目录</button></div></Modal></template>
