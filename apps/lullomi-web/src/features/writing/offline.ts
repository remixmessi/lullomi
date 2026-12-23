import {api,branch,list,Problem,type Book,type Chapter,type Draft,type S} from '../../shared/http'
import {allowOffline,session,type Copy,type PaperCache} from '../../shared/session'
import {cacheDraft} from './paperCache'
export const production=import.meta.env.PROD
export async function prepare(book:Book,chapters:Chapter[],current:Draft,volumes:S['VolumeInfo'][],outlines:S['OutlineNodeInfo'][],orderVersion:number){
 const user=session(),owner=user.me?.id
 if(!owner||user.shared)throw Error('仅个人设备支持准备离线稿件。')
 if(production){
 if(!navigator.serviceWorker)throw Error('此浏览器未提供离线功能，请使用 HTTPS 或本机地址。')
 const registration=await navigator.serviceWorker.register('/offline.js',{updateViaCache:'none'})
 const worker=registration.installing||registration.waiting
 if(worker&&worker.state!=='activated')await new Promise<void>((resolve,reject)=>{
 const listen=()=>{if(worker.state==='activated')resolve();if(worker.state==='redundant')reject(Error('离线资源未下载完成，请重试。'))}
 worker.addEventListener('statechange',listen);listen()
 })
 await navigator.serviceWorker.ready
 }
 const base=branch(book),key=owner+':'+book.id
 const [worlds,people]=await Promise.all([list<S['WorldInfo']>(base+'/worlds'),list<S['EntityInfo']>(base+'/entities')])
 const directory={chapters,volumes,outlines,orderVersion}
 const cache:PaperCache={owner,key,base,book:book.id,title:book.title,...directory,drafts:[],worlds,people}
 if(user.me?.id!==owner||user.shared)throw Error('登录状态已改变。')
 await cacheDraft(key,base,current,directory,cache)
 if(user.me?.id!==owner||user.shared)throw Error('登录状态已改变。')
 allowOffline(owner)
}
export async function verifyOwner(owner:string){
 try{const profile=await api<S['AuthorProfile']>('/me');if(profile.id===owner&&!session().shared&&localStorage.getItem('shared')!=='1')return}
 catch(e){if(!(e instanceof Problem&&e.status===401))throw e}
 window.dispatchEvent(new Event('expired'));throw Error('请使用原账号登录。')
}
export const textOf=(copy:Copy)=>copy.paragraphs.map(row=>row.text).join('\n')
export async function syncCopy(cache:PaperCache,copy:Copy){
 if(copy.owner!==cache.owner||!copy.path.startsWith(cache.base+'/chapters/'))throw Error('无法核对所属作品。')
 const plain=textOf(copy)
 let path=copy.path,created:Chapter|undefined,remote:Draft
 if(copy.newChapter){
 const local=copy.newChapter
 created=await api<Chapter>(cache.base+'/chapters','POST',{client_chapter_id:local.id,title:local.title,initial_text:plain,volume_id:local.volume},undefined,copy.request)
 path=cache.base+'/chapters/'+created.id
 remote=await api<Draft>(path+'/draft')
 }else{
 try{remote=await api<Draft>(path+'/draft','PUT',{plain_text:plain,content_json:copy.paragraphs},copy.etag,copy.request)}
 catch(e){if(!(e instanceof Problem&&e.status===412))throw e;remote=await api<Draft>(path+'/draft')}
 }
 if(plain!==remote.plain_text)return {conflict:remote,path,created}
 return {draft:remote,path,created}
}
