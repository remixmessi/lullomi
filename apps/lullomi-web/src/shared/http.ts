import type {components} from './api'
import {ref} from 'vue'
export type S=components['schemas']
export type Book=S['Book']
export type Draft=S['Draft']
export type Chapter=S['ChapterInfo']
export const prefix='/api/v1'
export const project=(book:Book)=>'/projects/'+book.id
export const branch=(book:Book)=>project(book)+'/branches/'+book.main_branch_id
export const chapter=(book:Book,id:string)=>branch(book)+'/chapters/'+id
export class Problem extends Error{constructor(public status:number,public code:string,message:string){super(message)}}
const labels:Record<string,string>={invalid_timezone:'无法识别时区，请从建议列表选择。',target_changed:'模型配置或地址已变化，请刷新模型并重新核对。',endpoint_forbidden:'此地址尚未获得站点核准，请联系部署者。',invalid_endpoint:'模型地址不可用。请检查 HTTPS 地址或由部署者核准的内网地址。',authorization_required:'请先在模型管理中核对并授权当前地址。',model_key_missing:'站点尚未配置模型主密钥，请联系部署者。',missing_mail_config:'请先在部署环境配置发信服务。',mail_unavailable:'发信服务暂时无法连接，已保留原设置。',backup_not_configured:'请部署者先配置站点备份目录。',binding_required:'请先绑定所需的个人资源。',invalid_archive:'无法读取压缩包，请核对文件格式。',version_conflict:'记录已更新，请保留输入并重新核对。',not_final:'定稿已变更，请重新核对正文。',already_released:'本章已经登记过其他发布版本。',queue_changed:'目录或发布顺序已变化，请重新读取队列。',stale_preview:'范围、正文或模型已变化，请重新预览。',stale_review:'稿件已换版，请重新审稿',asset_revoked:'资料授权已撤销，请刷新本章资料后重新预览',stale_context:'本章资料或模型配置已变化，请重新预览',directory_changed:'目录或正文有变化，本次操作已暂停。请重新预览。',locked:'所选内容已锁定，请检查锁定范围',missing_evidence:'缺少有效的定稿证据，请重新核对原文',stale_revision:'原文已换版，请刷新后再操作',stale_question:'定稿、目录或模型配置已变化，请重新预览提问范围。',invalid_credentials:'用户名、邮箱或密码有误',verification_required:'请先完成邮箱验证',invite_required:'请检查邀请码是否有效',external_forbidden:'尚未授权作品外发，请先检查模型与作品设置',stale_candidate:'候选依据已变化，请重新预览',invalid_preview:'目录或模型配置已变化，请重新预览',session_expired:'登录已过期，请用原账号重新登录',invalid_encoding:'请将文件另存为 UTF-8 再导入',csrf_failed:'会话已变化，请刷新并重新登录'}
let csrf=''
export function credentials(token=''){csrf=token}
export async function api<T>(path:string,method='GET',body?:unknown,etag?:string,key=crypto.randomUUID() as string,signal?:AbortSignal):Promise<T>{
const headers=new Headers()
if(method!=='GET'){
 if(!csrf) csrf=(await api<S['Csrf']>('/auth/csrf')).csrf_token
 headers.set('X-CSRFToken',csrf);headers.set('Idempotency-Key',key);if(etag)headers.set('If-Match',etag)
 if(body!==undefined && !(body instanceof FormData))headers.set('Content-Type','application/json')
}
const response=await fetch(prefix+path,{method,headers,signal,cache:'no-store',credentials:'same-origin',body:body instanceof FormData?body:JSON.stringify(body)})
if(!response.ok){const error=await response.json().catch(()=>({}));if(error.code==='csrf_failed')csrf='';if(response.status===401 && !path.startsWith('/auth/')&&path!=='/me')window.dispatchEvent(new Event('expired'));
 const registrationConflict=path==='/auth/register' && error.code==='conflict'
 const detail=registrationConflict?'记录已存在，请检查名称或邮箱':labels[error.code]||error.message
 throw new Problem(response.status,error.code,detail||'服务暂时不可用，请稍后重试')
}
return response.json()
}
export async function list<T>(path:string){const rows:T[]=[];let cursor:number|null=0;do{const page:{items:T[],next_cursor:number|null}=await api(path+(path.includes('?')?'&':'?')+'cursor='+cursor);rows.push(...page.items);cursor=page.next_cursor}while(cursor!=null);return rows}
export function upload<T>(path:string,file:File){const form=new FormData();form.append('file',file);return api<T>(path,'POST',form)}
export function download(file:string,name:string){const a=document.createElement('a');a.href=prefix+'/files/'+file;a.download=name;a.click()}
export function saveText(name:string,text:string){const url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),3000)}
export const message=(err:unknown)=>err instanceof TypeError?'连接中断，请检查网络状态。提交结果不明时请先刷新核对。':err instanceof Error?err.message:'操作未完成'
export function useAction(){const error=ref(''),busy=ref(false);async function run(job:()=>Promise<unknown>){if(busy.value)return;busy.value=true;error.value='';try{await job()}catch(e){error.value=message(e)}finally{busy.value=false}}return {error,busy,run}}
export function modelTitle(p:S['ModelProfileInfo']) {
  return p.settings?.alias ? p.settings.alias + ' (' + p.model_name + ')' : p.model_name
}
export async function profiles(){
  const data=await api<S['ConnectionInfoPage']>('/connections')
  return data.items.flatMap(c=>c.profiles.map(p=>({
    id:p.id,endpoint:c.endpoint,title:c.name+' · '+modelTitle(p),
    availableForSubagents:p.settings?.available_for_subagents,
  })))
}
export const taskLabels:Record<string,string>={running:'运行中',queued:'等待执行',paused:'已暂停',awaiting_confirmation:'等待确认',uncertain:'结果不明，请先核对',failed:'执行失败',stale:'依据已变化',completed:'已完成',cancelled:'已取消'}
