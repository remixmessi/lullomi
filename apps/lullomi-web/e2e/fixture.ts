import {expect,type Page} from '@playwright/test'
export async function start(p:Page,shared=false){
const username='web_'+crypto.randomUUID().slice(0,10),password=crypto.randomUUID()
await p.goto('/');await p.getByText('注册账号',{exact:true}).click();await p.getByLabel('用户名',{exact:true}).fill(username);await p.getByLabel('密码',{exact:true}).fill(password)
await p.getByLabel('确认密码',{exact:true}).fill(password)
await button(p,'创建账号').click()
await p.getByLabel('我已单独保存恢复码').check()
await button(p,'前往登录').click()
await p.getByLabel('密码',{exact:true}).fill(password)
if(shared)await p.getByLabel('共享设备',{exact:true}).check();await p.getByRole('button',{name:'登录',exact:true}).click();await expect(p.getByText('从一本书开始')).toBeVisible();return {username,password}}
export const source={name:'渡口.txt',mimeType:'text/plain',buffer:Buffer.from('第一章 远航\n旧伤在左肩。\n海风吹过。\n第二章 靠岸\n白帆靠岸。')}
export const button=(p:Page,name:string)=>p.getByRole('button',{name,exact:true})
export async function original(p:Page){
 await p.goto('/import'); await p.locator('input[type=file]').setInputFiles(source);await button(p,'预览分章').click();await expect(p.getByText('渡口.txt · 2 章')).toBeVisible()
 await p.getByLabel('在第几行前拆分').fill('3');await button(p,'在此分章').click();await expect(p.getByLabel('章节标题')).toHaveValue('新章节');await p.getByLabel('章节标题').fill('风向');await button(p,'确认章节边界').click();await button(p,'确认导入').click();await expect(p.locator('.tiptap')).toHaveText('白帆靠岸。')
}
export async function newBook(p:Page){await p.goto('/new');await p.getByLabel('书名',{exact:true}).fill('雾港');await button(p,'创建并写第一章').click();await expect(p.locator('.tiptap')).toBeVisible()}
export async function finalize(p:Page){await button(p,'定稿').click();await button(p,'确认定稿').click();await expect(p.getByText('已定稿',{exact:true})).toBeVisible()}
