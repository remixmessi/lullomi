<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {BookOpen,ArrowLeft,RefreshCw} from '@lucide/vue'
import {branch,project,list,useAction,type S,type Book,type Chapter} from '../../shared/http'
import {describeRule} from '../story/story'
const props=defineProps<{book:Book,chapter:Chapter,pinned?:string,outline:S['OutlineNodeInfo'][]}>()
const selection=defineModel<{asset_ids:string[],asset_query?:string,reference_chapter_ids:string[],fact_ids:string[],world_ids:string[],scene:string,style_profile_id?:string,viewpoint_id?:string}>({required:true})
const emit=defineEmits<{back:[]}>()
const b=branch(props.book),{busy,run,error}=useAction(),notes=ref<S['AssetInfo'][]>([]),worlds=ref<S['WorldInfo'][]>([]),facts=ref<S['FactInfo'][]>([]),styles=ref<S['StyleInfo'][]>([]),people=ref<S['EntityInfo'][]>([]),prior=ref<Chapter[]>([])
const usable=computed(()=>styles.value.filter(s=>s.approval==='approved'&&s.scene===(selection.value.scene||'general')))
function load(){run(async()=>{
 const [resources,rules,confirmed,chapters,profiles,entities]=await Promise.all([list<S['AssetInfo']>('/resources?project_id='+props.book.id),list<S['WorldInfo']>(b+'/worlds'),list<S['FactInfo']>(b+'/facts?status=accepted'),list<Chapter>(b+'/chapters'),list<S['StyleInfo']>(project(props.book)+'/style-profiles'),list<S['EntityInfo']>(b+'/entities')]);
 notes.value=resources;worlds.value=rules;facts.value=confirmed;styles.value=profiles;people.value=entities;prior.value=chapters.slice(0,Math.max(0,chapters.findIndex(c=>c.id===props.chapter.id)))
 const keep=(ids:string[],rows:{id:string}[])=>ids.filter(id=>rows.some(r=>r.id===id))
 const old=selection.value
 selection.value={...old,asset_ids:keep(old.asset_ids,resources),fact_ids:keep(old.fact_ids,confirmed),world_ids:keep(old.world_ids,rules),reference_chapter_ids:keep(old.reference_chapter_ids,prior.value),style_profile_id:usable.value.find(s=>s.id===old.style_profile_id)?.id,viewpoint_id:entities.find(e=>e.id===old.viewpoint_id)?.id}
})}
onMounted(load)
</script>
<template>
<div class="row between"><button @click="emit('back')" :disabled="busy"><ArrowLeft/>返回写作</button><button @click="load" :disabled="busy"><RefreshCw/>刷新资料</button></div>
<details v-if="book.synopsis||outline.length"><summary>简介与章纲 · 仅供对照</summary><p class="prose">{{book.synopsis}}</p><section v-for="item in outline.filter(o=>!o.chapter_id||o.chapter_id===chapter.id)" :key="item.id"><strong>{{item.title}}</strong><div class="prose">{{item.body}}</div></section></details>
<p v-if="error" role="alert" class="error">{{error}}</p>
<template v-if="!busy"><small>仅本章使用。预览时核对实际引用的原文和资料。</small>
<label v-if="people.length">人物视角<select v-model="selection.viewpoint_id"><option :value="undefined">作者视角</option><option v-for="p in people" :key="p.id" :value="p.id">{{p.name}}</option></select><small>选择人物后，前文和记忆仅引用该角色已知的事实。</small></label>
<label>适用场景<input placeholder="通用" v-model.trim="selection.scene" @input="selection.style_profile_id=undefined"></label>
<label v-if="usable.length">已批准文风<select v-model="selection.style_profile_id"><option :value="undefined">不使用文风</option><option v-for="s in usable" :key="s.id" :value="s.id">{{s.method_text}}</option></select></label>
<section v-if="worlds.length" class="stack"><strong>世界规则</strong><div v-for="w in worlds" :key="w.id"><label class="row"><input type="checkbox" v-model="selection.world_ids" :value="w.id">{{w.name}}</label><p v-for="(v,k) in w.rules" :key="k">{{k}} · {{describeRule(v).exceptions[selection.scene||'general']||describeRule(v).normal}}</p></div></section>
<section v-if="prior.length" class="stack"><strong>前文 · 仅引用已有定稿</strong><label v-for="c in prior" :key="c.id" class="row"><input type="checkbox" v-model="selection.reference_chapter_ids" :disabled="pinned===c.id" :value="c.id">{{c.title}}{{pinned===c.id?' · 已引用指定段落':''}}</label></section>
<section v-if="facts.length" class="stack"><strong>已确认记忆</strong><label v-for="f in facts" :key="f.id" class="row"><input type="checkbox" v-model="selection.fact_ids" :value="f.id">{{f.body}}</label></section>
<section class="stack"><strong>本书获授权的资料</strong><label v-for="n in notes" :key="n.id" class="row"><input type="checkbox" v-model="selection.asset_ids" :value="n.id">{{n.title}}</label><label v-if="selection.asset_ids.length">只引用包含关键词的段落<input v-model.trim="selection.asset_query" placeholder="留空引用所选资料全文" maxlength="200"/></label><RouterLink :to="'/library?book='+book.id">管理手记授权</RouterLink></section>
<RouterLink :to="'/book/'+book.id+'?tab=outlines'"><BookOpen/>管理故事资料</RouterLink></template></template>
<style scoped>section.stack{gap:8px;border-top:1px solid var(--line);padding-top:14px}label{overflow-wrap:anywhere}section p{padding:5px 0 0 24px;font-size:13px}</style>
