import {it,expect} from 'vitest'
import {documentFor,paragraphs,offset} from '../src/features/writing/document'
import {splitAt,joinNext} from '../src/features/import/boundaries'
it('保留段落锚点、空行与中文码点位置',()=>{
const rows=['甲🌙','','最后一段'].map(text=>({id:crypto.randomUUID(),text}))
const doc=documentFor(rows); expect(paragraphs(doc)).toEqual(rows);expect(offset(doc,4)).toBe(2);expect(offset(doc,8)).toBe(4)
})
it('拆分和合并不吞掉下一段正文',()=>{const all=[{title:'开篇',start:0,end:5,heading:true}];splitAt(all,0,2);expect(all[1]).toMatchObject({heading:false,start:2,end:5});joinNext(all,0);expect(all).toEqual([{title:'开篇',start:0,end:5,heading:true}])})
import {position,anchorFor} from '../src/features/writing/document'
it('审稿与批注的中文、换行和非 BMP 字符往返定位',()=>{
 const rows=[{id:'one',text:'桥🌊'},{id:'two',text:'船🌙入港'}];const doc=documentFor(rows)
 for(let n=0;n<=7;n++)expect(offset(doc,position(rows,n))).toBe(n)
 expect(anchorFor(rows,[4,6])).toEqual({paragraph_id:'two',range_start:1,range_end:3});expect(anchorFor(rows,[1,4])).toBeUndefined()
})
import {parseFrames} from '../src/shared/events'
it('事件断帧和重连保留半帧，仅消费新序号',()=>{
 const frame='id: 1\r\nevent: delta\r\ndata: {"generation":1,"data":{"text":"潮"}}\r\n\r\n'
 const first=parseFrames(': heartbeat\n\n'+frame.slice(0,-1),0);expect(first.last).toBe(0)
 const second=parseFrames(first.rest+'\n'+frame,first.last);expect(second.events.map(e=>e.payload.data.text)).toEqual(['潮']);expect(parseFrames(frame,second.last).events).toHaveLength(0)
})
import {occurrences,splitDraft} from '../src/features/story/operations'
it('跨章替换逐处计数，不重叠，不执行正则，拆分不截断码点',()=>{
 expect(occurrences('甲甲甲','甲甲')).toHaveLength(1);expect(occurrences('海🌊.🌊.','🌊.')).toHaveLength(2)
 expect(occurrences('甲乙','')).toEqual([]);expect(splitDraft('白🌙帆',2)).toEqual(['白🌙','帆']);expect(splitDraft('🌙',1)).toBeUndefined()
})

import {findRanges, protectedChange} from '../src/features/writing/find'
it('本章字面查找按段返回编辑器位置，保护内容按码点核对',()=>{
 const rows=[{id:'a',text:'🌙云.云.'},{id:'b',text:'云.'}]
 expect(findRanges(rows,'云.').map(x=>[x.from,x.to])).toEqual([[3,5],[5,7],[9,11]])
 expect(findRanges(rows,'云.云.云.')).toHaveLength(0)
 const locks=[{paragraph_id:'a',range_start:1,range_end:3}]
 expect(protectedChange(rows,[{...rows[0],text:'🌙云.雾.'}],locks)).toBe(false)
 expect(protectedChange(rows,[{...rows[0],text:'🌙雾.云.'}],locks)).toBe(true)
})
