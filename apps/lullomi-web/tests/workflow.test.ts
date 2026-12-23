import {it,expect} from 'vitest'
import {initialFlow,orderedGraph,connect,disconnect,writerCount,inputAncestors,type Graph} from '../src/features/ai/workflow'
it('拒绝回环和重复映射，撤销连线清除相应输入',()=>{
 const graph=initialFlow();expect(()=>connect(graph,'writer','outline','text')).toThrow(/循环/)
 expect(()=>connect(graph,'outline','writer','outline')).toThrow(/占用/);expect(graph.edges).toHaveLength(2)
 disconnect(graph,'confirm_outline','writer');expect(graph.nodes[2].inputs).toEqual({});connect(graph,'outline','writer','plan');expect(orderedGraph(graph)[1].map(n=>n.id)).toEqual(['confirm_outline','writer'])
})

it('子流程统计主笔次数、拒绝嵌套循环和未绑定版本',()=>{
 const call={id:'c',type:'subflow',version_id:'v1'}
 const flow={id:'v1',definition:{nodes:initialFlow().nodes}}
 expect(writerCount([call,call],[flow])).toBe(2);expect(writerCount([call],[])).toBeNaN()
 expect(writerCount([call],[{id:'v1',definition:{nodes:[call]}}])).toBeNaN()
 expect(writerCount([call],[{id:'v1',definition:{requires_binding:true,nodes:[]}}])).toBeNaN()
})
it('条件来源必须在上游，断开时移除已失效的直接引用',()=>{
 const graph:Graph={nodes:[{id:'a',type:'outline'},{id:'c',type:'condition',source:'a',equals:true},{id:'b',type:'review',when:'c'}],edges:[['a','c'],['c','b']]}
 expect(inputAncestors(graph,'b').map(n=>n.id)).toEqual(['a','c']);disconnect(graph,'a','c');disconnect(graph,'c','b');expect(graph.nodes[1].source).toBeUndefined();expect(graph.nodes[2].when).toBeUndefined()
})

it('断开间接依赖后清除失效条件和映射，保留仍可到达的上游节点',()=>{
 const graph:Graph={nodes:[{id:'a',type:'outline'},{id:'b',type:'review'},{id:'c',type:'condition',source:'a',equals:true},{id:'d',type:'custom',when:'c',inputs:{plan:'a.output',pass:'c.approved'}}],edges:[['a','b'],['b','c'],['c','d'],['a','d']]}
 disconnect(graph,'a','b');expect(graph.nodes[2].source).toBeUndefined();expect(graph.nodes[3].when).toBe('c')
 disconnect(graph,'c','d');expect(graph.nodes[3].inputs).toEqual({plan:'a.output'});expect(graph.nodes[3].when).toBeUndefined()
})
