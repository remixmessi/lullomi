import {ref,reactive} from 'vue'
import {api,type S} from '../../shared/http'
export const modes={assist:'辅助',focus:'专注',author:'AI 主笔',polish:'精修',review:'审稿',plan:'策划'} as const
export type Mode=keyof typeof modes
export const defaults={size:18,theme:'light',height:2.08,spacing:14,indent:true,typewriter:false,font:'var(--serif)',left:248,right:341,reverse:false,collapsedLeft:false,collapsedRight:false}
export function normalize(state:Record<string,unknown>){
 const limit=(k:'left'|'right'|'height'|'spacing'|'size',min:number,max:number)=>{
 const v=state[k];return typeof v==='number'&&Number.isFinite(v)?Math.max(min,Math.min(max,v)):defaults[k]}
 return {theme:state.theme==='night'||state.theme==='warm'?state.theme:'light',font:state.font==='sans-serif'?'sans-serif':'var(--serif)',size:limit('size',14,32),height:limit('height',1.4,2.8),spacing:limit('spacing',0,32),indent:state.indent!==false,typewriter:state.typewriter===true,left:limit('left',210,360),right:limit('right',300,480),reverse:state.reverse===true,collapsedLeft:state.collapsedLeft===true,collapsedRight:state.collapsedRight===true}
}
export function personalLayout(prefs:Record<string,unknown>){
 const v=prefs.layout
 const data=v&&typeof v==='object'&&!Array.isArray(v)?v as Record<string,unknown>:{}
 const {font,size,height,spacing,indent,typewriter}=data
 return {paper:normalize({font,size,height,spacing,indent,typewriter,theme:prefs.theme}),remember:data.remember!==false}
}
export function useLayout(prefs:Record<string,unknown>={}){
 const {paper,remember}=personalLayout(prefs)
 const settings=reactive({...paper}),mode=ref<Mode>('assist'),saved=ref(false)
 function resize(side:'left'|'right',e:PointerEvent){
 const el=e.currentTarget as HTMLElement,initial=settings[side],start=e.clientX,dir=(side==='left'?1:-1)*(settings.reverse?-1:1)
 el.setPointerCapture(e.pointerId)
 el.onpointermove=event=>{settings[side]=normalize({[side]:initial+dir*(event.clientX-start)})[side]}
 el.onlostpointercapture=()=>{el.onpointermove=null;el.onlostpointercapture=null}
 }
 async function read(base:string){if(!remember)return;const row=await api<S['WorkspaceInfo']>(base+'/workspace');if(row.id){Object.assign(settings,normalize({...paper,...row.state_json}));mode.value=Object.hasOwn(modes,row.layout_key)?row.layout_key as Mode:'assist'}}
 async function save(base:string){await api(base+'/workspace','PUT',{layout_key:mode.value,state_json:{...settings}});saved.value=true}
 return {mode,settings,remember,read,save,resize,saved}
}
