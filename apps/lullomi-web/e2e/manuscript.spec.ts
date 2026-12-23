import {test,expect} from '@playwright/test'
import {readFile} from 'node:fs/promises'
import {start,button,original,finalize} from './fixture'
test('旧稿纠正分章，手写定稿、另存修订、恢复、搜索和三种导出',async({page:p})=>{
 await start(p);let ai=0;p.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/tasks'))ai++})
 await original(p);const editor=p.locator('.tiptap');await editor.fill('白帆靠岸。雨停了。');await finalize(p);await editor.fill('手动修订。');await expect(p.getByText('已同步',{exact:true})).toBeVisible();await button(p,'历史').click();await p.getByRole('button',{name:/第 2 版/}).click();await button(p,'恢复为新草稿').click();await expect(editor).toHaveText('白帆靠岸。雨停了。');await expect(p.getByText('修订稿')).toBeVisible()
 await p.getByTitle('查找',{exact:true}).click();await p.getByPlaceholder('搜索当前作品的正文').fill('旧伤');await button(p,'搜索').click();await p.getByText('旧伤在左肩。').click();await expect(editor).toHaveText('旧伤在左肩。');await p.getByText('作品概览与资料').click();await p.getByRole('button',{name:'导出与备份'}).first().click()
 for(const label of ['TXT 阅读稿','Markdown 阅读稿','作品包']){const [f]=await Promise.all([p.waitForEvent('download',{timeout:6000}),button(p,label).click()]);const data=await readFile(await f.path(),'utf8');if(label==='作品包'){expect(JSON.parse(data)).toBeTruthy();await p.goto('/restore');await p.locator('input[type=file]').setInputFiles(await f.path());await expect(p.getByText('本次恢复 1 本')).toBeVisible()}else expect(data).toMatch(/旧伤在左肩。[^]*风向[^]*海风吹过。[^]*白帆靠岸。雨停了。/)}
 expect(ai).toBe(0)
})
test('世界规则与人物、树形大纲、伏笔和有定稿来源的手记',async({page:p})=>{
 await start(p);await original(p);await finalize(p);await p.getByText('作品概览与资料').click()
 const dialog=p.getByRole('dialog');async function add(tab:string,title:string,body:string){await button(p,tab).first().click();await button(p,'新增').click();await dialog.getByLabel('名称',{exact:true}).fill(title);await dialog.getByLabel('内容',{exact:true}).fill(body)}
 async function save(){await button(p,'保存').click();await expect(dialog).toBeHidden()}
 await add('世界观','雾岛','港口小城');await dialog.getByLabel('规则名称').fill('宵禁');await dialog.getByLabel('通常规则').fill('日落后禁止出港');await dialog.getByLabel('例外场景').fill('救险');await dialog.getByLabel('例外规则').fill('可点灯出海');await save();await p.reload();await expect(p.getByText('可点灯出海')).toBeVisible()
 await add('人物档案','守灯人','等一艘船');await button(p,'添加字段').click();await dialog.getByLabel('字段名').fill('所持物');await dialog.getByLabel('字段值').fill('铜铃');await save();await expect(p.getByText('铜铃')).toBeVisible();await button(p,'锁定人物').click();await expect(button(p,'解除锁定')).toBeVisible()
 await add('故事大纲','第一卷','渡口的秘密');await save();await add('故事大纲','风浪','失而复得');await dialog.getByLabel('上级节点').selectOption({label:'第一卷'});await save();await button(p,'剧情卡片').click();await expect(p.getByText('失而复得')).toBeVisible()
 await add('伏笔管理','暗号','铜铃留在港口');await save();await button(p,'更新进展').click();await dialog.getByLabel('依据章节').selectOption({index:3});await button(p,'记录事件').click();await expect(p.getByText('已埋设',{exact:true})).toBeVisible()
 await add('记忆与来源','到达','船已靠岸');await dialog.getByLabel('依据章节').selectOption({index:3});await dialog.getByLabel('选取原文').selectOption({index:1});await save();await button(p,'查看依据').click();await expect(p.getByText('白帆靠岸。')).toBeVisible()
 await button(p,'关闭').click();await button(p,'记忆审核策略 · 平衡').click();await p.getByLabel('严谨').check();await button(p,'保存策略').click();await expect(button(p,'记忆审核策略 · 严谨')).toBeVisible();await p.reload();await expect(button(p,'记忆审核策略 · 严谨')).toBeVisible()
 await button(p,'人物档案').first().click();await button(p,'历史状态').click();await expect(button(p,'记录状态')).toBeDisabled();await button(p,'解除锁定').click();await button(p,'记录状态').click();await dialog.getByLabel('已确认记忆').selectOption({index:1});await expect(dialog.getByLabel('定稿依据')).toContainText('白帆靠岸。');await dialog.getByLabel('状态名称').fill('所在地');await dialog.getByLabel('状态描述').fill('灯塔顶层');await button(p,'保存状态').click();await expect(p.getByText('灯塔顶层')).toBeVisible()
 await button(p,'角色所知').click();await button(p,'记录认知').click();await dialog.getByLabel('已确认记忆').selectOption({index:1});await dialog.getByLabel('获知章节').selectOption({index:3});await dialog.getByLabel('认知程度').selectOption('suspected');await button(p,'保存认知').click();await expect(p.getByText('怀疑',{exact:true})).toBeVisible();await p.reload();await button(p,'角色所知').click();await expect(p.getByText(/船已靠岸/)).toBeVisible()
 if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/character.png'})
 await button(p,'记忆与来源').click();p.once('dialog',d=>d.accept());await button(p,'撤回').click();await expect(p.getByText(/已撤回/)).toBeVisible();await button(p,'人物档案').first().click();await button(p,'角色所知').click();await expect(p.getByText('暂无有效认知')).toBeVisible();await button(p,'历史状态').click();await expect(p.getByText('暂无有效状态')).toBeVisible()
})

test('整书恢复先比较差异，另一标签改稿后须重新预览并保存回退版本',async({page:p,context})=>{
 await start(p);await original(p);await finalize(p);const url=p.url();await p.getByText('作品概览与资料').click();await button(p,'导出与备份').first().click();await button(p,'整书备份').click();await button(p,'创建整书备份').click();await expect(p.getByText('整书备份已创建')).toBeVisible()
 const other=await context.newPage();await other.goto(url);const editor=other.locator('.tiptap');await editor.fill('有风。');await expect(other.getByText('已同步',{exact:true})).toBeVisible();await button(p,'预览并恢复').click();const dialog=p.getByRole('dialog');await expect(dialog).toContainText('第二章 靠岸');await editor.fill('又起了风。');await expect(other.getByText('已同步',{exact:true})).toBeVisible();await button(p,'创建快照并恢复').click();await expect(dialog.getByRole('alert')).toContainText('有变化');await button(p,'重新预览').click();await expect(button(p,'创建快照并恢复')).toBeEnabled();if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/snapshot.png'})
 await button(p,'创建快照并恢复').click();await expect(p.getByText('恢复前自动保留')).toBeVisible();await other.reload();await expect(editor).toHaveText('白帆靠岸。');await button(p,'预览并恢复').click();await button(p,'创建快照并恢复').click();await expect(p.getByText('恢复前自动保留')).toHaveCount(2);await other.reload();await expect(editor).toHaveText('又起了风。')
})
