import {onBeforeUnmount,shallowRef,ref} from 'vue'
import {api,message,type S} from '../../shared/http'
import {follow} from '../../shared/events'

export function useTask(branch:string|(()=>string), read:(t:S['TaskDetail'])=>Promise<()=>void>){
 const base=()=>typeof branch==='string'?branch:branch()
 const task=shallowRef<S['TaskDetail']>(),failure=ref('')
 let stop:(()=>void)|undefined, generation=0
 function reset(){generation++;stop?.();failure.value='';task.value=undefined}
 onBeforeUnmount(reset)
 async function monitor(id:string){
  reset();const token=generation,url=base()+'/tasks/'+id
  async function refresh(){
   if(token!==generation)return false
   try{
    const t=await api<S['TaskDetail']>(url)
    const apply=await read(t)
    if(token!==generation)return false
    failure.value='';task.value=t;apply()
    return ['queued','running'].includes(t.status)
   }catch(e){if(token===generation)failure.value=message(e);return token===generation&&e instanceof TypeError}
  }
  if(await refresh()&&token===generation)stop=follow(url,refresh)
 }
 async function act(action:string){const t=task.value;if(!t?.allowed_actions.includes(action))return
  await api(base()+'/tasks/'+t.id+'/actions','POST',{action,expected_generation:t.generation});await monitor(t.id)
 }
 return {task,monitor,failure,act,reset}
}
