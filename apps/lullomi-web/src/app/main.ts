import {createApp} from 'vue'
import {createPinia} from 'pinia'
import {createRouter,createWebHistory} from 'vue-router'
import App from './App.vue'
import './theme.css'
const router=createRouter({history:createWebHistory(),routes:[
{path:'/',component:()=>import('../features/books/Shelf.vue')},
{path:'/new',component:()=>import('../features/books/CreateBook.vue')},
{path:'/import',component:()=>import('../features/import/ImportBook.vue')},
{path:'/book/:id',component:()=>import('../features/story/Story.vue')},
{path:'/book/:id/handoff/:chapter?',name:'handoff',component:()=>import('../features/story/Serial.vue')},
{path:'/book/:id/releases',name:'releases',component:()=>import('../features/story/Serial.vue')},
{path:'/book/:id/write/:chapter?',name:'write',component:()=>import('../features/writing/Desk.vue')},
{path:'/models',component:()=>import('../features/ai/Models.vue')},
{path:'/study/:id?',component:()=>import('../features/library/Study.vue')},
{path:'/:space(account|profile|preferences|automatic|usage|devices|export|restore|close-account)',component:()=>import('../features/account/Space.vue')},
{path:'/admin',component:()=>import('../features/admin/Site.vue')},
{path:'/:panel(stats|library|tasks|trash|search)',component:()=>import('../features/library/Library.vue')},
{path:'/:pathMatch(.*)*',redirect:'/'}],scrollBehavior:()=>({top:0})})
createApp(App).use(createPinia()).use(router).mount('#app')
