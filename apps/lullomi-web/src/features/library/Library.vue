<script setup lang="ts">
import {ref,computed,onMounted,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import SearchOriginal from './SearchOriginal.vue'
import {list,useAction,type Book} from '../../shared/http'
import TaskCenter from './TaskCenter.vue'
import Resources from './Resources.vue'
import Statistics from './Statistics.vue'
import Trash from './Trash.vue'
const route=useRoute(),router=useRouter(),tab=String(route.params.panel),{error,run,busy}=useAction(),books=ref<Book[]>([]),booksReady=ref(false),id=ref(String(route.query.book||'')),book=computed(()=>books.value.find(x=>x.id===id.value))
async function init(){books.value=await list('/projects');booksReady.value=true;if(!book.value)id.value=books.value[0]?.id||''}
watch(()=>route.query.book,value=>{if(typeof value==='string')id.value=value})
watch(id,value=>{if(route.params.panel==='tasks'&&value!==String(route.query.book||''))void router.replace({query:{...route.query,book:value||undefined}})})
onMounted(()=>{if(tab==='library'||tab==='tasks')run(init)})
</script>
<template><Statistics v-if="tab==='stats'"/><SearchOriginal v-else-if="tab==='search'"/><Trash v-else-if="tab==='trash'"/><Resources v-else-if="tab==='library'" :books="books" :books-ready="booksReady"/><main v-else class="page stack"><header class="row between wrap"><h1>任务与通知</h1><select class="book" :disabled="busy" aria-label="选择作品" v-if="books.length&&route.query.notice!=='1'" v-model="id"><option v-for="b in books" :value="b.id" :key="b.id">{{b.title}}</option></select></header><p v-if="error" class="error" role="alert">{{error}}</p>
<TaskCenter v-if="tab==='tasks'&&!busy" :key="id" :book="book" :books="books"/>
</main></template>
<style scoped>.book{max-width:310px}</style>
