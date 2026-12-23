import {defineStore} from 'pinia'
import {ref,shallowRef} from 'vue'
import {api,credentials,Problem,type Chapter,type S,type Draft} from './http'
import Dexie, {type Table} from 'dexie'
export type Copy={key:string,owner:string,path:string,etag:string,paragraphs:{id:string,text:string}[],time:number,request:string,newChapter?:{id:string,title:string,volume:string|null}}
export type PaperCache={key:string,owner:string,book:string,title:string,base:string,orderVersion?:number,chapters:Chapter[],volumes:S['VolumeInfo'][],drafts:Draft[],outlines:S['OutlineNodeInfo'][],people:S['EntityInfo'][],worlds:S['WorldInfo'][]}
const db=new Dexie('lullomi-writing') as Dexie & {copies:Table<Copy,string>,papers:Table<PaperCache,string>}
db.version(1).stores({copies:'key,owner,path'})
db.version(2).stores({papers:'key,owner,book'})
export const copies=db.copies,papers=db.papers
// 同一编辑器串行推进已落盘的版本。标签之间的比较与写入必须共用一次事务。
export function copyWriter(base?: Copy) {
  let saved = base
  let pending = Promise.resolve()
  function enqueue<T>(action: () => Promise<T>) {
    const result = pending.then(action)
    pending = result.then(() => {}, () => {})
    return result
  }
  return {
    write(next: Copy) {
      return enqueue(() => db.transaction('rw', copies, async () => {
        const key = saved?.key ?? next.key
        const current = await copies.get(key)
        const fork = current && (current.owner !== next.owner || current.path !== next.path ||
          current.request !== saved?.request)
        const row = {...next, key: fork ? crypto.randomUUID() : key}
        if (!current || fork) await copies.add(row)
        else await copies.put(row)
        return row
      }).then(row => {
        saved = row
        return row
      }))
    },
    acknowledge(copy: Copy) {
      return enqueue(async () => {
        if (!saved || saved.request !== copy.request) return
        await discardCopy(saved)
        saved = undefined
      })
    },
  }
}

export function matchingCopy(row: Copy) {
  return copies.where('key').equals(row.key).filter(c =>
    c.owner === row.owner && c.path === row.path && c.request === row.request)
}
export function discardCopy(row: Copy) {
  return matchingCopy(row).delete()
}
export function offlineOwner(){
 if(localStorage.getItem('shared')==='1')return
 const owner=sessionStorage.getItem('offline.owner')
 if(owner&&owner===localStorage.getItem('offline.owner')&&Number(sessionStorage.getItem('offline.until'))>Date.now())return owner
}
export function stopOffline(){sessionStorage.removeItem('offline.owner');sessionStorage.removeItem('offline.until');localStorage.removeItem('offline.owner')}
export function allowOffline(owner:string){sessionStorage.setItem('offline.owner',owner);sessionStorage.setItem('offline.until',String(Date.now()+12*60*60*1000));localStorage.setItem('offline.owner',owner)}
export const session=defineStore('session',()=>{
const offline=shallowRef<PaperCache>();const me=shallowRef<S['AuthorProfile']>();const ready=ref(false),locked=ref(false),shared=ref(localStorage.getItem('shared')==='1')
const channel=new BroadcastChannel('lullomi-session')
function lock(){credentials();locked.value=!!me.value||!!offline.value;me.value=undefined;offline.value=undefined;ready.value=true;sessionStorage.removeItem('offline.owner')}
function lockOffline(){if(offline.value)lock()}
channel.onmessage=lock;window.addEventListener('expired',()=>{stopOffline();lock()})
async function init(){try{me.value=await api<S['AuthorProfile']>('/me');offline.value=undefined;if(offlineOwner()&&offlineOwner()!==me.value.id)stopOffline()}
 catch(e){
 if(e instanceof Problem&&e.status===401){stopOffline();lock();return}
 const owner=offlineOwner(),book=location.pathname.match(/^\/book\/([a-f0-9-]+)\/write(?:\/|$)/)?.[1]
 if(e instanceof TypeError&&owner&&book){const row=await papers.get(owner+':'+book);if(row&&row.owner===owner&&offlineOwner()===owner){offline.value=row;return}}
 throw e
 }finally{ready.value=true}}
async function login(form:S['Login']){const auth=await api<S['LoginResult']>('/auth/login','POST',form);stopOffline();credentials(auth.csrf_token);shared.value=!!form.shared;localStorage.setItem('shared',shared.value?'1':'0');channel.postMessage('login');await init();locked.value=false}
function endSession(id:string){stopOffline();if(!shared.value)void papers.where('owner').equals(id).delete();localStorage.removeItem('reading:'+id);sessionStorage.removeItem('reading:'+id);lock();locked.value=false;channel.postMessage('logout')}
async function logout(){if(!me.value)return;const id=me.value.id;if(!shared.value&&await copies.where('owner').equals(id).count())throw Error('仍有未同步稿件，请先在书架核对本机副本。');await api('/auth/logout','POST');endSession(id)}
return{me,offline,lockOffline,ready,locked,shared,login,init,logout,endSession}
})
export function reading(id?:string,chapterId?:string){const user=session();const storage=user.shared?sessionStorage:localStorage;const key='reading:'+user.me!.id;const map=JSON.parse(storage.getItem(key)||'{}') as Record<string,string>;if(id&&chapterId)storage.setItem(key,JSON.stringify({[id]:chapterId,...Object.fromEntries(Object.entries(map).filter(([k])=>k!==id))}));return map}
