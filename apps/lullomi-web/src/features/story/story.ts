import type {S} from '../../shared/http'
type Outline=S['OutlineNodeInfo']
export function ordered(rows:Outline[]){
 const children=new Map<string|null,Outline[]>()
 for(const row of rows){const items=children.get(row.parent_id)||[];items.push(row);children.set(row.parent_id,items)}
 const result:{node:Outline,depth:number}[]=[]
 function visit(parent:string|null,depth:number){
 for(const node of (children.get(parent)||[]).sort((a,b)=>a.position-b.position)){
 result.push({node,depth});visit(node.id,depth+1)
 }}
 visit(null,0);return result
}
export function describeRule(value:unknown){
 if(typeof value==='string')return {normal:value,exceptions:{}}
 const spec=value as {default?:string,exceptions?:Record<string,string>}|null
 return {normal:spec?.default||'',exceptions:spec?.exceptions||{}}
}
export const statuses:Record<string,string>={planned:'待埋设',planted:'已埋设',reinforced:'已强化',deferred:'已延期',resolved:'已回收',abandoned:'已放弃',accepted:'已确认',pending:'待审核',rejected:'已拒绝',revoked:'已撤回',stale:'依据已换版'}
export const hintActions:Record<string,string>={plant:'埋设',reinforce:'强化',resolve:'回收',defer:'延期',abandon:'放弃'}
