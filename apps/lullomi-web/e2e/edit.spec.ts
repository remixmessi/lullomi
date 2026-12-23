import {test,expect,type Page} from '@playwright/test'
import {start,button,original,newBook} from './fixture'

async function chooseText(p:Page,chars:number) {
 await p.locator('.tiptap').evaluate((e,n)=>{
  e.focus();const node=e.querySelector('p')!.firstChild!;const end=Array.from(node.textContent!).slice(0,n).join('').length
  window.getSelection()!.setBaseAndExtent(node,0,node,end)
 },chars)
}
test('批注书签按码点定位，丢失后从初始版本重新绑定',async({page:p})=>{
 await start(p);await newBook(p);const editor=p.locator('.tiptap')
 await editor.fill('🌊远航。');await chooseText(p,2);await expect(p.getByText(/已选中正文/)).toBeVisible();await p.getByTitle('批注与书签').click()
 await expect(p.getByText('已选中 2 字')).toBeVisible();await p.getByLabel('批注内容').fill('留意开篇');await button(p,'添加批注').click();await expect(p.getByText('留意开篇')).toBeVisible()
 await p.getByRole('button',{name:/^书签/}).click();await button(p,'添加书签').click();await expect(p.getByText('🌊远',{exact:true}).first()).toBeVisible()
 await editor.fill('靠岸。');await expect(p.getByText('待定位',{exact:true})).toBeVisible();await button(p,'回看原文').click();await expect(p.getByRole('dialog').locator('mark')).toHaveText('🌊远');await button(p,'关闭').click()
 await chooseText(p,2);await button(p,'绑定到选区').click();await editor.fill('船已靠岸。');await expect(p.getByText('已同步',{exact:true})).toBeVisible()
 await button(p,'定位原文').click();await expect.poll(()=>p.evaluate(()=>window.getSelection()?.toString())).toBe('靠岸');p.once('dialog',d=>d.accept());await button(p,'移除书签').click();await expect(button(p,'移除书签')).toHaveCount(0)
})
for (const shared of [true,false])test((shared?'共享设备':'个人设备')+'断线阻止切章，重连保存后立即切章不丢稿',async({page:p,context})=>{
 await start(p,shared);await original(p);const editor=p.locator('.tiptap');const other=p.locator('.leftPane').getByText('风向',{exact:true});const url=p.url()
 await context.setOffline(true);await editor.fill('离线写下的雨声。');await other.click();await expect(p.getByText(/连接中断/)).toBeVisible();expect(p.url()).toBe(url)
 const count=()=>p.evaluate(async()=>{
  const name='lullomi-writing'
  if(!(await indexedDB.databases()).some(db=>db.name===name))return 0
  return new Promise<number>((resolve,reject)=>{
   const request=indexedDB.open(name)
   request.onerror=()=>reject(request.error)
   request.onsuccess=()=>{
    const db=request.result
    try{
     const rows=db.transaction('copies').objectStore('copies').count()
     rows.onsuccess=()=>resolve(rows.result)
     rows.onerror=()=>reject(rows.error)
    }catch(error){reject(error)}finally{db.close()}
   }
  })
 })
 await expect.poll(count).toBe(shared?0:1);await context.setOffline(false);await expect(p.getByText('已同步',{exact:true})).toBeVisible();await expect.poll(count).toBe(0)
 await other.click();await expect(editor).toHaveText('海风吹过。');await editor.fill('切章之前的海风。');await p.locator('.leftPane').getByText(/靠岸/).click();await expect(editor).toHaveText('离线写下的雨声。');await other.click();await expect(editor).toHaveText('切章之前的海风。')
})
test('跨章逐处替换、预览后并发阻断、撤销与拆合',async({page:p,context})=>{
 await start(p);await original(p);const url=p.url();await p.getByText('作品概览与资料').click();await button(p,'卷章管理').click();await button(p,'全选章节').click();await button(p,'跨章替换').click();await p.getByLabel('查找文字').fill('。');await p.getByLabel('替换为').fill('！');await button(p,'逐处核对').click();await expect(p.getByText('匹配 3 处')).toBeVisible();await p.getByLabel('第 2 章第 1 处').uncheck();await button(p,'预览批量调整').click()
 const other=await context.newPage();await other.goto(url);await other.locator('.tiptap').fill('白帆。岸边。');await expect(other.getByText('已同步',{exact:true})).toBeVisible();await button(p,'确认替换 2 处').click();await expect(p.getByRole('dialog')).toContainText('本次操作已暂停');await button(p,'关闭').click();await button(p,'逐处核对').click();await expect(p.getByText('匹配 4 处')).toBeVisible();await p.getByLabel('第 3 章第 2 处').uncheck();await button(p,'预览批量调整').click();await button(p,'确认替换 3 处').click();await expect(p.getByText('批量调整已保存')).toBeVisible();await other.reload();await expect(other.locator('.tiptap')).toHaveText('白帆！岸边。')
 await p.reload();await button(p,'操作记录').click();await button(p,'预览撤销').first().click();await button(p,'确认撤销').click();await expect(p.getByText('已撤销操作')).toBeVisible();await other.reload();await expect(other.locator('.tiptap')).toHaveText('白帆。岸边。');await p.getByLabel(/靠岸/).check();await button(p,'拆分章节').click();await p.getByLabel('新章节标题').fill('岸边');await p.getByLabel('在第几字后拆分').fill('3');await button(p,'预览批量调整').click();await button(p,'确认拆分').click();await expect(p.getByText('共 4 章')).toBeVisible();await p.getByLabel(/靠岸/).check();await p.getByLabel(/岸边/).check();await button(p,'合并章节').click();await button(p,'预览批量调整').click();await button(p,'确认合并').click();await expect(p.getByText('共 3 章')).toBeVisible();await other.reload();await expect(other.locator('.tiptap')).toContainText('岸边。')
})
test('重名追加先比较，跳过一章，另一章保存为新修订',async({page:p})=>{
 await start(p);await original(p);await p.getByText('作品概览与资料').click();await p.getByText('追加旧稿').click();await p.locator('input[type=file]').setInputFiles({name:'新稿.txt',mimeType:'text/plain',buffer:Buffer.from('第一章 远航\n不能进入作品。\n第二章 靠岸\n船帆已收。')});await button(p,'预览分章').click();await button(p,'确认章节边界').click()
 await p.getByLabel('第 1 章处理方式').selectOption('skip');await p.getByLabel('第 2 章处理方式').selectOption('revision');await expect(p.getByText('白帆靠岸。')).toBeVisible();await expect(p.getByText('船帆已收。')).toBeVisible();await button(p,'确认导入').click();await expect(p.locator('.tiptap')).toHaveText('船帆已收。');await p.locator('.leftPane').getByText(/远航/).click();await expect(p.locator('.tiptap')).toHaveText('旧伤在左肩。')
})

test('写作台六种布局、左右停靠、稿纸保存、组词保护和只读对照',async({page:p})=>{
 await start(p);await original(p);const editor=p.locator('.tiptap');const layout=p.getByTitle('写作布局');const dialog=p.getByRole('dialog');let writes=0
 p.on('request',r=>{if(r.method()==='PUT'&&r.url().endsWith('/draft'))writes++})
 await editor.dispatchEvent('compositionstart');await editor.fill('暮色未尽。');await p.waitForTimeout(820);expect(writes).toBe(0);await editor.dispatchEvent('compositionend');await expect(p.getByText('已同步',{exact:true})).toBeVisible();expect(writes).toBe(1)
 for(const [name,expected] of [['策划','返回写作'],['精修','精修比稿'],['审稿','单章审稿'],['AI 主笔','生成第 3 章'],['辅助','写作助手'],['专注','退出专注']]){
 await layout.click();await dialog.getByRole('button',{name,exact:true}).click();await expect(p.getByText(expected,{exact:true})).toBeVisible();await expect(editor).toHaveText('暮色未尽。')}
 await p.keyboard.press('Escape');await layout.click();await p.getByLabel('目录停靠在右侧').check();await button(p,'保存当前布局').click();await expect(p.getByText('布局已保存')).toBeVisible();await p.getByTitle('稿纸设置').click();await p.getByLabel('主题').selectOption('warm');await button(p,'保存当前布局').click();await expect(dialog).toBeHidden();await p.reload();await expect(p.locator('main.desk')).toHaveClass(/warm.*reverse/);await button(p,'分屏').click();await dialog.getByRole('combobox').selectOption({index:1});await button(p,'分屏对读').click();await expect(p.locator('article.sheet')).toContainText('旧伤在左肩。');await expect(editor).toHaveText('暮色未尽。');await expect(p.locator('[contenteditable=true]')).toHaveCount(1)
})
