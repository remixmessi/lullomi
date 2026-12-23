import type {S} from '../../shared/http'
type Rows=S['ImportBoundary'][]
export function splitAt(rows:Rows,index:number,line:number){const row=rows[index];if(!Number.isInteger(line)||line<=row.start+Number(row.heading)||line>=row.end)throw Error('请选择本章中间的正文行');rows.splice(index+1,0,{title:'新章节',start:line,end:row.end,heading:false});row.end=line}
export function joinNext(rows:Rows,index:number){if(!rows[index+1])return;rows[index].end=rows[index+1].end;rows.splice(index+1,1)}
