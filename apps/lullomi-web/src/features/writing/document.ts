import type {JSONContent} from '@tiptap/vue-3'
export type Row={id:string,text:string}
export function documentFor(rows:{id?:string,text?:string}[]):JSONContent{return {type:'doc',content:rows.map(r=>({type:'paragraph',attrs:{id:r.id},content:r.text?[{type:'text',text:r.text}]:[]}))}}
export function paragraphs(doc:JSONContent):Row[]{return (doc.content||[]).map(p=>({id:p.attrs?.id,text:(p.content||[]).map(c=>c.text||'').join('')}))}
// ProseMirror uses UTF-16 and two boundary positions per paragraph. The API uses code points and one LF.
export function offset(doc:JSONContent,pos:number){let n=0;for(const {text} of paragraphs(doc)){if(pos<=text.length+1)return n+Array.from(text.slice(0,Math.max(0,pos-1))).length;pos-=text.length+2;n+=Array.from(text).length+1}return Math.max(0,n-1)}

export function position(rows:Row[], index:number){
 let start=1
 for(const {text} of rows){const chars=Array.from(text);if(index<=chars.length)return start+chars.slice(0,Math.max(0,index)).join('').length
 index-=chars.length+1;start+=text.length+2}
 return Math.max(1,start-2)
}
export function anchorFor(rows:Row[],[start,end]:number[]){
 for(const row of rows){const length=Array.from(row.text).length
 if(start<=length)return end>start&&end<=length?{paragraph_id:row.id,range_start:start,range_end:end}:undefined
 start-=length+1;end-=length+1}
}
