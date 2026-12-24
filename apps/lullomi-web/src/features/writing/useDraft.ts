import {ref,shallowRef,onBeforeUnmount,onMounted,computed} from 'vue'
import {Editor} from '@tiptap/vue-3'
import Document from '@tiptap/extension-document'
import Paragraph from '@tiptap/extension-paragraph'
import Text from '@tiptap/extension-text'
import UniqueID from '@tiptap/extension-unique-id'
import {UndoRedo} from '@tiptap/extensions'
import {onBeforeRouteLeave,onBeforeRouteUpdate} from 'vue-router'
import {api,Problem,message,type Draft} from '../../shared/http'
import {session,copies,copyWriter,discardCopy,protectDraft,type Copy} from '../../shared/session'
import {offset,paragraphs,documentFor,type Row} from './document'
export function useDraft(){
const user=session(),owner=user.me!.id,personal=!user.shared
const editor=shallowRef<Editor>(),draft=shallowRef<Draft>(),dirty=ref(false),saving=ref(false),problem=ref(''),conflict=shallowRef<{remote:Draft,local:Copy}>(),composing=ref(false),words=ref(0),selection=shallowRef<[number,number]>(),localOnly=ref(false),path=ref('')
let writer=copyWriter()
const clearProtection=protectDraft(owner,()=>dirty.value||composing.value)
let timer:number|undefined,revision=0,lastRequest='',copyId=crypto.randomUUID() as string,live=true,inflight:Promise<boolean>|undefined
const status=computed(()=>conflict.value?'版本冲突':composing.value?'输入中':saving.value?'同步中…':dirty.value?localOnly.value?'仅存本机':'待保存':draft.value?'已同步':'读取中…')
function change(){if(!live)return;dirty.value=true;localOnly.value=false;problem.value='';revision++;lastRequest=crypto.randomUUID();clearTimeout(timer);if(!composing.value){timer=window.setTimeout(()=>void flush(),650);void backup()}}
function snapshot():Copy{const rows=paragraphs(editor.value!.getJSON());return{key:copyId,owner,path:path.value,etag:draft.value!.etag,paragraphs:rows,time:Date.now(),request:lastRequest}}
async function backup(){if(!editor.value||!dirty.value)return;const seq=revision;const copy=snapshot();words.value=copy.paragraphs.reduce((n,r)=>n+Array.from(r.text.replace(/\s/g,'')).length,0);if(!personal)return;try{const row=await writer.write(copy);if(seq===revision&&dirty.value){copyId=row.key;localOnly.value=true}}catch{problem.value='本机存储不可用，请保持页面开启并确认同步。'}}
function render(current:Draft,rows=current.content_json){
 editor.value?.destroy();draft.value=current;words.value=current.word_count;dirty.value=false;localOnly.value=false;problem.value='';selection.value=undefined;composing.value=false
 editor.value=new Editor({extensions:[Document,Paragraph,Text,UndoRedo,UniqueID.configure({types:['paragraph'],attributeName:'id',generateID:()=>crypto.randomUUID()})],content:documentFor(rows),enableInputRules:false,enablePasteRules:false,
 editorProps:{attributes:{role:'textbox','aria-label':'章节正文',spellcheck:'false'},handleDOMEvents:{compositionstart:()=>{clearTimeout(timer);composing.value=true;return false},compositionend:()=>{composing.value=false;if(dirty.value){void backup();timer=window.setTimeout(()=>void flush(),650)}return false}}},
 onUpdate:change,onSelectionUpdate:({editor:e})=>{const {from,to}=e.state.selection;if(from===to){selection.value=undefined;return}const doc=e.getJSON();selection.value=[offset(doc,from),offset(doc,to)]}})
}
async function open(url:string,selectedCopy?:string){
 const found=personal?await copies.where('path').equals(url).filter(row=>row.owner===owner&&!row.newChapter).sortBy('time'):[]
 const ordered=selectedCopy!==undefined?found.filter(row=>row.key===selectedCopy):found.reverse()
 if(selectedCopy!==undefined&&!ordered.length)throw Error('指定的本机副本已不存在或不属于本章。写作台保持只读。')
 const d=await api<Draft>(url+'/draft');if(!live)return;path.value=url;copyId=crypto.randomUUID();writer=copyWriter();render(d)
 if(!personal)return;for(const other of ordered){
 if(other.paragraphs.map(p=>p.text).join('\n')===d.plain_text){await discardCopy(other);continue}
 conflict.value={remote:d,local:other};break}
}
async function persist(){saving.value=true;clearTimeout(timer);const seq=revision;const local=snapshot();const plain=local.paragraphs.map(r=>r.text).join('\n')
try{
 const result=await api<Draft>(path.value+'/draft','PUT',{plain_text:plain,content_json:local.paragraphs},local.etag,local.request)
 draft.value=result;if(seq===revision){dirty.value=false;problem.value='';if(personal)await writer.acknowledge(local)}else await backup();return true
}catch(e){if(e instanceof Problem&&e.status===412){const remote=await api<Draft>(path.value+'/draft');conflict.value={remote,local:snapshot()}}else problem.value=message(e);return false}finally{saving.value=false}}
async function flush():Promise<boolean>{while(inflight){if(!await inflight)return false;}if(composing.value||conflict.value)return false;if(!dirty.value)return true;if(!live||user.me?.id!==owner)return false
 inflight=persist().catch(e=>{problem.value=message(e);return false}).finally(()=>{inflight=undefined});if(!await inflight)return false;return dirty.value?flush():true}
async function resolve(choice:'local'|'remote'|'both'){
const {remote,local}=conflict.value!;if(choice==='remote'&&!confirm('放弃此份本机修改，使用服务器稿件？'))return
conflict.value=undefined;copyId=local.key
if(choice==='remote'){render(remote);writer=copyWriter();copyId=crypto.randomUUID();if(personal)await discardCopy(local);return}
writer=copyWriter(local)
const rows:Row[]=local.paragraphs.map(p=>({...p,id:crypto.randomUUID()}))
render(remote,choice==='both'?[...remote.content_json,...rows]:local.paragraphs);change();await flush()
}
function unload(e:BeforeUnloadEvent){if(dirty.value||composing.value||conflict.value){e.preventDefault();e.returnValue=true}}
function online(){if(dirty.value)void flush()}
onMounted(()=>{window.addEventListener('beforeunload',unload);window.addEventListener('online',online)})
onBeforeRouteLeave(flush)
onBeforeRouteUpdate(flush)
onBeforeUnmount(()=>{live=false;clearTimeout(timer);editor.value?.destroy();window.removeEventListener('beforeunload',unload);window.removeEventListener('online',online)})
return{draft,editor,dirty,composing,status,saving,problem,words,conflict,selection,open,render,flush,resolve,path,clearProtection}
}
