import { describe, expect, it } from 'vitest'
import type { Copy, PaperCache } from '../src/shared/session'
import { offlineTarget } from '../src/features/writing/copyTarget'

const base = '/projects/b/branches/main'
const cache = {owner:'a', base, chapters:[{id:'c2'},{id:'c3'}], drafts:[{chapter_id:'c2'}]} as PaperCache
const copy = (key:string,id:string,owner='a'):Copy => ({key,path:base+'/chapters/'+id,owner,etag:'',request:key,paragraphs:[],time:0})
const rows = [copy('recent','c3'),copy('old','c2'),copy('foreign','c2','other')]
describe('offline writing address', () => {
  it('never substitutes another chapter for an explicit address', () => {
    expect(offlineTarget(cache,rows,'c9')).toBeUndefined()
    expect(offlineTarget(cache,rows,'c2')).toBe('old')
    expect(offlineTarget(cache,rows.slice(0,1),'c2')).toBe('c2')
  })
  it('requires exact copy identity and accepts an exact offline-created chapter', () => {
    for(const key of ['recent','missing','foreign','']) expect(offlineTarget(cache,rows,'c2',key)).toBeUndefined()
    const row={...copy('new','local'),newChapter:{id:'local',title:'合成新章',volume:null}}
    expect(offlineTarget(cache,[row],'local','new')).toBe('new')
    expect(offlineTarget(cache,[row],'c2','new')).toBeUndefined()
    expect(offlineTarget(cache,[{...row,path:row.path+'/nested'}],'local','new')).toBeUndefined()
  })
})
