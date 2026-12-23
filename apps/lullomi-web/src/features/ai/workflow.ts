export const labels:Record<string,string>={outline:'章纲策划',author_confirm:'作者确认',write_candidate:'正文生成',review:'审稿',compare:'比稿',revise:'修订',author_review:'作者终审',knowledge:'知识检索',memory:'记忆处理',context:'上下文',condition:'条件分支',subflow:'子流程',custom:'自定义节点'}
export const modelNodes=['outline','write_candidate','review','compare','revise']
export type Step={id:string,type:string,operation?:string,when?:string,source?:string,equals?:string|number|boolean,version_id?:string,revision_checks?:string[],inputs?:Record<string,string>,prompt?:string,agent_version_id?:string,model_profile_id?:string,optional?:boolean,rounds?:number,x?:number,y?:number}
export type Graph={nodes:Step[],edges:[string,string][]}
export function initialFlow():Graph{return {nodes:[{id:'outline',type:'outline',prompt:'为本章列出场景与转折。'},{id:'confirm_outline',type:'author_confirm',inputs:{text:'outline'}},{id:'writer',type:'write_candidate',inputs:{outline:'confirm_outline'},prompt:'按作者确认的章纲写本章正文。'}],edges:[['outline','confirm_outline'],['confirm_outline','writer']]}}
export function stepsOf(definition?:Record<string,unknown>):Step[]{return (definition?.nodes as Step[])||[]}
export function orderedGraph(graph:Graph){
 const done=new Set<string>(),groups:Step[][]=[]
 while(done.size<graph.nodes.length){
 const next=graph.nodes.filter(n=>!done.has(n.id)&&graph.edges.every(([a,b])=>b!==n.id||done.has(a)))
 if(!next.length)throw Error('连线形成循环或引用了缺失节点。请调整连接。')
 groups.push(next);next.forEach(n=>done.add(n.id))
 }
 return groups
}
export function connect(graph:Graph,from:string,to:string,name:string){
 const target=graph.nodes.find(n=>n.id===to)
 if(!target||from===to||!graph.nodes.some(n=>n.id===from))throw Error('请选择不同的起点与终点。')
 if(name&&target.inputs?.[name]&&target.inputs[name]!==from)throw Error('输入名称已被占用，请先断开原来的连接。')
 const edge:[string,string]=[from,to]
 if(!graph.edges.some(([a,b])=>a===from&&b===to)){
  orderedGraph({...graph,edges:[...graph.edges,edge]});graph.edges.push(edge)
 }
 if(name)target.inputs={...target.inputs,[name]:from}
}
export function disconnect(graph:Graph,from:string,to:string){
 graph.edges=graph.edges.filter(([a,b])=>a!==from||b!==to)
 // A disconnected edge can invalidate condition references further down the graph.
 for(const node of graph.nodes){
  const available=new Set(inputAncestors(graph,node.id).map(n=>n.id))
  if(node.when&&!available.has(node.when))delete node.when
  if(node.source&&!available.has(node.source))delete node.source
  if(node.inputs)node.inputs=Object.fromEntries(Object.entries(node.inputs).filter(([,v])=>available.has(v.replace(/\.(output|approved)$/,''))))
 }
}

// Count every occurrence, including repeated uses of the same saved version.
export type SavedFlow={id:string,definition:Record<string,unknown>}
export function writerCount(nodes:Step[],flows:SavedFlow[],trail:string[]=[]):number{
 let writers=0
 for(const n of nodes){
  if(n.type==='write_candidate')writers++
  if(n.type!=='subflow')continue
  const child=flows.find(f=>f.id===n.version_id)
  if(!child||child.definition.requires_binding||trail.includes(child.id)||trail.length>=4)return NaN
  writers+=writerCount(stepsOf(child.definition),flows,[...trail,child.id])
 }
 return writers
}
export function inputAncestors(graph:Graph,id:string){
 const upstream=new Set<string>()
 const visit=(to:string)=>{for(const [a,b] of graph.edges)if(to===b&&!upstream.has(a)){upstream.add(a);visit(a)}}
 visit(id);return graph.nodes.filter(n=>upstream.has(n.id))
}
