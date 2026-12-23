import {test,expect,type Page} from '@playwright/test'
import {start,button,original,finalize} from './fixture'

async function capture(p:Page,name:string){
 if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/'+name+'.png'})
}
async function narrow(p:Page,name:string){
 await p.setViewportSize({width:390,height:844});await expect.poll(()=>p.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);await capture(p,name+'-mobile');await p.setViewportSize({width:1440,height:960})
}
test('交接只复用同版记忆，换版仅沿用手记和待办，不调用模型',async({page:p})=>{
 await start(p);let calls=0;p.on('request',req=>{if(req.method()==='POST'&&req.url().endsWith('/tasks'))calls++});await original(p)
 await p.locator('.leftPane .item').filter({hasText:'风向'}).click();await expect(p.locator('.tiptap')).toHaveText('海风吹过。');await finalize(p)
 const url=p.url();await p.getByText('作品概览与资料').click();await button(p,'记忆与来源').click();await button(p,'新增').click()
 const dialog=p.getByRole('dialog');await dialog.getByLabel('名称',{exact:true}).fill('海风');await dialog.getByLabel('内容',{exact:true}).fill('风已起');await dialog.getByLabel('依据章节').selectOption({index:2});await dialog.getByLabel('选取原文').selectOption({index:1});await button(p,'保存').click();await expect(dialog).toBeHidden()
 await p.goto(url);await p.getByText('整理交接').click();await button(p,'复用同版结果').click();await p.getByLabel('本章摘要').fill('风吹过渡口。');await p.getByLabel('悬念与下一章切入点').fill('钥匙留在哪里？');await p.getByLabel('留给自己的待办').fill('下章找回钥匙');await capture(p,'handoff');await button(p,'确认交接').click();await expect(p.getByText('交接已确认')).toBeVisible()
 await p.getByText('返回写作台').click();await p.locator('.leftPane .item').filter({hasText:'靠岸'}).click();await expect(p.locator('.tiptap')).toHaveText('白帆靠岸。');await p.getByText('上章回顾').click();await expect(p.getByText('风吹过渡口。')).toBeVisible();await expect(p.getByText('下章找回钥匙')).toBeVisible();await capture(p,'recap');await narrow(p,'recap')
 await p.getByText('回看该章').click();await p.locator('.tiptap').fill('四下无风。');await finalize(p);await p.getByText('整理交接').click();await expect(p.getByText('交接依据已换版')).toBeVisible();await expect(p.getByText('风吹过渡口。')).toHaveCount(0);await expect(p.getByText('下章找回钥匙')).toBeVisible();await button(p,'只沿用手记与待办').click();await expect(p.getByLabel('本章摘要')).toHaveValue('');await expect(p.getByLabel('留给自己的待办')).toHaveValue('下章找回钥匙');await button(p,'保存交接草稿').click();await expect(p.getByText('交接草稿已保存')).toBeVisible();expect(calls).toBe(0)
})

test('发布队列保留空位，跳发不跨缺章，连读复制只取本章，手动登记可回看',async({page:p,context})=>{
 await context.grantPermissions(['clipboard-read','clipboard-write']);await start(p);await original(p);await finalize(p)
 await p.locator('.leftPane .item').filter({hasText:'远航'}).click();await expect(p.locator('.tiptap')).toHaveText('旧伤在左肩。');await finalize(p)
 await capture(p,'desk');await narrow(p,'desk');await p.getByText('作品概览与资料').click();await p.getByText('发布队列').click()
 const metrics=p.locator('.metrics');await expect(metrics).toContainText('总库存2 章');await expect(metrics).not.toContainText('天');await button(p,'修改日更目标').click();await p.getByLabel('每天发布几章').fill('1');await button(p,'保存目标').click();await expect(metrics).toContainText('可连续更新1 天');await capture(p,'releases');await narrow(p,'releases')
 await button(p,'调整顺序').click();await button(p,'预留缺章').click();await button(p,'保存顺序').click();await expect(button(p,'调整顺序')).toBeVisible();await p.reload();await expect(p.locator('.lines')).toContainText('缺章')
 await button(p,'预览并复制').last().click();await expect(p.locator('.copy')).toHaveText('白帆靠岸。');await button(p,'登记已发布').click();await p.getByLabel('平台或渠道').fill('独立专栏');await expect(p.getByText(/这是跳章登记/)).toBeVisible();await button(p,'保存发布记录').click();await expect(metrics).toContainText('下一章应发第一章 远航')
 await button(p,'读者预览').click();await button(p,'登记已发布').click();await p.getByLabel('平台或渠道').fill('独立专栏');await button(p,'保存发布记录').click();await expect(metrics).toContainText('下一章应发风向');await expect(metrics).toContainText('连续可发0 章')
 await p.locator('.lines').getByText('继续写').click();await expect(p.locator('.tiptap')).toHaveText('海风吹过。');await finalize(p);await p.getByText('作品概览与资料').click();await p.getByText('发布队列').click();await button(p,'读者预览').click();await expect(p.locator('.tail')).toContainText('旧伤在左肩。');await button(p,'复制本章纯正文').click();await expect(p.getByText('已复制本章纯正文')).toBeVisible();expect(await p.evaluate(()=>navigator.clipboard.readText())).toBe('海风吹过。');await p.getByRole('button',{name:'发布队列'}).click();await p.reload();await p.locator('summary').filter({hasText:'发布记录'}).click();await expect(p.getByText(/独立专栏/)).toHaveCount(2)
})
