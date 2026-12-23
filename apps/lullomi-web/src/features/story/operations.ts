export const names={move:'移动分卷',rename:'批量改名',classify:'章节分类',reorder:'调整顺序',split:'拆分章节',merge:'合并章节',replace:'跨章替换'}
export type Kind=keyof typeof names
export function occurrences(text:string,find:string){
 const found:{before:string,after:string,selected:boolean}[]=[]
 if(!find)return found
 // String.indexOf advances by UTF-16 code units, like slicing. Only occurrence ordinals go to the API.
 let pos=0
 while((pos=text.indexOf(find,pos))!==-1){
   const before=Array.from(text.slice(Math.max(0,pos-48),pos)).slice(-22).join('')
   pos+=find.length
   const after=Array.from(text.slice(pos,pos+48)).slice(0,22).join('')
   found.push({before,after,selected:true})
 }
 return found
}
export function splitDraft(text:string,at:number){const chars=Array.from(text);if(!Number.isInteger(at)||at<=0||at>=chars.length)return;return [chars.slice(0,at).join(''),chars.slice(at).join('')]}
