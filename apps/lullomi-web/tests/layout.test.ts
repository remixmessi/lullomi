import {expect,test} from 'vitest'
import {normalize,defaults} from '../src/features/writing/layout'
test('布局只应用已知主题、字体和范围内的数字',()=>{
 expect(normalize({theme:'raw',font:'other',size:'30',spacing:NaN})).toEqual(defaults)
 expect(normalize({size:55,height:0,left:10000,right:-1,theme:'warm',reverse:true})).toMatchObject({size:32,height:1.4,left:360,right:300,theme:'warm',reverse:true})
})
