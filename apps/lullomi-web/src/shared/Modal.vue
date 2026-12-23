<script setup lang="ts">
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {X} from '@lucide/vue'
defineProps<{title:string,wide?:boolean}>();const emit=defineEmits<{close:[]}>();const dialog=ref<HTMLDialogElement>();onMounted(()=>dialog.value?.showModal());onBeforeUnmount(()=>dialog.value?.close())
</script>
<template><Teleport to="body"><dialog ref="dialog" :aria-label="title" :class="{wide}" @cancel.prevent="emit('close')"><header class="row between"><h2>{{title}}</h2><button type="button" aria-label="关闭" @click="emit('close')"><X/></button></header><slot/></dialog></Teleport></template>
