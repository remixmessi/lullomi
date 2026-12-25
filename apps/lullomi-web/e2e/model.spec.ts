import {test,expect,type Page} from '@playwright/test'
import {createServer} from 'node:http'
import {start,source,button,newBook,original,finalize} from './fixture'
// Only the model protocol is simulated. The browser, API, database and worker are independent processes.
const calls:string[]=[]
let options: { model: string; max_tokens?: number; reasoning_effort?: string }
let waitForReading:Promise<void>|undefined
let rejectContinuity=false
let heldStream: Promise<void> | undefined
let analysisAttempt=0
let closedStreams=0
let continuePlanning: (() => void) | undefined
const server=createServer(async(req,res)=>{
 let raw='';req.setEncoding('utf8');for await(const chunk of req)raw+=chunk
 const body=JSON.parse(raw)
 options = {model: body.model, max_tokens: body.max_tokens, reasoning_effort: body.reasoning_effort}
 if(req.url!=='/v1/chat/completions'||body.model!=='local'||!body.stream){res.writeHead(400).end();return}
 const prompt=body.messages.at(-1).content as string;calls.push(prompt)
 const input=prompt.startsWith('{')?JSON.parse(prompt):{}
 let answer='暮色入港。\n灯火次第亮起。'
 if(analysisAttempt && input.kinds){
  analysisAttempt++
  if(analysisAttempt===3){res.writeHead(429).end();return}
  answer=JSON.stringify([{body:'雾中有人敲钟',quote:'不在正文里的话'}])
 }
 else if(rejectContinuity && input.node==='continuity'){
  rejectContinuity=false
  res.writeHead(429).end();return
 }
 else if(input.task==='review'&&input.node==='style')answer=JSON.stringify([{candidate_index:0,check:'文风一致性',comment:'建议保留灯火的意象'}])
 else if(input.task==='review'&&input.node==='continuity')answer='[]'
 else if(input.task==='resource_organize')answer=JSON.stringify({summary:'用雾笛标记潮汐',category:'海港',tags:['旧港','潮汐']})
 else if (input.task === 'book_discussion' && ['等首字', '等后文'].includes(input.question)) {
   res.on('close', () => { closedStreams++ })
   if (input.question === '等后文') {
     res.writeHead(200, { 'Content-Type': 'text/event-stream' })
     for (const content of ['{"reply":"', '一盏', '灯']) {
       res.write('data: ' + JSON.stringify({choices:[{delta:{content}}]}) + '\n\n')
       await new Promise(done=>setTimeout(done,240))
     }
   }
   return
 }
 else if (input.task === 'book_discussion' && input.question === '慢慢说') {
   res.writeHead(200, { 'Content-Type': 'text/event-stream' })
   const chunk = (content: string) => res.write('data: ' + JSON.stringify({choices: [{delta: {content}}]}) + '\n\n')
   chunk('{"reply":"' + '大海在门外。'.repeat(620))
   await new Promise(done => setTimeout(done, 240))
   chunk('潮汐。')
   await new Promise<void>(resolve => { continuePlanning = resolve; res.on('close', resolve) })
   chunk('读者还在看前文。"}')
   res.end('data: [DONE]\n\n')
   return
 }
 else if (input.task === 'book_discussion' && input.question === '寻找邮差' && body.tools) {
   const call={index:0,id:'call_1',type:'function',function:{name:'search_draft',arguments:JSON.stringify({query:'邮差'})}}
   res.writeHead(200, {'Content-Type':'text/event-stream'})
   res.end('data: '+JSON.stringify({choices:[{delta:{tool_calls:[call]},finish_reason:'tool_calls'}]})+'\n\ndata: [DONE]\n\n')
   return
 }
 else if(body.messages.at(-1).role==='tool')answer=JSON.stringify({reply:'找到了邮差。',changes:{}})
 else if (input.task === 'book_discussion' && input.question === '旧灯塔的三十年') {
   answer = JSON.stringify({
     reply: [
       '可以从灯塔熄灭的那一晚写起。三十年前，一艘邮船在岛外失踪。三十年后，岛上最后一个孩子收到了一封从船上寄来的信。',
       '信封上的邮戳是昨天。',
       '先让读者和孩子一起找寄信人。孩子去问岛上最后一位邮差，邮差看了看信封，只说，这种蓝色的印泥，已经停用了三十年。',
       '第一幕 · 一艘没有靠岸的船',
       '孩子在旧邮局的柜台底下找到一本投递簿。最后一页夹着半张船票，座位号和信封背后那行铅笔字一模一样。',
       '第二幕 · 被涂掉的名字',
       '投递簿上每年都有一封退信，地址都指向灯塔。孩子顺着小路走到塔下，门前晾着刚洗过的床单。',
       '第三幕 · 回信',
       '孩子要决定是否寄出回信。邮差愿意再跑最后一趟，前提是孩子亲口告诉他，灯塔里到底住着谁。',
       '灯塔里的住客会改变整个故事的走向。先定下这个人，下一步就能推敲他为什么一直没有离开。',
     ].join('\n\n'),
     follow_up: { prompt: '谁住在岛上？', options: ['守塔人', '远洋船员', '无人居住'] },
   })
 }
 else if(input.task==='book_discussion'){
  const second=input.history.length>0
  answer=JSON.stringify({
   reply:second?'她会开着邮船去寻找寄信人。':'是从谁手里收到的信？',
   directions:second?[]:['旧信','潮汐','守灯人'].map(title=>({title,body:title+'的故事'})),
   changes:second?{'书名':'明日来信','题材':'悬疑','主角与目标':'船长','作品简介':'从未来寄回的信','全书大纲':'追查来信的秘密','目标字数':'85000'}:{'主角与目标':'邮差','一句话灵感':'一封退回的信'},
  })
 }
 else if(input.task==='outline'&&input.input?.startsWith('{')&&input.prompt?.includes('selected')){
  const draft=JSON.parse(input.input);answer=JSON.stringify(draft.selected.map((key:string)=>draft.current?{chapter_id:key,title:'潮落时',body:'归船入港'}:{label:key,body:'潮水已经退去'}))
 }
 else if(input.task==='outline'&&input.prompt?.includes('三套不同')){
  const second=input.input.includes('为什么')
  answer=JSON.stringify(['潮汐','旧信','守灯人'].map((name,i)=>({title:(second?'追问':'')+name,body:(second?'继续':'')+['潮水带来一把钥匙','封口处印着海鸟','守灯人忘记了昨天'][i]})))
 }
 else if(input.prefix)answer='远处传来钟声。'
 else if(input.dimensions && input.text?.includes('缺角铜钱')){
  const first=input.chapter===1
  answer=JSON.stringify([
   {dimension:'情节结构',claim:first?'藏起信物':'打开暗格',kind:'observation',quote:input.text},
   {dimension:'伏笔与回收',claim:first?'铜钱初现':'缺口吻合',kind:'observation',quote:input.text,role:first?'setup':'payoff',clue:'缺角铜钱'}
  ])
 }
 else if(input.dimensions && input.text==='第二段。' && waitForReading){
  await waitForReading
  answer='[]'
 }
 else if(input.dimensions && input.text?.includes('🌊'))answer=JSON.stringify([
  {dimension:'文风',claim:'第一次出现灯影',quote:'灯影。',kind:'observation'},
  {dimension:'文风',claim:'暗示即将转场',quote:'夜深。',kind:'inference',exercise:'写一次停顿'},
  {dimension:'人物关系',claim:'尚待核实',quote:'书中没有的句子',kind:'observation'}
 ])
 else if(input.dimensions)answer=JSON.stringify(Object.keys(input.dimensions).map(dimension=>({dimension,claim:'以景物标明场景变化',quote:'白帆靠岸。',kind:'observation'})))
 else if(input.kinds)answer=JSON.stringify([{body:input.text,quote:input.text,importance:'ordinary',conflict:false,confidence:1}])
 else if(input.question)answer=JSON.stringify({answer:'船已到港',quote:'白帆靠岸。'})
 else if(input.check&&input.text.includes('白帆'))answer=JSON.stringify({comment:'考虑更具体的颜色',quote:'白帆',replacement:'银帆'})
 else if(input.check)answer=JSON.stringify({comment:'让景物更具体',quote:'灯火',replacement:'渔灯'})
 else if(prompt==='请回复 OK')answer='OK'
 res.writeHead(200,{'Content-Type':'text/event-stream'})
 if(heldStream && input.task==='write' && input.instruction?.startsWith('等待海风')){
  res.write('data: '+JSON.stringify({choices:[{delta:{content:'海面起雾，'}}]})+'\n\n')
  await heldStream
 }
 for(const content of [answer.slice(0,2),answer.slice(2)]){res.write('data: '+JSON.stringify({choices:[{delta:{content}}]})+'\n\n');await new Promise(done=>setTimeout(done,90))}
 res.end('data: {"usage":{"prompt_tokens":20,"completion_tokens":8}}\n\ndata: [DONE]\n\n')
})
test.beforeAll(async()=>{await new Promise<void>((resolve,reject)=>server.once('error',reject).listen(18646,'127.0.0.1',resolve))})
test.afterAll(async()=>{server.closeAllConnections();await new Promise<void>(resolve=>server.close(()=>resolve()))})
test.beforeEach(async({page:p})=>{
 calls.length=0;await start(p);await p.goto('/models');await p.getByLabel('显示名称').fill('本机验证');await p.getByLabel('服务地址').fill('http://127.0.0.1:18646/v1');await p.getByLabel('模型名称').fill('local');await button(p,'保存连接').click();await button(p,'测试连接').click();await expect(p.getByText('模型连接测试通过')).toBeVisible();expect(calls).toEqual(['请回复 OK'])
})
async function generate(p:Page,n:number){await button(p,'预览输入').click();await p.getByRole('button',{name:'生成第 '+n+' 章候选稿'}).click();await expect(p.getByText(/待审核/).first()).toBeVisible({timeout:10000})}
for(const old of [false,true])test((old?'旧稿':'新书')+'主笔，拒绝、采纳、手写和审稿定稿',async({page:p})=>{
 if(old)await original(p);else await newBook(p);const editor=p.locator('.tiptap');const first=old?'白帆靠岸。':'';expect(calls).toHaveLength(1)
 await p.locator('.modes').getByText('AI 主笔').click();await button(p,'允许本书使用外部模型').click();await generate(p,old?3:1);await expect(editor).toHaveText(first);await button(p,'拒绝').click();await expect(p.getByText(/已拒绝/)).toBeVisible();await generate(p,old?3:1);await button(p,old?'追加':'采纳为草稿').click();await expect(editor).toContainText('灯火');await p.locator('.modes').getByText('手写').click();await editor.press('ControlOrMeta+End');await p.keyboard.insertText('天黑了。');await expect(p.getByText('已同步',{exact:true})).toBeVisible();await button(p,'审稿').click();await button(p,'预览输入').click();await button(p,'开始单章审稿').click();await expect(p.getByText(old?'考虑更具体的颜色':'让景物更具体')).toBeVisible({timeout:10000});await button(p,'采纳修改').click({timeout:3000});await expect(editor).toContainText(old?'银帆靠岸。':'渔灯');await expect(editor).toContainText('天黑了。');await finalize(p);expect(calls).toHaveLength(4)
})
test('拆书只发送选章，六类报告、原文对读、摘编、导出与回看',async({page:p})=>{
 await p.goto('/study');await p.locator('input[type=file]').setInputFiles(source);await p.getByText('手动选章').click();await p.getByLabel(/靠岸/).check();await button(p,'预览拆书范围').click();await expect(p.getByText(/1 章 · 世界观/)).toBeVisible();expect(calls).toHaveLength(1);await button(p,'确认并开始拆书').click();await expect(p.getByRole('button',{name:'原文对读 1'})).toHaveCount(6,{timeout:12000});expect(calls).toHaveLength(2);expect(calls[1]).not.toContain('旧伤');await button(p,'原文对读 1').first().click();await expect(p.locator('mark')).toHaveText('白帆靠岸。');await p.getByLabel('摘编写法').fill('转场时用景物承接');await button(p,'保存笔记').click();await expect(p.getByText('已保存为私有笔记')).toBeVisible();const [f]=await Promise.all([p.waitForEvent('download',{timeout:6000}),button(p,'导出报告').click()]);expect(await f.failure()).toBeNull();
 const readingURL = p.url()
 await button(p, '账号菜单').click()
 await p.getByLabel('导航布局').selectOption('mixed')
 await expect(p).toHaveURL(readingURL)
 await expect(p.locator('mark')).toHaveText('白帆靠岸。')
 await p.reload()
 await expect(p.locator('mark')).toHaveText('白帆靠岸。')
 await expect(p).toHaveURL(readingURL)
 await button(p, '历次报告').click()
 await p.getByRole('button',{name:/已完成/}).click()
 await expect(button(p,'原文对读 1')).toHaveCount(6)
 await p.goto('/library');await expect(p.getByText('转场时用景物承接')).toBeVisible();await p.getByRole('link',{name:'通知'}).click();await p.getByText('查看来源').click();await expect(button(p,'原文对读 1')).toHaveCount(6);expect(calls).toHaveLength(2)
})
test('选区精修从两份候选各取一段，合并后保留选区外的文本',async({page:p})=>{
 await newBook(p);await button(p,'允许本书使用外部模型').click();const e=p.locator('.tiptap');await e.fill('前🌊原文后');await expect(p.getByText('已同步',{exact:true})).toBeVisible()
 await e.press('Home');await e.press('ArrowRight');await e.press('ArrowRight');await e.press('Shift+ArrowRight');await e.press('Shift+ArrowRight');await expect(p.getByText(/已选中正文/)).toBeVisible();await p.getByLabel('候选数量').selectOption('2');await generate(p,1);await button(p,'对照与合并').click();await p.getByLabel('第 1 稿第 1 段').check();await p.getByLabel('第 2 稿第 2 段').check();await button(p,'确认合并到草稿').click();await expect(e).toHaveText('前🌊暮色入港。灯火次第亮起。后');expect(calls).toHaveLength(3)
})
test('按书授权、场景例外与撤权，预览后更改授权不发送',async({page:p,context})=>{
 await newBook(p);const desk=p.url();await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();await p.getByText('作品概览与资料').click();await button(p,'世界观').click();await button(p,'新增').click()
 const dialog=p.getByRole('dialog');for(const [label,value] of Object.entries({名称:'海峡',规则名称:'准入',通常规则:'风暴禁航',例外场景:'急救',例外规则:'准许救援船通过',内容:'渡口'}))await dialog.getByLabel(label,{exact:true}).fill(value)
 await button(p,'保存').click();await expect(dialog).toBeHidden()
 const owner=await context.newPage();await owner.goto('/library');await button(owner,'新建手记').click();await owner.getByLabel('标题').fill('信号');await owner.getByLabel('手记正文').fill('铜铃响三声');await button(owner,'保存手记').click();await button(owner,'信号').click();await button(owner,'授权引用').click();await expect(owner.getByText('已允许该作品引用此资料')).toBeVisible()
 await p.goto(desk);await p.locator('.modes').getByText('AI 主笔').click();await button(p,'本章资料').click();await p.getByLabel('海峡').check();await p.getByLabel('适用场景').fill('急救');await p.getByLabel('信号').check();await button(p,'返回写作').click();await button(p,'预览输入').click();await expect(dialog).toContainText('准许救援船通过');await expect(dialog).toContainText('铜铃响三声');await expect(dialog).not.toContainText('风暴禁航')
 await button(owner,'信号').click();await button(owner,'撤销引用').click();await expect(owner.getByText('已撤销本书引用权限')).toBeVisible();await button(p,'生成第 1 章候选稿').click();await expect(dialog).toContainText('资料授权已撤销');expect(calls).toHaveLength(1)
 await button(p,'关闭').click();await button(p,'本章资料').click();await expect(p.getByLabel('信号')).toHaveCount(0);await button(p,'返回写作').click();await generate(p,1);expect(calls[1]).toContain('准许救援船通过');expect(calls[1]).not.toContain('铜铃响三声')
})
test('旧稿预览防换版，选一章再补全书，复用和失效',async({page:p,context})=>{
 await original(p);const url=p.url();await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();await p.getByText('作品概览与资料').click();await button(p,'旧稿分析').first().click();await p.getByLabel('手动选章').check();await p.getByLabel(/靠岸/).check();await button(p,'预览分析范围').click();expect(calls).toHaveLength(1)
 const other=await context.newPage();await other.goto(url);await other.locator('.tiptap').fill('白帆入港。');await expect(other.getByText('已同步',{exact:true})).toBeVisible();await button(p,'确认开始分析').click();await expect(p.getByRole('dialog')).toContainText('重新预览');expect(calls).toHaveLength(1);await button(p,'关闭').click()
 for(const n of [1,3]){
  if(n===3)await p.getByLabel('全书分析').check();await button(p,'预览分析范围').click();await expect(p.getByRole('dialog')).toContainText('可复用 '+(n===3?1:0)+' 章');await button(p,'确认开始分析').click();await expect(p.getByText('已覆盖 '+n+' 章',{exact:true})).toBeVisible({timeout:15000});expect(calls).toHaveLength(n+1)
 }
 expect(calls.filter(x=>x.includes('白帆入港'))).toHaveLength(1);await other.locator('.tiptap').fill('重新修订。');await expect(other.getByText('已同步',{exact:true})).toBeVisible();await p.reload();await expect(p.getByText(/覆盖记录已失效/)).toBeVisible();expect(calls).toHaveLength(4)
})
test('批量审稿按选章和检查项执行，查看证据，手动修改',async({page:p})=>{
 await original(p);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();await p.getByText('作品概览与资料').click();await button(p,'审稿中心').click();await p.getByLabel(/靠岸/).check();await p.getByLabel('剧情逻辑').check();await button(p,'预览审稿范围').click();await expect(p.getByRole('dialog')).toContainText('2 项');expect(calls).toHaveLength(1);await button(p,'确认开始审稿').click();await expect(p.getByText('考虑更具体的颜色')).toHaveCount(2,{timeout:12000});expect(calls).toHaveLength(3);await button(p,'定位原文').first().click();await expect(p.locator('mark')).toHaveText('白帆');await button(p,'关闭').click();await button(p,'采纳修改').first().click();await expect(p.getByText('已采纳')).toBeVisible();await p.getByRole('link',{name:'写作台',exact:true}).click();await expect(p.locator('.tiptap')).toHaveText('银帆靠岸。')
})
test('问这本书 · 另一标签换版后旧确认不会外发，重新预览显示实际配置', async ({page: p}) => {
  await original(p)
  await finalize(p)
  await button(p, '允许本书使用外部模型').click()
  await expect(button(p, '预览输入')).toBeVisible()
  await p.getByText('作品概览与资料').click()
  await button(p, '问这本书').click()
  await p.getByLabel('我的问题').fill('白帆')
  await p.getByLabel('回答方式').selectOption({ index: 1 })
  await button(p, '预览提问范围').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog).toContainText('原生联网搜索关闭')
  const other = await p.context().newPage()
  await other.goto('/models')
  await button(other, '模型配置').click()
  await button(other, '8Ki').click()
  await button(other, '保存配置').click()
  await expect(other.getByText('模型配置已保存')).toBeVisible()
  await other.close()
  await button(p, '确认提问').click()
  await expect(p.getByRole('alert')).toContainText('重新预览')
  await expect(dialog).toBeHidden()
  expect(calls).toHaveLength(1)
  await expect(p.getByLabel('我的问题')).toHaveValue('白帆')
  await button(p, '预览提问范围').click()
  await expect(dialog).toContainText('最大输出 8192')
  await button(p, '确认提问').click()
  await expect(p.getByText('船已到港')).toBeVisible({ timeout: 12000 })
  expect(calls).toHaveLength(2)
  expect(options.max_tokens).toBe(8192)
})

test('问这本书只查截止章内定稿，有证据才能摘记',async({page:p})=>{
 await original(p);await finalize(p);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();await p.getByText('作品概览与资料').click();await button(p,'问这本书').click();await p.getByLabel('我的问题').fill('白帆');await p.getByLabel('截止章节').selectOption({index:0});await button(p,'预览提问范围').click();await button(p,'确认查询').click();await expect(p.getByText('暂时无法确认')).toBeVisible();expect(calls).toHaveLength(1)
 await p.getByLabel('截止章节').selectOption({index:2});await p.getByLabel('回答方式').selectOption({index:1});await button(p,'预览提问范围').click();await button(p,'确认提问').click();await expect(p.getByText('船已到港')).toBeVisible({timeout:12000});await button(p,'查看原文').click();await expect(p.locator('mark')).toHaveText('白帆靠岸。');await button(p,'关闭').click();await button(p,'保存为手记').click();await expect(p.getByText('已保存到创作资源')).toBeVisible();await p.getByRole('link',{name:'任务',exact:true}).click();await button(p,'任务详情').first().click();await expect(p.getByText(/已记录 .* 条事件/)).toBeVisible();await p.getByRole('link',{name:'通知',exact:true}).click();await button(p,'标为已读').first().click();await expect(p.getByText('已读',{exact:true})).toBeVisible();await p.reload();await expect(p.getByText('已读',{exact:true})).toBeVisible();await p.getByText('查看来源').first().click();await expect(p.getByLabel('我的问题')).toHaveValue('白帆');await expect(p.getByText('船已到港')).toBeVisible();expect(calls).toHaveLength(2)
})
test('重新分章后选自定义模板，报告摘编文风并按书批准和撤销',async({page:p})=>{
 await newBook(p);await p.goto('/study');await p.locator('input[type=file]').setInputFiles(source);await button(p,'重新分章').click();const dialog=p.getByRole('dialog');await dialog.getByLabel('拆分行号').fill('3');await button(p,'在此分章').click();await dialog.getByLabel('章节名称').fill('风向');await button(p,'保存新目录').click();await expect(p.getByText('核对分章 · 共 3 章')).toBeVisible()
 await button(p,'自定义分析模板').click();await dialog.getByLabel('模板名称').fill('转场研究');await dialog.getByLabel('维度名称').fill('章末钩子');await dialog.getByLabel('我想知道').fill('如何留下疑问？');await button(p,'保存维度').click();await button(p,'保存并选用').click();await p.getByLabel('手动选章').check();await p.getByLabel(/靠岸/).check();await button(p,'预览拆书范围').click();await expect(dialog).toContainText('章末钩子');await button(p,'确认并开始拆书').click();await expect(button(p,'原文对读 1')).toHaveCount(1,{timeout:12000});expect(calls[1]).toContain('如何留下疑问');expect(calls[1]).not.toContain('旧伤');await button(p,'原文对读 1').click();await p.getByLabel('摘编写法').fill('用新景物收束段落');await button(p,'摘编为文风候选').click();await p.getByRole('link',{name:'审核文风'}).click();await expect(p.getByText('用新景物收束段落')).toBeVisible();await p.getByLabel('适用场景').fill('收尾');await button(p,'确认并授权').click();await expect(button(p,'撤销授权')).toBeVisible();await button(p,'撤销授权').click();await expect(p.getByText('已撤销',{exact:true})).toBeVisible();expect(calls).toHaveLength(2)
})
test('画布绑定技能与主笔，等待章纲时换模板版本，原任务按作者修改继续',async({page:p,context})=>{
 await button(p,'技能中心').click();await p.getByLabel('显示名称').fill('景物');await p.getByLabel('技能正文').fill('先写潮声');await button(p,'创建版本').click();await expect(p.getByText('已保存',{exact:true})).toBeVisible()
 await button(p,'智能体').click();await p.getByLabel('显示名称').fill('海港主笔');await p.getByLabel('角色提示词').fill('描写船只入港');await p.getByLabel(/绑定技能/).check();await p.getByLabel('检索手记素材').check();await p.getByLabel('手记素材',{exact:true}).uncheck();await expect(p.getByLabel('检索手记素材')).toBeDisabled();await p.getByLabel('手记素材',{exact:true}).check();await expect(p.getByLabel('检索手记素材')).not.toBeChecked();await p.getByLabel('检索手记素材').check();await button(p,'创建版本').click();await expect(p.getByText('已保存',{exact:true})).toBeVisible()
 await p.getByText('海港主笔 · v1').click();await button(p,'编辑此版本').click();await expect(p.getByLabel('检索手记素材')).toBeChecked();await button(p,'保存新版本').click();await expect(p.getByText('海港主笔 · v2')).toBeVisible()
 await button(p,'工作流').click();await button(p,'新建工作流').click();await p.getByLabel('流程名称').fill('灯塔写作');await button(p,'正文生成').click();await p.getByLabel('绑定智能体').selectOption({index:1});await button(p,'保存版本').click();await expect(p.getByText('已保存第 1 版')).toBeVisible();const other=await context.newPage();await other.goto(p.url())
 await newBook(p);await p.locator('.modes').getByText('AI 主笔').click();await button(p,'允许本书使用外部模型').click();await p.getByLabel('执行流程').selectOption({index:1});await p.getByText('本次模型与检索权限').click();await expect(p.getByLabel('检索手记素材')).not.toBeChecked();await p.getByLabel('检索手记素材').check();await p.getByLabel('最多检索轮数').selectOption('2');await button(p,'预览输入').click();await expect(p.getByRole('dialog')).toContainText('检索手记素材 · 最多 2 轮');await expect(p.getByRole('dialog')).toContainText('模型来源 · 任务模型');await expect(p.getByRole('dialog')).toContainText('技能 · 景物 · v1');await expect(p.getByRole('dialog')).toContainText(/海港主笔 · v[12]/);await button(p,'生成第 1 章候选稿').click();await expect(p.getByLabel('确认内容')).toBeVisible({timeout:10000});expect(calls).toHaveLength(2)
 await button(other,'工作流').click();await button(other,'编辑流程').click();await button(other,'正文生成').click();await other.getByLabel('绑定智能体').selectOption({index:0});await button(other,'保存版本').click();await expect(other.getByText('已保存第 2 版')).toBeVisible()
 await p.reload();await expect(p.getByText('灯塔写作 · 第 1 版')).toBeVisible();await p.getByLabel('确认内容').fill('涨潮前入港');await button(p,'确认继续').click();await expect(button(p,'采纳为草稿')).toBeVisible({timeout:12000});expect(calls).toHaveLength(3);expect(calls[2]).toContain('涨潮前入港');expect(calls[2]).toContain('描写船只入港');expect(calls[2]).toContain('先写潮声');await button(p,'运行记录').click();const trace=p.getByRole('dialog');await expect(trace).toContainText('运行轨迹');await trace.getByText('writer · 当前输出').click();await expect(trace).toContainText('灯火');if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/trace.png'});await button(p,'关闭').click();expect(calls).toHaveLength(3);await expect(p.locator('.tiptap')).toHaveText('');await button(p,'采纳为草稿').click();await expect(p.locator('.tiptap')).toContainText('灯火');expect(calls).toHaveLength(3)
 await other.goto('/models?tab=agents')
 await other.getByText(/运行活动 · 全部版本共 1 项/).click()
 await button(other,'查看轨迹').click()
 await expect(other.getByRole('dialog')).toContainText('灯塔写作 · v1')
 await expect(other.getByRole('dialog')).toContainText('运行轨迹')
 expect(calls).toHaveLength(3)
})

test('平衡模式保留普通记忆，切换严谨后禁批量，作者明确批量采纳',async({page:p})=>{
 await original(p);await finalize(p);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();await p.getByText('作品概览与资料').click();await button(p,'旧稿分析').first().click();await p.getByLabel('手动选章').check();await p.getByLabel(/靠岸/).check();await button(p,'预览分析范围').click();await button(p,'确认开始分析').click();await expect(p.getByText('已覆盖 1 章',{exact:true})).toBeVisible({timeout:15000})
 await button(p,'记忆与来源').first().click();const item=p.getByLabel(/选择记忆 白帆/);await expect(item).toBeVisible();await button(p,'记忆审核策略 · 平衡').click();await p.getByLabel('严谨').check();await button(p,'保存策略').click();await expect(item).toHaveCount(0);await expect(p.getByText('逐条审核')).toBeVisible()
 await button(p,'记忆审核策略 · 严谨').click();await p.getByLabel('平衡').check();await button(p,'保存策略').click();await item.check();p.once('dialog',d=>d.accept());await button(p,'批量采纳').click();await expect(p.getByText('分析记录 · 已确认')).toBeVisible();expect(calls).toHaveLength(2)
})

test('自动调用继承与覆盖，行内候选手动插入，组词和纯手写不外发',async({page:p})=>{
 await p.goto('/automatic');await expect(p.getByLabel('平衡',{exact:true})).toBeChecked();await p.getByLabel('默认模型').selectOption({index:1});await p.getByLabel('行内补全').selectOption('on');await button(p,'保存修改').click();await expect(p.getByText('已保存自动调用设置')).toBeVisible();if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/automatic.png'})
 await newBook(p);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();const editor=p.locator('.tiptap');await editor.click();await editor.dispatchEvent('compositionstart');await p.keyboard.insertText('码头');await p.waitForTimeout(1740);expect(calls).toHaveLength(1);await editor.dispatchEvent('compositionend');await p.keyboard.insertText('亮起了灯火。');await expect(button(p,'插入补全')).toBeVisible({timeout:11000});expect(calls).toHaveLength(2);await expect(editor).not.toContainText('钟声');await button(p,'插入补全').click();await expect(editor).toContainText('远处传来钟声。')
 await button(p,'本书自动调用').click();await p.getByLabel('定稿前自动审稿').selectOption('on');await button(p,'保存本书设置').click();await button(p,'定稿').click();await button(p,'先查看自动检查').click();await expect(p.getByText('让景物更具体').first()).toBeVisible({timeout:12000});await expect(p.getByText('已定稿',{exact:true})).toHaveCount(0)
 await button(p,'本书自动调用').click();await button(p,'关闭所有自动辅助').click();await button(p,'保存本书设置').click();await p.reload();await button(p,'本书自动调用').click();await expect(p.getByLabel('行内补全')).toHaveValue('off');await button(p,'关闭').click();const count=calls.length;await editor.fill('星光映在海面。');await p.waitForTimeout(1830);await finalize(p);expect(calls).toHaveLength(count)
})

test('技能样例测试只发送当前技能和样例，正文保持原样',async({page:p})=>{
 await newBook(p);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();const url=p.url();await p.locator('.tiptap').fill('只在稿纸上');await expect(p.getByText('已同步',{exact:true})).toBeVisible();await p.goto('/models?tab=skills');await p.getByLabel('显示名称').fill('听潮');await p.getByLabel('技能正文').fill('按声音远近写');await button(p,'创建版本').click();await expect(p.getByText('已保存',{exact:true})).toBeVisible();await button(p,'测试与对比').click();await p.getByLabel('测试模型').selectOption({index:1});await p.getByLabel('测试样例').fill('船头');await button(p,'发送样例测试').click();await expect(p.getByText(/灯火次第/)).toBeVisible({timeout:10000});expect(calls.at(-1)).toContain('按声音远近写');expect(calls.at(-1)).toContain('船头');expect(calls.at(-1)).not.toContain('只在稿纸上');await p.goto(url);await expect(p.locator('.tiptap')).toHaveText('只在稿纸上')
})

test('单章预设保存后模拟确认、独立调试正文节点并核对修订轮数',async({page:p})=>{
 await original(p);const url=p.url();await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible()
 await p.goto('/models?tab=workflows');await button(p,'预置模板').click();await p.getByLabel('显示名称').fill('潮声试写');await p.getByLabel('适用范围').selectOption({index:1});await p.getByLabel('写作预设').selectOption('deep');await p.getByLabel('协作方式').selectOption('custom');await expect(button(p,'创建版本')).toBeDisabled();await p.getByLabel('场景拆解').check();await p.getByLabel('剧情逻辑').check();await p.getByLabel('按意见修订').check();await p.getByLabel('写作预设').selectOption('fast');await expect(button(p,'创建版本')).toBeDisabled();await p.getByLabel('写作预设').selectOption('deep');await p.getByLabel('场景拆解').check();await p.getByLabel('剧情逻辑').check();await p.getByLabel('按意见修订').check()
 if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/preset.png',fullPage:true})
 await button(p,'创建版本').click();await expect(p.getByRole('heading',{name:'潮声试写'})).toBeVisible();await p.reload();await button(p,'调试节点').click();const d=p.getByRole('dialog');await d.getByLabel('调试节点').selectOption('confirm_scenes');await d.getByLabel('样例 · scenes').fill('先写渡口');await button(p,'模拟节点').click();await expect(d.getByRole('status')).toHaveText('等待作者确认');expect(calls).toHaveLength(1)
 await d.getByLabel('调试节点').selectOption('writer');await expect(d.getByText('scenes ← confirm_scenes')).toBeVisible();await d.getByLabel('样例 · scenes').fill('只有灯光');await d.getByLabel('测试样例').fill('独立的测试句');await d.getByLabel('测试模型').selectOption({index:1});await button(p,'运行调试').click();await expect(d).toContainText('暮色入港',{timeout:12000});expect(calls).toHaveLength(2);expect(calls[1]).toContain('只有灯光');expect(calls[1]).toContain('独立的测试句');expect(calls[1]).not.toContain('白帆靠岸')
 if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/debug.png'})
 await p.goto(url);await expect(p.locator('.tiptap')).toHaveText('白帆靠岸。');await p.getByLabel('执行流程').selectOption({index:1});await expect(p.getByLabel('本章修订上限')).toHaveValue('2');await p.getByLabel('本章修订上限').selectOption('1');await button(p,'预览输入').click();await expect(d).toContainText('本次最多修订 1 轮');expect(calls).toHaveLength(2)
})

test('策划组合锁定片段，按选章滚动细纲，历史版本对照并恢复',async({page:p})=>{
 await original(p);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();await p.getByText('作品概览与资料').click();await button(p,'故事大纲').click()
 const d=p.getByRole('dialog');await button(p,'新建提案').click();await d.getByLabel('提案标题').fill('先后');await d.getByLabel('提案内容').fill('潮🌊涨。潮落。');await button(p,'保存提案').click();await button(p,'跳过').click();await button(p,'已跳过 · 1').click();await button(p,'恢复提案').click();await button(p,'返回待审').click()
 await button(p,'组合提案').click();await button(p,'添加片段').click();await d.getByLabel('结束字').fill('4');await d.getByLabel('锁定片段').check();await button(p,'添加片段').click();await d.getByLabel('起始字').nth(1).fill('5');await d.getByLabel('提案标题').fill('潮汐');await button(p,'保存提案').click();await button(p,'局部重拟').click();await expect(d.getByLabel(/片段1/)).toBeDisabled();await d.getByLabel(/片段2/).check();await d.getByLabel('策划要求').fill('明确退潮');await d.getByLabel('策划模型').selectOption({index:1});expect(calls).toHaveLength(1);await button(p,'确认发送策划要求').click();await expect(p.getByText(/潮水已经退去/)).toContainText('潮🌊涨。',{timeout:12000});expect(calls).toHaveLength(2)
 await button(p,'滚动细纲').click();await d.getByLabel(/靠岸/).check();await d.getByLabel('策划要求').fill('为这一章拟细纲');await d.getByLabel('策划模型').selectOption({index:1});await button(p,'确认发送策划要求').click();const proposal=p.locator('article').filter({hasText:'滚动细纲'});await expect(proposal).toContainText('归船入港',{timeout:12000});await proposal.getByText('采纳提案').click();await button(p,'编辑细纲').click();await d.getByLabel('内容').fill('晚潮入港');await button(p,'保存').click();await expect(d).toBeHidden();await button(p,'版本历史').click();await d.getByRole('button',{name:/第 1 版/}).click();await expect(d).toContainText('晚潮入港');await expect(d).toContainText('归船入港');if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/outline-history.png'});p.once('dialog',x=>x.accept());await button(p,'恢复为新版本').click();await expect(d).toBeHidden();await expect(p.getByText('第 3 版',{exact:true})).toBeVisible();await expect(p.getByText('归船入港',{exact:true})).toBeVisible();expect(calls).toHaveLength(3)
})

test('私人资料导入不外发，按授权定位、冲突重看、确认标签与剧情候选',async({page:p,context})=>{
 await newBook(p);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible();const desk=p.url();await p.goto('/library');const picker=p.waitForEvent('filechooser');await button(p,'导入文档').click();await (await picker).setFiles({name:'雾港备忘.txt',mimeType:'text/plain',buffer:Buffer.from('不在范围的资料。\n码头雾笛三声。')});await expect(p.getByText(/已导入私人资料/)).toBeVisible();await expect(button(p,'整理资料与剧情候选')).toHaveCount(0);await button(p,'授权引用').click();await expect(button(p,'整理资料与剧情候选')).toBeVisible();if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/materials.png'})
 const d=p.getByRole('dialog');async function preview(plot=false){await button(p,'整理资料与剧情候选').click();if(plot)await d.getByLabel('处理方式').selectOption('plot');await d.getByLabel('资料关键词').fill('雾笛');await d.getByLabel('使用模型').selectOption({index:1});await button(p,'查找并预览').click();await expect(d).toContainText('第 1 页 · 第 2 段');await expect(d).not.toContainText('不在范围')}
 await preview();expect(calls).toHaveLength(1);const other=await context.newPage();await other.goto('/library');await button(other,'编辑资料').click();await other.getByLabel('手记正文').fill('不在范围的资料。\n码头雾笛两声。');await button(other,'保存手记').click();await expect(other.getByRole('dialog')).toHaveCount(0);await other.close();await button(p,'确认发送所列段落').click();await expect(d).toContainText('重新预览');expect(calls).toHaveLength(1);await p.reload()
 await preview();await button(p,'确认发送所列段落').click();await expect(d).toContainText('用雾笛标记潮汐',{timeout:12000});expect(calls).toHaveLength(2);expect(calls[1]).toContain('码头雾笛两声');expect(calls[1]).not.toContain('不在范围');await button(p,'合并分类与标签').click();await expect(d).toContainText('原文保留');await button(p,'关闭').click();await p.reload();await p.getByLabel('搜索手记与资料').fill('旧港');await expect(p.getByText('旧港',{exact:true})).toBeVisible()
 await preview(true);await button(p,'确认发送所列段落').click();await d.getByText('到故事大纲审核').click();await expect(button(p,'采纳提案')).toBeVisible();await expect(p.getByText('暮色入港。',{exact:false})).toBeVisible();await button(p,'采纳提案').click();await expect(button(p,'编辑细纲')).toBeVisible();expect(calls).toHaveLength(3)
 await p.goto(desk);await button(p,'本章资料').click();await p.getByLabel('雾港备忘.txt').check();await p.getByLabel('只引用包含关键词的段落').fill('雾笛');await button(p,'返回写作').click();await button(p,'预览输入').click();await expect(d).toContainText('码头雾笛两声');await expect(d).not.toContainText('不在范围');expect(calls).toHaveLength(3)
})

test('无主笔片段只供子流程使用，条件演算区分数字与文本，临时模型选择随预览确认',async({page:p})=>{
 await button(p,'添加连接').click();await p.getByLabel('显示名称').fill('另一个连接');await p.getByLabel('服务地址').fill('http://127.0.0.1:18646/v1');await p.getByLabel('模型名称').fill('local');await button(p,'保存连接').click();await expect(p.getByText('已保存',{exact:true})).toBeVisible()
 await button(p,'工作流').click();await button(p,'新建工作流').click();await p.getByLabel('流程名称').fill('对白检查');for(const n of ['正文生成','作者确认','章纲策划']){await button(p,n).click();await p.getByTitle('删除节点').click()}
 await p.getByLabel('保存为无主笔的流程片段').check();await button(p,'添加自定义节点').click();await p.getByLabel('节点操作').selectOption('review');await p.getByRole('textbox',{name:'节点提示词'}).fill('只看对白。');await button(p,'保存版本').click();await expect(p.getByText(/1 个节点 · 流程片段/)).toBeVisible()
 await button(p,'新建工作流').click();await p.getByLabel('流程名称').fill('条件评阅');await button(p,'添加条件分支').click();await p.getByLabel('前置节点').selectOption('writer');await button(p,'连接到当前节点').click();await p.getByLabel('比较来源').selectOption('writer');await p.getByLabel('比较类型').selectOption('number');await p.getByLabel('比较值').fill('1');await button(p,'添加子流程').click();await p.getByLabel('引用流程版本').selectOption({index:1});await p.getByLabel('前置节点').selectOption('writer');await button(p,'连接到当前节点').click();await button(p,'保存版本').click()
 await p.locator('article').filter({hasText:'条件评阅'}).getByText('调试节点').click();const d=p.getByRole('dialog');await d.getByLabel('调试节点').selectOption({index: 3});await d.getByLabel('样例 · writer').fill('1');await button(p,'模拟节点').click();await expect(d.getByRole('status')).toHaveText('条件不匹配');await d.getByLabel('writer 的类型').selectOption('number');await d.getByLabel('样例 · writer').fill('1');await button(p,'模拟节点').click();await expect(d.getByRole('status')).toHaveText('条件匹配');expect(calls).toHaveLength(1)
 await newBook(p);await button(p,'允许本书使用外部模型').click();await expect(p.getByLabel('执行流程').locator('option')).toHaveCount(2);await p.getByLabel('执行流程').selectOption({index:1});await p.getByLabel('候选数量').selectOption('2');await p.getByText('本次模型与检索权限').click();await p.getByLabel('逐稿选择模型').check();await p.getByLabel('第 2 稿模型').selectOption({label:'另一个连接 · local'});await p.getByLabel('备用模型').selectOption({label:'另一个连接 · local'});await button(p,'预览输入').click();await expect(d).toContainText('第 2 稿 · 另一个连接');await expect(d).toContainText('备用 · 另一个连接');expect(calls).toHaveLength(1)
})

test('模型配置 · 测试连接和主笔均使用同一真实模型 ID 与请求参数',async({ page:p })=>{
  await button(p,'模型配置').click()
  await p.getByLabel('别名',{exact:true}).fill('晚风')
  await button(p,'1M').click()
  await button(p,'64Ki').click()
  await button(p,'medium').click()
  await p.getByLabel('思考强度参数').selectOption('send')
  await button(p,'保存配置').click()
  await expect(p.getByText('模型配置已保存')).toBeVisible()
  expect(calls).toHaveLength(1)
  const expected = {model: 'local', max_tokens:65536, reasoning_effort:'medium'}
  await button(p,'测试连接').click()
  await expect(p.getByText('模型连接测试通过')).toBeVisible()
  expect(options).toEqual(expected)
  await newBook(p)
  await p.locator('.modes').getByText('AI 主笔').click()
  await button(p,'允许本书使用外部模型').click()
  await generate(p,1)
  expect(calls).toHaveLength(3)
  expect(options).toEqual(expected)
})
test('更新服务地址需重新授权，选填单价，分组对账与导出',async({page:p})=>{
 await button(p,'修改地址或密钥').click()
 await p.getByLabel('新服务地址').fill('https://127.0.0.1:18646/v1')
 await button(p,'保存并暂停调用').click()
 await expect(p.getByText('待重新授权',{exact:true})).toBeVisible()
 await expect(button(p,'测试连接')).toBeDisabled()
 await button(p,'确认授权此地址').click()
 await expect(p.getByRole('alert')).toContainText('核准')
 expect(calls).toHaveLength(1)
 await button(p,'修改地址或密钥').click()
 await p.getByLabel('新服务地址').fill('http://127.0.0.1:18646/v1')
 await button(p,'保存并暂停调用').click()
 await button(p,'确认授权此地址').click()
 await expect(button(p,'测试连接')).toBeEnabled()
 expect(calls).toHaveLength(1)
 await button(p,'添加连接').click()
 await p.getByLabel('显示名称').fill('海港计价')
 await p.getByLabel('服务地址').fill('http://127.0.0.1:18646/v1')
 await p.getByLabel('模型名称').fill('local')
 await p.getByText('选填单价',{exact:true}).click()
 await p.getByLabel('输入单价').fill('5')
 await p.getByLabel('输出单价').fill('10')
 await p.getByLabel('币种').fill('usd')
 await button(p,'保存连接').click()
 await button(p,'测试连接').click()
 await expect(p.getByText('模型连接测试通过')).toBeVisible()
 expect(calls).toHaveLength(2)
 if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/connection.png',fullPage:true})
 await p.getByRole('link',{name:'用量与费用'}).click()
 await expect(p.getByLabel('调用次数')).toHaveText('2')
 await expect(p.getByText('USD 0.00018').first()).toBeVisible()
 await expect(p.getByText('金额未知 1 次')).toBeVisible()
 if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/usage.png',fullPage:true})
 await p.getByLabel('选择统计项').selectOption({label:'海港计价 · local'})
 await expect(p.getByLabel('调用次数')).toHaveText('1')
 await expect(p.getByText('金额未知 0 次')).toBeVisible()
 const file=p.waitForEvent('download');await button(p,'导出记录').click();const path=await (await file).path();const data=JSON.parse(await (await import('node:fs/promises')).readFile(path,'utf8'))
 expect(data.report.calls).toBe(1);expect(data.report.amounts[0].basis).toBe('estimated')
 await button(p,'按任务').click();await expect(p.getByRole('strong').filter({hasText:'连接测试'})).toBeVisible()
 await p.getByLabel('结束日期').fill('2001-01-01');await button(p,'查询').click();await expect(p.getByLabel('调用次数')).toHaveText('0')
 await p.setViewportSize({width:390,height:844});await button(p,'全部日期').click();await expect(p.getByLabel('调用次数')).toHaveText('2');if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/usage-mobile.png',fullPage:true});expect(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy()
})

test('搜索原文仅把指定定稿段落带回本章，作者确认前不发起生成',async({page:p})=>{
 await original(p);const desk=p.url()
 await p.locator('.leftPane').getByText('风向',{exact:true}).click()
 await expect(p.locator('.tiptap')).toHaveText('海风吹过。')
 await p.locator('.tiptap').fill('未选中的私有线索。\n🌊灯塔向东。');await finalize(p)
 await p.goto(desk);await button(p,'允许本书使用外部模型').click();await expect(button(p,'预览输入')).toBeVisible()
 await p.getByTitle('查找',{exact:true}).click();await p.getByPlaceholder('搜索当前作品的正文').fill('灯塔');await button(p,'搜索').click()
 await button(p,'引用到本章').click();await expect(p.locator('.tiptap')).toHaveText('白帆靠岸。')
 await expect(button(p,'移除段落引用')).toBeVisible();await button(p,'返回写作').click();await button(p,'预览输入').click()
 const dialog=p.getByRole('dialog');await expect(dialog).toContainText('灯塔向东');await expect(dialog).not.toContainText('未选中的私有线索');expect(calls).toHaveLength(1)
 await button(p,'关闭').click();await button(p,'本章资料').click();await button(p,'移除段落引用').click();await button(p,'返回写作').click()
 await button(p,'预览输入').click();await expect(dialog).toBeVisible();await expect(dialog).not.toContainText('灯塔向东');expect(calls).toHaveLength(1)
})

async function studyCapture(p: Page, name: string) {
  await expect
    .poll(() => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBe(true)
  if (process.env.LULLOMI_CAPTURE)
    await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/' + name + '.png', fullPage: true })
}

test('逐章先读、失败缺口、手动重试和旧代次互不覆盖', async ({ page: p }) => {
  let release!: () => void
  waitForReading = new Promise<void>((resolve) => {
    release = resolve
  })
  try {
    await p.goto('/study')
    await p
      .locator('input[type=file]')
      .setInputFiles({
        ...source,
        buffer: Buffer.from('第一章 初见\n白帆靠岸。\n第二章 告别\n第二段。'),
      })
    await button(p, '预览拆书范围').click()
    await expect(p.getByRole('dialog')).toContainText('原文 9 个字符')
    await button(p, '确认并开始拆书').click()
    await button(p, '先读已完成片段').click({ timeout: 12000 })
    await expect(p.getByRole('region', { name: '阶段结果' })).toContainText('白帆靠岸。')
    await expect(button(p, '导出报告')).toHaveCount(0)
    await studyCapture(p, 'study-live')
    release()
    await expect(p.getByRole('heading', { name: '部分报告' })).toBeVisible({ timeout: 12000 })
    await expect(p.getByText(/第二章 告别.*第 1 片/)).toBeVisible()
    expect(calls).toHaveLength(3)
    waitForReading = undefined
    await button(p, '重试未完成片段').click()
    await expect(p.getByRole('heading', { name: '拆书报告' })).toBeVisible({ timeout: 12000 })
    await expect(p.getByText(/完整覆盖 2 章/)).toBeVisible()
    await button(p, '文风').click()
    await p.getByLabel('摘编写法').fill('还没写完')
    let protectedVersion = false
    p.once('dialog', (d) => {
      protectedVersion = true
      return d.dismiss()
    })
    await p.getByLabel('报告版本').selectOption('1')
    expect(protectedVersion).toBeTruthy()
    await expect(p.getByLabel('报告版本')).toHaveValue('2')
    await expect(p.getByLabel('摘编写法')).toHaveValue('还没写完')
    p.once('dialog', (d) => d.accept())
    await p.getByLabel('报告版本').selectOption('1')
    await expect(p.getByLabel('报告版本')).toHaveValue('1')
    await expect(button(p, '文风')).toHaveAttribute('aria-pressed', 'true')
    await p.reload()
    await expect(p.getByLabel('报告版本')).toHaveValue('1')
    await expect(button(p, '文风')).toHaveAttribute('aria-pressed', 'true')
    await button(p, '报告总览').click()
    await expect(p.getByText(/完整覆盖 1 章/)).toBeVisible()
    await expect(p.getByText(/第二章 告别.*第 1 片/)).toBeVisible()
    await expect(p.getByText(/完整覆盖 2 章/)).toHaveCount(0)
    await studyCapture(p, 'study-partial')
    expect(calls.filter((c) => c.includes('白帆靠岸'))).toHaveLength(1)
    expect(calls).toHaveLength(4)
  } finally {
    release()
    waitForReading = undefined
  }
})

test('拆书研读保留维度位置，旧目录、笔记与文风独立', async ({ page: p }) => {
  await newBook(p)
  await p.goto('/study')
  await p
    .locator('input[type=file]')
    .setInputFiles({
      ...source,
      buffer: Buffer.from('第一章 初见\n🌊灯影。夜深。\n第二章 不选\n不应发送。'),
    })
  await p.getByText('手动选章').click()
  await expect(button(p, '预览拆书范围')).toBeDisabled()
  await p.getByLabel(/初见/).check()
  await studyCapture(p, 'study-scope')
  await button(p, '预览拆书范围').click()
  await expect(p.getByRole('dialog')).toContainText('原文 7 个字符')
  expect(calls).toHaveLength(1)
  await button(p, '确认并开始拆书').click()
  await expect(p.getByRole('heading', { name: '拆书报告' })).toBeVisible({ timeout: 12000 })
  await studyCapture(p, 'study-report')
  await button(p, '文风').click()
  await expect(p.locator('mark')).toHaveText('灯影。')
  await button(p, '下一条').click()
  await expect(p.locator('mark')).toHaveText('夜深。')
  await studyCapture(p, 'study-read')
  await button(p, '人物关系').click()
  await expect(p.getByText('依据不足', { exact: true })).toBeVisible()
  await expect(p.locator('mark')).toHaveCount(0)
  await button(p, '文风').click()
  await expect(p.locator('mark')).toHaveText('夜深。')
  await p.setViewportSize({ width: 390, height: 844 })
  await studyCapture(p, 'study-read-mobile')
  await p.getByLabel('笔记标题').fill('停顿的用法')
  await p.getByLabel('摘编写法').fill('留下一次停顿')
  await p.getByLabel('我的想法').fill('用于第三幕')
  await expect(p.getByText(/仅分析第 1 章/)).toBeVisible()
  for (const target of [
    button(p, '历次报告'),
    button(p, '报告总览'),
    p.getByRole('link', { name: '作品书架', exact: true }),
  ]) {
    p.once('dialog', (d) => d.dismiss())
    await target.click()
    await expect(p.getByLabel('我的想法')).toHaveValue('用于第三幕')
  }
  await p.getByLabel('标签', { exact: true }).fill('叙事，节奏、叙事')
  await button(p, '保存笔记').click()
  await expect(p.getByText('已保存为私有笔记')).toBeVisible()
  await p.getByRole('link', { name: '查看笔记' }).click()
  await expect(p.getByRole('heading', { name: '停顿的用法' })).toBeVisible()
  await expect(p.locator('article')).toContainText('用于第三幕')
  await expect(p.locator('article')).not.toContainText('夜深')
  await expect(p.getByText('叙事', { exact: true })).toHaveCount(1)
  await expect(p.getByText('尚未授权该作品')).toBeVisible()
  await p.goto('/study')
  await p.getByText('查看章节与报告').click()
  await p.getByLabel('报告范围').selectOption('all')
  await expect(p.getByText('没有符合条件的分析记录。')).toBeVisible()
  await p.getByLabel('报告范围').selectOption('selected')
  await studyCapture(p, 'study-history-mobile')
  await button(p, '新建分析').click()
  await button(p, '重新分章').click()
  await p.getByLabel('章节名称').fill('新标题')
  await button(p, '保存新目录').click()
  await expect(p.getByText('新标题', { exact: true })).toBeVisible()
  await button(p, '历次报告').click()
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.getByLabel('原书版本').selectOption('1')
  await studyCapture(p, 'study-history')
  await p.getByRole('button', { name: /已完成/ }).click()
  await expect(p.getByText(/本报告来自旧目录/)).toBeVisible()
  await button(p, '文风').click()
  await expect(p.getByText(/第一章 初见/).first()).toBeVisible()
  await expect(p.getByText(/新标题/)).toHaveCount(0)
  expect(calls).toHaveLength(2)
  expect(calls[1]).not.toContain('不应发送')
})

test('恢复不含原件的拆书仍可查看报告，不能对读和重新发送', async ({ page: p }) => {
  await p.goto('/study')
  await p.locator('input[type=file]').setInputFiles(source)
  await p.getByLabel('手动选章').check()
  await p.getByLabel(/靠岸/).check()
  await button(p, '预览拆书范围').click()
  await button(p, '确认并开始拆书').click()
  await expect(button(p, '原文对读 1')).toHaveCount(6, { timeout: 12000 })
  await p.goto('/export')
  const [download] = await Promise.all([
    p.waitForEvent('download'),
    (async () => {
      await button(p, '生成 1 个文件').click()
      await button(p, '下载个人资料包').click()
    })(),
  ])
  await p.getByRole('link', { name: '恢复资料', exact: true }).click()
  await p.locator('input[type=file]').setInputFiles(await download.path())
  await expect(p.getByText(/缺少原件 1 份/)).toBeVisible()
  await button(p, '确认恢复').click()
  await expect(p.getByText('已恢复副本')).toBeVisible()
  await p.goto('/study')
  await p.getByText('查看章节与报告').first().click()
  await expect(p.getByText(/当前副本没有原文/)).toBeVisible()
  await p.getByRole('button', { name: /已完成/ }).click()
  await expect(button(p, '新建分析')).toHaveCount(0)
  await expect(button(p, '原文对读 1')).toHaveCount(0)
  await button(p, '文风').click()
  await expect(p.getByRole('heading', { name: '以景物标明场景变化' })).toBeVisible()
  await expect(p.getByText('缺少原件，无法对读。')).toBeVisible()
  await expect(p.locator('mark')).toHaveCount(0)
  expect(calls).toHaveLength(2)
})

test('新书策划对话连续追问、锁定、恢复，作者最终确认才建书', async ({ page: p }) => {
  await p.goto('/new')
  await p.getByLabel('作品简介（选填）').fill('不主动发送的简介')
  await button(p, 'AI 对话').click()
  await expect(p.getByLabel('书名', { exact: true })).toHaveCount(0)
  const books = async () => (await (await p.request.get('/api/v1/projects')).json()).items
  const dialog = p.getByRole('dialog')
  await p.getByLabel('本轮问题').fill('谁给海鸟送了信？')
  await button(p, '预览').click()
  await expect(dialog).not.toContainText('不主动发送的简介')
  await expect(dialog.getByRole('textbox')).toHaveCount(0)
  await button(p, '关闭').click()
  expect(calls).toHaveLength(1)
  await button(p, '发送').click()
  await expect(p.getByText('是从谁手里收到的信？', { exact: true })).toBeVisible({ timeout: 12000 })
  await expect(p.locator('.discussion .choice')).toHaveCount(3)
  expect(await books()).toHaveLength(0)
  expect(JSON.parse(calls[1]).history).toEqual([])
  await button(p, '核对作品信息').click()
  await expect(dialog.getByLabel('作品简介')).toHaveValue('不主动发送的简介')
  await dialog.getByLabel('书名').fill('仅供核对的书名')
  await button(p, '返回讨论').click()
  await button(p, '策划草案').click()
  await button(p, '锁定主角与目标').click()
  await button(p, '关闭').click()
  await button(p, '选择旧信').click()
  await expect(dialog).toHaveCount(0)
  await expect(p.getByText('她会开着邮船去寻找寄信人。', { exact: true })).toBeVisible({
    timeout: 12000,
  })
  expect(JSON.parse(calls[2]).history).toEqual([
    { question: '谁给海鸟送了信？', reply: '是从谁手里收到的信？' },
  ])
  expect(JSON.parse(calls[2]).question).toContain('旧信的故事')
  expect(calls[2]).not.toMatch(/潮汐的故事|不主动发送的简介|仅供核对的书名/)
  expect(JSON.parse(calls[2]).locked).toEqual(['主角与目标'])
  expect(await books()).toHaveLength(0)
  await studyCapture(p, 'discussion-desktop')
  await p.reload()
  await p.setViewportSize({ width: 390, height: 844 })
  await button(p, '策划草案').click()
  await expect(button(p, '解锁主角与目标')).toBeVisible()
  await button(p, '关闭').click()
  await button(p, '核对作品信息').click()
  await expect(dialog.getByLabel('书名', { exact: true })).toHaveValue('明日来信')
  await expect(dialog.getByLabel('主角与目标', { exact: true })).toHaveValue('邮差')
  await button(p, '返回讨论').click()
  expect(await books()).toHaveLength(0)
  await button(p, '核对作品信息').click()
  await dialog.getByLabel('书名', { exact: true }).fill('  ')
  await expect(button(p, '确认创建作品')).toBeDisabled()
  await dialog.getByLabel('书名', { exact: true }).fill('海鸟来信')
  await studyCapture(p, 'discussion-review')
  await button(p, '确认创建作品').click()
  await expect(p).toHaveURL(/book\/.*tab=outlines/)
  const items = await books()
  expect(items).toHaveLength(1)
  expect(items[0]).toMatchObject({ title: '海鸟来信', genre: '悬疑', synopsis: '从未来寄回的信' })
  await expect(p.getByText('追查来信的秘密', { exact: true }).first()).toBeVisible()
  await button(p, '作品概览').click()
  await expect(p.getByRole('link', { name: '写第一章' })).toBeVisible()
  await p.getByRole('link', { name: '继续策划' }).click()
  await expect(p.getByLabel('全书大纲', { exact: true })).toHaveValue('追查来信的秘密')
  await button(p, '上一步').click()
  await button(p, '上一步').click()
  const lead = p.getByLabel('主角与目标', { exact: true })
  await expect(lead).toHaveValue('邮差')
  await expect(lead).not.toBeEditable()
  expect(calls).toHaveLength(3)
})

test('策划对话从最近记录继续，建书回执丢失和两个标签确认只建一本', async ({ page: p, context }) => {
  await p.goto('/new?mode=dialogue')
  await p.getByLabel('本轮问题').fill('海边的旧邮局')
  await button(p, '发送').click()
  await expect(button(p, '核对作品信息')).toBeVisible({ timeout: 12000 })
  const another = await context.newPage()
  await another.goto('/new?mode=dialogue')
  await button(another, '海边的旧邮局').click()
  await expect(another).toHaveURL(p.url())
  for (const tab of [p, another]) {
    await button(tab, '核对作品信息').click()
    await expect(button(tab, '确认创建作品')).toBeDisabled()
    await tab
      .getByRole('dialog')
      .getByLabel('书名')
      .fill(tab === p ? '旧邮局' : '新邮局')
  }
  await button(p, '返回讨论').click()
  await button(p, '核对作品信息').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog.getByLabel('书名')).toHaveValue('旧邮局')
  await dialog.getByLabel('目标字数').fill('八万')
  await expect(button(p, '确认创建作品')).toBeDisabled()
  await dialog.getByLabel('目标字数').fill('80000')
  const keys: string[] = []
  await p.route('**/me/book-discussions/*/confirm', async (route) => {
    keys.push(route.request().headers()['idempotency-key'])
    if (keys.length === 1) {
      expect((await route.fetch()).status()).toBe(201)
      return route.abort()
    }
    await route.continue()
  })
  await button(p, '确认创建作品').click()
  await expect(dialog.getByRole('alert')).toContainText('结果不明')
  await button(another, '确认创建作品').click()
  await expect(another.getByRole('alert')).toContainText('本轮已有后续操作')
  await button(p, '确认创建作品').click()
  await expect(p).toHaveURL(/book\/.*tab=outlines/)
  expect(keys).toEqual([expect.any(String), keys[0]])
  const books = await (await p.request.get('/api/v1/projects')).json()
  expect(books.items).toEqual([expect.objectContaining({ title: '旧邮局' })])
  expect(calls).toHaveLength(2)
})

test('策划对话模型读取慢或失败时可编辑预览，刷新后再确认', async ({ page: p }) => {
  await p.goto('/new')
  let release!: () => void
  const wait = new Promise<void>((resolve) => {
    release = resolve
  })
  await p.route('**/me/book-discussions?cursor=0', async (route) => {
    await wait
    await route.continue()
  })
  await p.route(
    '**/api/v1/connections',
    async (route) => {
      await wait
      await route.fulfill({ status: 503, json: { message: '模型列表暂不可读' } })
    },
    { times: 1 },
  )
  await button(p, 'AI 对话').click()
  const question = p.getByLabel('本轮问题')
  const dialog = p.getByRole('dialog')
  try {
    await expect(question).toBeEditable()
    await question.fill('灯塔里住着谁？')
    await button(p, '预览').click()
    await expect(dialog).toContainText('正在读取模型')
    await expect(button(p, '确认发送')).toBeDisabled()
  } finally {
    release()
  }
  await expect(dialog).toContainText('模型列表暂不可读')
  await dialog.getByRole('button', { name: '刷新模型' }).click()
  await expect(dialog).toContainText('127.0.0.1:18646')
  await expect(dialog).toContainText('灯塔里住着谁？')
  await expect(button(p, '确认发送')).toBeEnabled()
  expect(calls).toHaveLength(1)
})

test('策划对话预览后撤回账号外发，确认时拦截并保留输入', async ({ page: p, context }) => {
  await p.goto('/new?mode=dialogue')
  await p.getByLabel('本轮问题').fill('寄信人藏在海岛上')
  await button(p, '预览').click()
  const confirm = button(p, '确认发送')
  await expect(confirm).toBeEnabled()
  const settings = await context.newPage()
  await settings.goto('/account')
  await button(settings, '关闭账号外发').click()
  await expect(button(settings, '开启账号外发')).toBeVisible()
  await confirm.click()
  await expect(p.getByRole('dialog')).toContainText('账号已关闭外发')
  await expect(confirm).toBeDisabled()
  await button(p, '关闭').click()
  await expect(p.getByLabel('本轮问题')).toHaveValue('寄信人藏在海岛上')
  expect((await (await p.request.get('/api/v1/me/book-discussions')).json()).items).toEqual([])
  expect(calls).toHaveLength(1)
})

test('策划对话预览提交丢失回执后直发只取回原任务', async ({ page: p }) => {
  await p.goto('/new')
  await button(p, 'AI 对话').click()
  await p.getByLabel('本轮问题').fill('船上只有一封信。')
  const keys: string[] = []
  await p.route('**/me/book-discussions', async (route) => {
    if (route.request().method() === 'POST') {
      keys.push(route.request().headers()['idempotency-key'])
      if (keys.length === 1) {
        expect((await route.fetch()).ok()).toBeTruthy()
        return route.abort()
      }
    }
    await route.continue()
  })
  await button(p, '预览').click()
  const dialog = p.getByRole('dialog')
  await button(p, '确认发送').click()
  await expect(dialog.getByRole('alert')).toContainText('结果不明')
  await button(p, '关闭').click()
  await button(p, '发送').click()
  await expect(p.locator('.discussion .choice')).toHaveCount(3, { timeout: 12000 })
  expect(keys).toEqual([expect.any(String), keys[0]])
  expect(calls).toHaveLength(2)
  expect((await (await p.request.get('/api/v1/projects')).json()).items).toHaveLength(0)
})

test('策划对话首次读取进度失败可刷新原任务，不再次发送', async ({ page: p }) => {
  await p.goto('/new')
  await p.getByLabel('书名', { exact: true }).fill('海鸟')
  await button(p, 'AI 对话').click()
  await p.route(
    '**/me/book-discussions/*',
    (route) =>
      route.fulfill({
        status: 503,
        json: { message: '进度暂不可读' },
      }),
    { times: 1 },
  )
  await p.getByLabel('本轮问题').fill('海鸟从哪里来？')
  await button(p, '发送').click()
  await expect(p.getByRole('alert')).toContainText('进度暂不可读')
  await p.getByLabel('本轮问题').fill('下一轮问题')
  await expect(button(p, '发送')).toBeDisabled()
  await expect(button(p, '刷新进度')).toBeEnabled()
  await button(p, '刷新进度').click()
  await expect(p.locator('.discussion .choice')).toHaveCount(3, { timeout: 12000 })
  await expect(p.getByLabel('本轮问题')).toHaveValue('下一轮问题')
  await expect(button(p, '发送')).toBeEnabled()
  expect(calls).toHaveLength(2)
})

test('策划对话地址待授权或账号禁止外发时只能预览', async ({ page: p }) => {
  await button(p, '修改地址或密钥').click()
  await button(p, '保存并暂停调用').click()
  await expect(button(p, '确认授权此地址')).toBeVisible()
  await p.goto('/new')
  await p.getByLabel('书名', { exact: true }).fill('岸边')
  await button(p, 'AI 对话').click()
  await p.getByLabel('本轮问题').fill('灯塔的秘密是什么？')
  await button(p, '预览').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog).toContainText('地址尚未授权')
  await expect(button(p, '确认发送')).toBeDisabled()
  const settings = await p.context().newPage()
  await settings.goto('/account')
  await button(settings, '关闭账号外发').click()
  await expect(button(settings, '开启账号外发')).toBeVisible()
  await settings.goto('/models')
  await button(settings, '确认授权此地址').click()
  await expect(button(settings, '测试连接')).toBeEnabled()
  await dialog.getByRole('button', { name: '刷新模型' }).click()
  await expect(dialog).toContainText('账号已关闭外发')
  await expect(button(p, '确认发送')).toBeDisabled()
  expect((await (await p.request.get('/api/v1/projects')).json()).items).toHaveLength(0)
  expect(calls).toHaveLength(1)
})

test('同一本书的 AI 策划明确授权后直接发送，只引用点选的上轮方案', async ({ page: p }) => {
  await p.goto('/new')
  await p.getByLabel('书名', { exact: true }).fill('灯塔来信')
  await p.getByLabel('作品简介（选填）').fill('不主动发送的简介')
  await button(p, '保存并退出').click()
  await p.getByRole('link', { name: '灯塔来信', exact: true }).click()
  await p.getByRole('link', { name: '继续策划' }).click()
  await button(p, 'AI 对话').click()
  const question = p.getByLabel('本轮问题')
  const send = button(p, '发送')
  const changes: string[] = []
  p.on('request', (r) => {
    if (r.method() === 'PATCH' && r.url().includes('/api/v1/projects/')) changes.push(r.method())
  })
  await question.fill('一封退回的信，有哪些故事方向？')
  await expect(send).toBeDisabled()
  await question.press('Control+Enter')
  await button(p, '预览').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog).toContainText('127.0.0.1:18646')
  await expect(dialog).not.toContainText('不主动发送的简介')
  await expect(button(p, '确认发送')).toBeDisabled()
  await button(p, '关闭').click()
  expect(calls).toHaveLength(1)
  await p.getByLabel('允许本书使用外部模型').check()
  await expect(send).toBeEnabled()
  expect(changes).toEqual([])
  await send.click()
  await expect(dialog).toHaveCount(0)
  await expect(p.getByRole('heading', { name: '旧信', exact: true })).toBeVisible({
    timeout: 12000,
  })
  expect(calls).toHaveLength(2)
  expect(calls[1]).not.toContain('不主动发送的简介')
  await button(p, '锁定旧信').click()
  await expect(button(p, '解锁旧信')).toBeVisible()
  await expect(button(p, '采用旧信')).toHaveCount(0)
  await button(p, '引用旧信').click()
  await question.fill('为什么收信人不敢打开？')
  async function checkBookDiscussion() {
    await expect(question).toBeInViewport({ ratio: 1 })
    await expect(send).toBeInViewport({ ratio: 1 })
    await expect(p.getByRole('link', { name: '作品概览', exact: true })).toBeInViewport()
    await expect(button(p, '保存并退出')).toBeInViewport()
    await expect
      .poll(() => p.evaluate(() => document.documentElement.scrollHeight - innerHeight))
      .toBeLessThanOrEqual(1)
    await expect
      .poll(() => p.locator('.rounds').evaluate((el) => el.clientHeight / innerHeight))
      .toBeGreaterThan(0.48)
    console.log(
      '作品方案区高度',
      await p.locator('.rounds').evaluate((el) => [innerWidth, innerHeight, el.clientHeight]),
    )
  }
  await checkBookDiscussion()
  await studyCapture(p, 'new-discussion')
  await button(p, '预览').click()
  await expect(dialog).toContainText('封口处印着海鸟')
  await expect(dialog).not.toContainText('潮水带来')
  await button(p, '关闭').click()
  await expect(question).toHaveValue('为什么收信人不敢打开？')
  expect(calls).toHaveLength(2)
  await question.press('Meta+Enter')
  await expect(dialog).toHaveCount(0)
  await expect(p.getByRole('heading', { name: '追问旧信', exact: true })).toBeVisible({
    timeout: 12000,
  })
  expect(changes).toEqual(['PATCH'])
  expect(calls[2]).toContain('封口处印着海鸟')
  expect(calls[2]).not.toMatch(/潮水带来|守灯人忘记|一封退回/)
  await p.setViewportSize({ width: 390, height: 844 })
  await checkBookDiscussion()
  await studyCapture(p, 'new-discussion-mobile')
  await button(p, '模型与草案').click()
  await expect(p.getByLabel('策划模型')).toBeInViewport()
  await expect(p.getByRole('link', { name: '组合与局部重拟' })).toBeVisible()
  await button(p, '返回对话').click()
  await p.setViewportSize({ width: 320, height: 640 })
  await expect(send).toBeInViewport()
  await studyCapture(p, 'new-discussion-compact')
  await p.setViewportSize({ width: 390, height: 844 })
  await button(p, '采用追问旧信').click()
  await expect(p.getByText('已采纳至故事大纲')).toBeVisible()
  await button(p, '引导策划').click()
  await expect(p.getByRole('article').getByText('继续封口处印着海鸟')).toBeVisible()
  await button(p, '保存并退出').click()
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.getByRole('link', { name: '灯塔来信', exact: true }).click()
  await p.getByRole('link', { name: '继续策划' }).click()
  await button(p, 'AI 对话').click()
  await expect(p.getByRole('heading', { name: '守灯人', exact: true })).toBeVisible()
  await expect(button(p, '解锁旧信')).toBeVisible()
  await p.getByRole('link', { name: '组合与局部重拟' }).click()
  await expect(button(p, '组合提案')).toBeEnabled()
  await expect(p.getByText('继续封口处印着海鸟', { exact: true }).first()).toBeVisible()
  expect(calls).toHaveLength(3)
})

test('并行审核明确失败后保留正文和另一份意见，作者只重试失败节点', async ({ page: p }) => {
  await p.goto('/models?tab=workflows')
  await button(p, '预置模板').click()
  await p.getByLabel('显示名称').fill('双人审稿')
  await p.getByLabel('星衍拟章纲').uncheck()
  await button(p, '创建版本').click()
  await expect(p.getByRole('heading', { name: '双人审稿' })).toBeVisible()
  await newBook(p)
  await p.locator('.modes').getByText('AI 主笔').click()
  await button(p, '允许本书使用外部模型').click()
  await p.getByLabel('执行流程').selectOption({ index: 1 })
  await button(p, '预览输入').click()
  rejectContinuity = true
  try {
    await button(p, '生成第 1 章候选稿').click()
    await expect(button(p, '重试节点')).toBeVisible({ timeout: 13000 })
    const runs = () =>
      calls
        .slice(1)
        .map((c) => JSON.parse(c).node)
        .sort()
    expect(runs()).toEqual(['continuity', 'style', 'writer'])
    await button(p, '运行记录').click()
    const modal = p.getByRole('dialog')
    await modal.locator('.runs button').filter({ hasText: 'continuity' }).click()
    await expect(modal.locator('.panel').first()).toContainText('执行失败')
    await modal.locator('.runs button').filter({ hasText: 'style' }).click()
    await expect(modal.locator('.panel').first()).toContainText('已完成')
    await button(p, '关闭').click()
    await button(p, '重试节点').click()
    await expect(modal).toContainText('明鉴')
    await expect(modal).toContainText('建议保留灯火的意象')
    await expect(modal).toContainText('暮色入港')
    if (process.env.LULLOMI_CAPTURE)
      await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/retry-review.png' })
    await button(p, '暂不重试').click()
    expect(calls).toHaveLength(4)
    await p.goto('/tasks')
    await button(p, '任务详情').first().click()
    await button(p, '重试失败节点').click()
    await expect(modal).toContainText('模型服务拒绝了本次请求')
    await expect(modal).toContainText('建议保留灯火的意象')
    await p.setViewportSize({ width: 390, height: 844 })
    await expect(button(p, '只重试明鉴')).toBeVisible()
    expect(await modal.evaluate((d) => d.scrollWidth <= d.clientWidth)).toBe(true)
    await button(p, '暂不重试').click()
    await p.setViewportSize({ width: 1440, height: 960 })
    await p.getByRole('link', { name: '查看来源' }).first().click()
    expect(calls).toHaveLength(4)
    await button(p, '重试节点').click()
    await button(p, '只重试明鉴').click()
    await expect(button(p, '采纳为草稿')).toBeVisible({ timeout: 12000 })
    expect(runs()).toEqual(['continuity', 'continuity', 'style', 'writer'])
    await expect(p.locator('.tiptap')).toHaveText('')
  } finally {
    rejectContinuity = false
  }
})

test('拆书六个维度逐项对读，回到报告不再发起模型调用', async ({ page: p }) => {
  await p.goto('/study')
  await p.locator('input[type=file]').setInputFiles(source)
  await p.getByText('手动选章').click()
  await p.getByLabel(/靠岸/).check()
  await button(p, '预览拆书范围').click()
  await button(p, '确认并开始拆书').click()
  await expect(p.getByRole('heading', { name: '拆书报告' })).toBeVisible({ timeout: 12000 })
  for (const name of ['世界观', '文风', '写作手法', '情节结构', '人物关系', '伏笔与回收']) {
    await button(p, '查看' + name).click()
    await expect(button(p, name)).toHaveAttribute('aria-pressed', 'true')
    await expect(p.locator('mark')).toHaveText('白帆靠岸。')
    await expect(p.getByRole('heading', { name: '以景物标明场景变化' })).toBeVisible()
    await button(p, '报告总览').click()
  }
  expect(calls).toHaveLength(2)
})

test('选区三稿逐段组合，合并前后只替换选中内容', async ({ page: p }) => {
  await newBook(p)
  await button(p, '允许本书使用外部模型').click()
  const editor = p.locator('.tiptap')
  await editor.fill('前原后')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  await editor.press('Home')
  await editor.press('ArrowRight')
  await editor.press('Shift+ArrowRight')
  await expect(p.getByText(/已选中正文/)).toBeVisible()
  await p.getByLabel('候选数量').selectOption('3')
  await generate(p, 1)
  await button(p, '对照与合并').click()
  for (const [i, n] of [
    [1, 1],
    [2, 2],
    [3, 1],
  ])
    await p.getByLabel('第 ' + i + ' 稿第 ' + n + ' 段').check()
  await expect(editor).toHaveText('前原后')
  await button(p, '确认合并到草稿').click()
  await expect(editor).toHaveText('前暮色入港。灯火次第亮起。暮色入港。后')
  expect(calls).toHaveLength(4)
})

test('旧稿分析明确失败后仅补缺口，逐章显示版本和未找到原文的记忆', async ({ page: p }) => {
  await original(p)
  await button(p, '允许本书使用外部模型').click()
  await expect(button(p, '预览输入')).toBeVisible()
  await p.getByText('作品概览与资料').click()
  await button(p, '旧稿分析').first().click()
  await button(p, '预览分析范围').click()
  analysisAttempt = 1
  try {
    await button(p, '确认开始分析').click()
    await expect(button(p, '重试失败项')).toBeVisible({ timeout: 12000 })
    const rows = p.getByRole('region', { name: '逐章分析记录' })
    await expect(rows).toContainText('分析失败')
    await expect(rows).toContainText('等待分析')
    await expect(rows).toContainText('模型服务拒绝了本次请求')
    await expect(rows.getByText('1 条缺少原文依据', { exact: true })).toHaveCount(1)
    expect(calls).toHaveLength(3)
    await studyCapture(p, 'analysis-retry')
    await button(p, '重试失败项').click()
    await expect(p.getByText('已覆盖 3 章', { exact: true })).toBeVisible({ timeout: 15000 })
    await expect(rows.getByText('1 条缺少原文依据', { exact: true })).toHaveCount(3)
    await expect(rows.getByText(/^第 \d+ 版$/)).toHaveCount(3)
    await expect(rows).not.toContainText('不在正文里的话')
    const sent = calls.slice(1).map((c) => JSON.parse(c).text)
    expect(sent).toHaveLength(4)
    expect(new Set(sent).size).toBe(3)
    expect(sent[1]).toBe(sent[2])
    await p.setViewportSize({ width: 390, height: 844 })
    await studyCapture(p, 'analysis-retry-mobile')
    expect(await p.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    await button(p, '查看记忆与来源').click()
    await expect(p.getByText('雾中有人敲钟', { exact: true })).toHaveCount(3)
    expect(calls).toHaveLength(5)
  } finally {
    analysisAttempt = 0
  }
})

test('生成中可读片段，排队可暂停恢复，外发未决禁止继续，取消后迟到内容不入稿', async ({
  page: p,
  context,
}) => {
  await newBook(p)
  await p.locator('.modes').getByText('AI 主笔').click()
  await button(p, '允许本书使用外部模型').click()
  await expect(button(p, '预览输入')).toBeVisible()
  const url = p.url()
  let release!: () => void
  heldStream = new Promise<void>((resolve) => {
    release = resolve
  })
  const held = [p, await context.newPage()]
  const queued = await context.newPage()
  async function submit(q: Page, instruction: string) {
    await q.getByLabel('本章要求').fill(instruction)
    await button(q, '预览输入').click()
    await button(q, '生成第 1 章候选稿').click()
  }
  try {
    for (const q of [...held.slice(1), queued]) {
      await q.goto(url)
      await expect(q.locator('.tiptap')).toBeVisible()
      await q.locator('.modes').getByText('AI 主笔').click()
      await expect(button(q, '预览输入')).toBeEnabled()
    }
    for (const [i, q] of held.entries()) {
      await submit(q, '等待海风' + i)
      await expect(q.getByText('海面起雾，', { exact: true })).toBeVisible({ timeout: 12000 })
    }
    await submit(queued, '潮汐')
    await expect(queued.getByText(/等待执行/)).toBeVisible()
    await queued.goto('/tasks')
    await expect(async () => {
      await button(queued, '刷新').click()
      await expect(queued.getByText(/站点的执行位已满/)).toBeVisible({ timeout: 500 })
    }).toPass({ timeout: 5500 })
    await button(queued, '任务详情').first().click()
    await button(queued, '暂停').click()
    await expect(button(queued, '继续任务')).toBeEnabled()
    queued.once('dialog', (dialog) => dialog.accept())
    await button(queued, '继续任务').click()
    await expect(queued.getByText('第 2 次执行', { exact: true })).toBeVisible()
    queued.once('dialog', (dialog) => dialog.accept())
    await button(queued, '取消任务').click()
    await expect(queued.getByText('已取消', { exact: true }).first()).toBeVisible()
    expect(calls).toHaveLength(3)
    await button(p, '暂停').click()
    await expect(p.getByText(/外部请求尚未确认/)).toBeVisible()
    await expect(button(p, '继续')).toHaveCount(0)
    await expect(button(p, '重试节点')).toHaveCount(0)
    await studyCapture(p, 'writing-paused')
    for (const q of held) {
      q.once('dialog', (dialog) => dialog.accept())
      await button(q, '取消任务').click()
      await expect(q.getByText(/候选稿 · 已取消/)).toBeVisible()
    }
    release()
    await p.reload()
    await expect(p.getByText(/候选稿 · 已取消/)).toBeVisible()
    await expect(p.locator('.tiptap')).toHaveText('')
    await expect(button(p, '采纳为草稿')).toHaveCount(0)
    expect(calls).toHaveLength(3)
  } finally {
    release()
    heldStream = undefined
    await held[1].close()
    await queued.close()
  }
})

test('本书主笔与审稿模型分别预选，临时改选不影响默认，设置不触发外发', async ({ page: p }) => {
  await button(p, '添加连接').click()
  await p.getByLabel('显示名称').fill('本机审稿')
  await p.getByLabel('服务地址').fill('http://127.0.0.1:18646/v1')
  await p.getByLabel('模型名称').fill('review')
  await button(p, '保存连接').click()
  await expect(p.getByText('本机审稿', { exact: true }).first()).toBeVisible()
  await newBook(p)
  await p.getByText('作品概览与资料').click()
  await button(p, '作品设置').click()
  await button(p, '模型绑定').click()
  const writer = p.getByLabel('默认主笔模型'),
    review = p.getByLabel('默认审稿模型')
  await writer.selectOption({ label: '本机验证 · local' })
  await review.selectOption({ label: '本机审稿 · review' })
  await button(p, '保存修改').click()
  await expect(p.getByRole('status')).toContainText('设置已保存')
  const a = await writer.inputValue(),
    b = await review.inputValue()
  expect(a).not.toBe(b)
  await p.getByRole('link', { name: '写作台', exact: true }).click()
  await expect(p.getByLabel('主笔模型')).toHaveValue(a)
  await p.getByLabel('主笔模型').selectOption(b)
  await button(p, '审稿').click()
  await expect(p.getByLabel('审稿模型')).toHaveValue(b)
  await button(p, 'AI 助手').click()
  await expect(p.getByLabel('主笔模型')).toHaveValue(b)
  await p.reload()
  await expect(p.getByLabel('主笔模型')).toHaveValue(a)
  await expect(button(p, '允许本书使用外部模型')).toBeVisible()
  expect(calls).toHaveLength(1)
})

test('拆书跨章情节保留未选空白，伏笔配对标为推断，往返两处原文不重发', async ({ page: p }) => {
  await p.goto('/study')
  const text = [
    '第一章 夜渡',
    '他藏起缺角铜钱。',
    '第二章 禁区',
    '门上有缺角铜钱。',
    '第三章 归来',
    '她用缺角铜钱打开暗格。',
  ]
  await p
    .locator('input[type=file]')
    .setInputFiles({ ...source, buffer: Buffer.from(text.join(String.fromCharCode(10))) })
  await p.getByText('手动选章').click()
  await p.getByLabel(/夜渡/).check()
  await p.getByLabel(/归来/).check()
  await button(p, '预览拆书范围').click()
  await button(p, '确认并开始拆书').click()
  await expect(p.getByRole('heading', { name: '拆书报告' })).toBeVisible({ timeout: 12000 })
  await button(p, '查看情节结构').click()
  await expect(p.getByText('第 2 章未选')).toBeVisible()
  await expect(p.locator('mark')).toHaveText(text[1])
  await button(p, '第 3 章 · 打开暗格').click()
  await expect(p.locator('mark')).toHaveText(text[5])
  await studyCapture(p, 'study-structure')
  await button(p, '伏笔与回收').click()
  await expect(p.getByText('推断', { exact: true })).toBeVisible()
  await expect(p.getByText(/缺角铜钱.*可能/)).toBeVisible()
  await expect(p.locator('mark')).toHaveText(text[1])
  await expect(p.getByLabel('关联段落')).toContainText(text[5])
  await button(p, '回收 · 第 3 章').click()
  await expect(p.locator('mark')).toHaveText(text[5])
  await expect(p.getByLabel('关联段落')).toContainText(text[1])
  await studyCapture(p, 'study-pair')
  await button(p, '情节结构').click()
  await expect(p.locator('mark')).toHaveText(text[5])
  await p.setViewportSize({ width: 390, height: 844 })
  await button(p, '伏笔与回收').click()
  await expect(button(p, '回收 · 第 3 章')).toHaveAttribute('aria-pressed', 'true')
  await expect(p.locator('mark')).toHaveText(text[5])
  await studyCapture(p, 'study-pair-mobile')
  expect(await p.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await button(p, '埋设 · 第 1 章').click()
  await expect(p.locator('mark')).toHaveText(text[1])
  expect(calls).toHaveLength(3)
  expect(calls.join('')).not.toContain('门上')
})

test('作品隐私可进入账号外发开关，撤回后本书授权保留，仍可手写', async ({ page: p }) => {
  await newBook(p)
  const url = p.url()
  await button(p, '允许本书使用外部模型').click()
  await expect(button(p, '预览输入')).toBeVisible()
  await p.getByText('作品概览与资料').click()
  await button(p, '作品设置').click()
  await button(p, '隐私').click()
  await expect(p.getByLabel('允许本书使用外部模型')).toBeChecked()
  await p.getByRole('link', { name: '核对账号权限' }).click()
  await button(p, '关闭账号外发').click()
  await expect(button(p, '开启账号外发')).toBeVisible()
  p.once('dialog', (d) => d.dismiss())
  await button(p, '开启账号外发').click()
  await p.reload()
  await expect(button(p, '开启账号外发')).toBeVisible()
  await p.goto(url)
  await expect(p.getByText('账号已禁止外发，仍可手写和保存。')).toBeVisible()
  await expect(button(p, '预览输入')).toHaveCount(0)
  await p.locator('.tiptap').fill('潮落了。')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  await p.getByText('作品概览与资料').click()
  await button(p, '作品设置').click()
  await button(p, '隐私').click()
  await expect(p.getByLabel('允许本书使用外部模型')).toBeChecked()
  await expect(p.getByText(/作品授权不能覆盖账号限制/)).toBeVisible()
  expect(calls).toHaveLength(1)
})

async function plan(p: Page, question: string) {
  await p.getByLabel('本轮问题').fill(question)
  await button(p, '发送').click()
}

test('策划建书直接沿用模型窗口、预留输出和思考设置', async ({ page: p }) => {
  await button(p, '模型配置').click()
  await button(p, '1M').click()
  await button(p, '8Ki').click()
  await button(p, 'medium').click()
  await button(p, '保存配置').click()
  await expect(p.getByText('模型配置已保存')).toBeVisible()
  await p.goto('/new?mode=dialogue')
  await button(p, '模型与上下文').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog.getByLabel('输入预算')).toHaveCount(0)
  await expect(dialog).toContainText('1,000,000')
  await expect(dialog).toContainText('8,192')
  await expect(dialog).toContainText('medium')
  await p.setViewportSize({ width: 390, height: 844 })
  await expect(dialog.getByRole('link', { name: '在模型管理中修改' })).toBeVisible()
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
  if (process.env.LULLOMI_CAPTURE)
    await p.screenshot({ path: process.env.LULLOMI_CAPTURE + '/planning-model.png' })
  await button(p, '关闭').click()
  await p.getByLabel('本轮问题').fill('海岛')
  const request = p.waitForRequest('**/me/book-discussions/context/preview')
  await button(p, '预览').click()
  expect((await request).postDataJSON()).not.toHaveProperty('context_chars')
  await expect(dialog).toContainText(/991,?808/)
  await button(p, '确认发送').click()
  await expect(button(p, '核对作品信息')).toBeVisible()
  expect(options).toEqual({ model: 'local', max_tokens: 8192, reasoning_effort: 'medium' })
})

test('策划建书在另一标签更新模型后可刷新预览，不自动发送', async ({ page: p }) => {
  const other = await p.context().newPage()
  await other.goto('/models')
  await p.goto('/new?mode=dialogue')
  await expect(button(p, '模型与上下文')).toContainText('local')
  await other.getByRole('button', { name: '模型配置' }).click()
  await button(other, '200k').click()
  await button(other, '保存配置').click()
  await expect(other.getByText('模型配置已保存')).toBeVisible()
  await other.close()
  await p.getByLabel('本轮问题').fill('海岛')
  await button(p, '预览').click()
  const dialog = p.getByRole('dialog')
  await expect(dialog.getByRole('alert')).toContainText('模型')
  await expect(button(p, '确认发送')).toBeDisabled()
  await button(p, '刷新模型').click()
  await expect(dialog).toContainText('200,000')
  await expect(dialog).toContainText('海岛')
  expect(calls).toEqual(['请回复 OK'])
})

test('策划 Agent 等待首字可停，流中刷新保留片段，待发追问不会自动发送', async ({ page: p }) => {
  const before = closedStreams
  await p.goto('/new?mode=dialogue')
  await plan(p, '等首字')
  await expect.poll(() => calls.length).toBe(2)
  await button(p, '停止生成').click()
  await expect.poll(() => closedStreams).toBe(before + 1)
  await expect(button(p, '重新提问')).toBeVisible()
  await plan(p, '等后文')
  await expect(p.locator('.rounds')).toContainText('一盏灯')
  await studyCapture(p, 'agent-stream')
  await p.getByLabel('本轮问题').fill('另一个方向')
  await button(p, '加入待发').click()
  await expect(p.getByText('另一个方向', { exact: true })).toBeVisible()
  await p.reload()
  await expect(p.locator('.rounds')).toContainText('一盏灯')
  await expect(p.locator('.rounds')).not.toContainText('reply')
  await button(p, '停止生成').click()
  await expect.poll(() => closedStreams).toBe(before + 2)
  await expect(p.locator('.rounds')).toContainText('一盏灯')
  expect(calls).toHaveLength(3)
  await button(p, '取出追问').click()
  await button(p, '预览').click()
  await expect(p.getByRole('dialog')).not.toContainText('一盏灯')
  await button(p, '确认发送').click()
  await expect(button(p, '核对作品信息')).toBeVisible()
  expect(JSON.parse(calls[3]).history).toEqual([])
  await expect(button(p, '取出追问')).toHaveCount(0)
})

test('策划 Agent 压缩后查询草案，使用量和备选隔离，从历史轮分支', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '海上的邮差')
  await expect(button(p, '核对作品信息')).toBeVisible()
  await button(p, '模型与上下文').click()
  await button(p, '压缩上下文').click()
  await p.getByLabel('允许检索本段问答和草案').check()
  await button(p, '关闭').click()
  await p.getByLabel('本轮问题').fill('寻找邮差')
  await button(p, '预览').click()
  await expect(p.getByRole('dialog')).toContainText('已压缩 1 轮')
  await button(p, '确认发送').click()
  await expect(p.locator('.rounds')).toContainText('找到了邮差。')
  await expect(p.getByText(/检索草案 · 1 条/)).toBeVisible()
  expect(JSON.parse(calls[2]).summary).toContain('海上的邮差')
  expect(JSON.parse(calls[2]).history).toEqual([])
  expect(calls[3]).not.toContain('旧信的故事')
  await button(p, '从第 1 轮另聊').click()
  await plan(p, '换一个结局')
  await expect(button(p, '核对作品信息')).toBeVisible()
  expect(JSON.parse(calls[4]).history).toHaveLength(1)
  expect((await (await p.request.get('/api/v1/me/book-discussions')).json()).items).toHaveLength(2)
})

test('策划 Agent 生成中改问须重新预览，已取消的问题可以回看', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '等后文')
  await expect(p.locator('.rounds')).toContainText('一盏灯')
  await p.getByLabel('本轮问题').fill('换成夜航')
  await button(p, '补充指令并改问').click()
  await expect(p.getByRole('dialog')).toContainText('补充指令：换成夜航')
  await button(p, '关闭').click()
  expect(calls).toHaveLength(2)
  await button(p, '补充指令并改问').click()
  await button(p, '确认发送').click()
  await expect(button(p, '核对作品信息')).toBeVisible()
  expect(calls).toHaveLength(3)
  expect(JSON.parse(calls[2]).question).toBe('等后文\n补充指令：换成夜航')
  expect(calls[2]).not.toContain('一盏灯')
  await p.getByText('未完成的问答（1）').click()
  await button(p, '已取消 · 等后文').click()
  await expect(p.locator('.rounds')).toContainText('一盏灯')
})

test('策划 Agent 编辑压缩纪要，重新生成保留旧对话，不带入旧答案', async ({ page: p }) => {
  await p.setViewportSize({ width: 390, height: 844 })
  await p.goto('/new?mode=dialogue')
  await plan(p, '海岛')
  await expect(button(p, '核对作品信息')).toBeVisible()
  await button(p, '模型与上下文').click()
  await button(p, '压缩上下文').click()
  await button(p, '关闭').click()
  await p.getByLabel('本轮问题').fill('给他起个名字')
  await button(p, '预览').click()
  await button(p, '编辑纪要').click()
  await p.getByLabel('本次发送的纪要').fill('作者决定用一座海岛')
  await studyCapture(p, 'agent-mobile-memo')
  await button(p, '更新预览').click()
  await button(p, '确认发送').click()
  await expect(button(p, '核对作品信息')).toBeVisible()
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  expect(JSON.parse(calls[2]).summary).toBe('作者决定用一座海岛')
  await button(p, '重新生成第 2 轮').click()
  await expect(p.getByLabel('本轮问题')).toHaveValue('给他起个名字')
  await button(p, '发送').click()
  await expect(button(p, '核对作品信息')).toBeVisible()
  expect(JSON.parse(calls[3]).history).toHaveLength(1)
  expect(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  )
})

test('策划 Agent 首轮重做和对话内查找，分支彼此独立', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '初次来信')
  await button(p, '重新生成第 1 轮').click()
  await plan(p, '另一封信')
  await expect(p.getByText('已讨论 1 轮')).toBeVisible()
  expect(JSON.parse(calls[2]).history).toEqual([])
  await plan(p, '两个结局')
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  await plan(p, '三个名字')
  await expect(p.getByText('已讨论 3 轮')).toBeVisible()
  await button(p, '查找问答').click()
  await p.getByLabel('查找本段对话').fill('两个结局')
  await expect(p.locator('.rounds article')).toHaveCount(1)
  await expect(p.locator('.rounds')).not.toContainText('初次来信')
  expect(calls).toHaveLength(5)
})

test('策划工作区长回复独立滚动，点选直接续聊，跨会话与窄屏恢复', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await expect(button(p, '发送')).toBeVisible()
  await studyCapture(p, 'sessions-empty')
  await plan(p, '旧灯塔的三十年')
  const choice = button(p, '选择远洋船员')
  await expect(choice).toBeEnabled({ timeout: 12000 })
  const list = p.getByRole('navigation', { name: '策划对话列表' })
  await expect(list.locator('[aria-current="page"]')).toContainText('旧灯塔的三十年')
  async function checkReading() {
    await expect
      .poll(() => p.locator('.rounds').evaluate((el) => el.clientHeight / innerHeight))
      .toBeGreaterThan(0.6)
    console.log(
      '阅读区高度',
      await p.locator('.rounds').evaluate((el) => [innerWidth, innerHeight, el.clientHeight]),
    )
    await expect(p.getByLabel('本轮问题')).toBeInViewport()
    await expect
      .poll(() => p.evaluate(() => document.documentElement.scrollHeight - innerHeight))
      .toBeLessThanOrEqual(1)
  }
  await checkReading()
  await expect(button(p, '回到最新')).toBeVisible()
  await studyCapture(p, 'sessions-reading')
  await expect(button(p, '定位选项')).toBeVisible()
  await button(p, '专注阅读').click()
  await expect
    .poll(() => p.locator('.rounds').evaluate((el) => el.clientHeight / innerHeight))
    .toBeGreaterThan(0.72)
  await studyCapture(p, 'sessions-focused')
  console.log(
    '专注模式高度',
    await p.locator('.rounds').evaluate((el) => [innerWidth, innerHeight, el.clientHeight]),
  )
  await button(p, '退出专注阅读').click()
  await button(p, '回到最新').click()
  await expect(choice).toBeInViewport()
  await studyCapture(p, 'sessions-choices')
  await p.getByLabel('本轮问题').fill('留在本页的手写问题')
  await choice.evaluate((el: HTMLButtonElement) => {
    el.click()
    el.click()
  })
  await expect(p.getByText('已讨论 2 轮')).toBeVisible({ timeout: 12000 })
  await expect(p.getByLabel('本轮问题')).toHaveValue('留在本页的手写问题')
  expect(calls).toHaveLength(3)
  expect(JSON.parse(calls[2]).question).toBe('谁住在岛上？\n我选远洋船员')
  expect(calls[2]).not.toMatch(/留在本页|无人居住|守塔人/)
  await expect(list.locator('[aria-current="page"]')).toContainText('旧灯塔的三十年')
  await expect(list.locator('[aria-current="page"]')).toHaveCount(1)
  await button(p, '另开对话').click()
  await expect(p.getByLabel('本轮问题')).toHaveValue('')
  await plan(p, '另一座岛')
  await expect(button(p, '选择潮汐')).toBeEnabled()
  expect(JSON.parse(calls[3]).history).toEqual([])
  await list.getByRole('searchbox').fill('灯塔')
  await expect(list.getByText('另一座岛')).toHaveCount(0)
  await button(p, '旧灯塔的三十年').click()
  await expect(p.getByLabel('本轮问题')).toHaveValue('留在本页的手写问题')
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  await studyCapture(p, 'sessions-sidebar')
  await p.getByLabel('本轮问题').fill('')
  await p.reload()
  await expect(p.getByText('已选远洋船员')).toBeVisible()
  await expect(choice).toHaveCount(0)
  await p.setViewportSize({ width: 390, height: 844 })
  await checkReading()
  await button(p, '回到最新').click()
  await studyCapture(p, 'sessions-reading-mobile')
  await button(p, '对话列表').click()
  await studyCapture(p, 'sessions-list-mobile')
  await button(p, '另一座岛').click()
  await expect(button(p, '选择潮汐')).toBeEnabled()
  await expect(p.locator('.rounds')).not.toContainText('远洋船员')
  await studyCapture(p, 'sessions-choices-mobile')
  await p.setViewportSize({ width: 320, height: 640 })
  await studyCapture(p, 'sessions-compact')
  await expect(p.getByLabel('本轮问题')).toBeInViewport()
  await p.setViewportSize({ width: 390, height: 844 })
  await button(p, '选择潮汐').click()
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  expect(calls).toHaveLength(5)
  expect(calls[4]).not.toContain('远洋船员')
})

test('策划点选回执丢失后主动核对，复用原键且不重复调用', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '一封未寄的信')
  await expect(button(p, '选择旧信')).toBeEnabled()
  const keys: string[] = []
  await p.route('**/me/book-discussions', async (route) => {
    if (route.request().method() === 'POST') {
      keys.push(route.request().headers()['idempotency-key'])
      if (keys.length === 1) {
        expect((await route.fetch()).ok()).toBeTruthy()
        return route.abort()
      }
    }
    await route.continue()
  })
  await button(p, '选择旧信').click()
  await expect(p.getByRole('alert')).toContainText('结果不明')
  await button(p, '选择旧信').click()
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  expect(keys).toEqual([expect.any(String), keys[0]])
  expect(calls).toHaveLength(3)
})

test('策划点选时撤回授权，不发送输入框内容或改写草案', async ({ page: p, context }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '寻找船票')
  await expect(button(p, '选择旧信')).toBeEnabled()
  const settings = await context.newPage()
  await settings.goto('/account')
  await button(settings, '关闭账号外发').click()
  await expect(button(settings, '开启账号外发')).toBeVisible()
  await p.getByLabel('本轮问题').fill('手写草稿')
  await button(p, '选择旧信').click()
  await expect(p.getByRole('alert')).toContainText('外发设置')
  await expect(button(p, '选择旧信')).toBeDisabled()
  await expect(p.getByLabel('本轮问题')).toHaveValue('手写草稿')
  expect(calls).toHaveLength(2)
})

test('策划方向可组合后直接发送，自行回答仍可预览且不携带未选项', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '岛上旧闻')
  await button(p, '组合方向').click()
  await button(p, '选择旧信').click()
  await button(p, '选择守灯人').click()
  expect(calls).toHaveLength(2)
  await button(p, '发送组合').click()
  await expect(p.getByText('已选旧信、守灯人')).toBeVisible()
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  expect(JSON.parse(calls[2]).question).toContain('旧信的故事')
  expect(JSON.parse(calls[2]).question).toContain('守灯人的故事')
  expect(calls[2]).not.toContain('潮汐的故事')
  await button(p, '另开对话').click()
  await plan(p, '旧灯塔的三十年')
  await button(p, '定位选项').click()
  await expect(button(p, '选择远洋船员')).toBeInViewport()
  await button(p, '自己回答').click()
  await expect(p.getByLabel('本轮问题')).toBeFocused()
  await p.getByLabel('本轮问题').fill('一个年迈的邮差')
  await button(p, '预览').click()
  await expect(p.getByRole('dialog')).toContainText('谁住在岛上？')
  await expect(p.getByRole('dialog')).not.toContainText('远洋船员')
  await button(p, '确认发送').click()
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  expect(JSON.parse(calls[4]).history[0].reply).toContain('谁住在岛上？')
  expect(calls[4]).not.toContain('远洋船员')
})

test('流式回复切换对话后可继续阅读，上翻期间结束生成不跳到底部', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '慢慢说')
  const log = p.locator('.rounds')
  try {
    await expect(log).toContainText('大海在门外。')
    await button(p, '另开对话').click()
    await expect(log).not.toContainText('大海在门外。')
    await button(p, '慢慢说').click()
    await expect(log).toContainText('大海在门外。')
    await expect(button(p, '停止生成')).toBeEnabled()
    await log.evaluate((el) => {
      el.scrollTop = 155
    })
    await expect(button(p, '回到最新')).toBeVisible()
    await expect.poll(() => !!continuePlanning).toBe(true)
    continuePlanning?.()
    await expect(p.getByText('已讨论 1 轮')).toBeVisible()
    await expect(log).toContainText('读者还在看前文。')
    expect(await log.evaluate((el) => el.scrollTop)).toBeLessThan(200)
    await button(p, '回到最新').click()
    await expect(button(p, '复制回复')).toBeInViewport()
    expect(calls).toHaveLength(2)
  } finally {
    continuePlanning?.()
    continuePlanning = undefined
  }
})

test('手写策划点击或快捷键直接发送，输入法与重复点击不会误发', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  const field = p.getByLabel('本轮问题')
  const send = button(p, '发送')
  await expect(send).toBeVisible()
  await field.fill('   ')
  await expect(send).toBeDisabled()
  await field.fill('岛上的旧相册')
  await field.press('Enter')
  await expect(field).toHaveValue('岛上的旧相册\n')
  await field.dispatchEvent('keydown', {
    key: 'Enter',
    code: 'Enter',
    isComposing: true,
    ctrlKey: true,
  })
  await expect(send).toBeEnabled()
  await send.evaluate((el: HTMLButtonElement) => {
    el.click()
    el.click()
  })
  await expect(p.getByRole('dialog')).toHaveCount(0)
  await expect(button(p, '核对作品信息')).toBeVisible()
  expect(calls).toHaveLength(2)
  await expect(field).toHaveValue('')
  await field.fill('谁拍下了这张照片？')
  await field.press('ControlOrMeta+Enter')
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  await expect(p.getByRole('dialog')).toHaveCount(0)
  expect(calls).toHaveLength(3)
  expect(JSON.parse(calls[2]).question).toBe('谁拍下了这张照片？')
  expect((await (await p.request.get('/api/v1/projects')).json()).items).toHaveLength(0)
})

test('手写直发在范围校验失败与回执丢失后保留内容，手动重试只调用一次', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  const field = p.getByLabel('本轮问题')
  const send = button(p, '发送')
  await field.fill('月亮的影子')
  await p.route(
    '**/me/book-discussions/context/preview',
    (route) => route.fulfill({ status: 413, json: { message: '输入超出预算' } }),
    { times: 1 },
  )
  await send.click()
  await expect(p.getByRole('alert')).toContainText('输入超出预算')
  await expect(field).toHaveValue('月亮的影子')
  expect(calls).toHaveLength(1)
  const keys: string[] = []
  await p.route('**/me/book-discussions', async (route) => {
    if (route.request().method() === 'POST') {
      keys.push(route.request().headers()['idempotency-key'])
      if (keys.length === 1) {
        expect((await route.fetch()).ok()).toBeTruthy()
        return route.abort()
      }
    }
    await route.continue()
  })
  await send.click()
  await expect(p.getByRole('alert')).toContainText('结果不明')
  await expect(field).toHaveValue('月亮的影子')
  await send.click()
  await expect(button(p, '核对作品信息')).toBeVisible()
  expect(keys).toEqual([expect.any(String), keys[0]])
  expect(calls).toHaveLength(2)
})

test('删除策划对话可取消，保留其他草稿，窄屏删除当前项后可以重新提问', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '海边的来信')
  await expect(button(p, '选择旧信')).toBeEnabled()
  const first = p.url()
  await p.getByLabel('本轮问题').fill('第一段未发文字')
  await button(p, '另开对话').click()
  await plan(p, '港口的钟声')
  await expect(button(p, '选择旧信')).toBeEnabled()
  const second = p.url()
  await p.getByLabel('本轮问题').fill('保留第二段文字')
  await expect(button(p, '删除对话 海边的来信')).toBeVisible()
  await studyCapture(p, 'remove-list')
  await button(p, '删除对话 海边的来信').click()
  const dialog = p.getByRole('dialog', { name: '删除对话' })
  await expect(dialog).toContainText('海边的来信')
  await studyCapture(p, 'remove-confirm')
  await button(p, '取消').click()
  await expect(dialog).toHaveCount(0)
  await expect(button(p, '海边的来信')).toBeVisible()
  await button(p, '删除对话 海边的来信').click()
  await button(p, '确认删除').click()
  await expect(button(p, '海边的来信')).toHaveCount(0)
  await expect(p).toHaveURL(second)
  await expect(p.getByLabel('本轮问题')).toHaveValue('保留第二段文字')
  await p.setViewportSize({ width: 390, height: 844 })
  await button(p, '对话列表').click()
  await button(p, '删除对话 港口的钟声').click()
  await studyCapture(p, 'remove-mobile')
  await button(p, '确认删除').click()
  await expect(p.getByRole('dialog')).toHaveCount(0)
  await expect(p.getByText('从一句灵感开始')).toBeVisible()
  await expect(p.getByLabel('本轮问题')).toHaveValue('')
  await expect(p).not.toHaveURL(/discussion=/)
  await p.reload()
  await button(p, '对话列表').click()
  await expect(p.getByText('发送后可在这里继续对话。')).toBeVisible()
  await button(p, '关闭').click()
  for (const url of [first, second]) {
    const id = new URL(url).searchParams.get('discussion')
    expect((await p.request.get('/api/v1/me/book-discussions/' + id)).status()).toBe(404)
  }
  expect(calls).toHaveLength(3)
  await plan(p, '重开故事')
  await expect(button(p, '选择旧信')).toBeEnabled()
  expect(JSON.parse(calls[3]).history).toEqual([])
})

test('策划删除中断生成，回执丢失后同键核对，旧链接不显示历史', async ({ page: p }) => {
  const before = closedStreams
  await p.goto('/new?mode=dialogue')
  await plan(p, '等后文')
  await expect(p.getByRole('log')).toContainText('一盏灯')
  const old = p.url()
  const keys: string[] = []
  await p.route('**/me/book-discussions/*', async (route) => {
    if (route.request().method() === 'DELETE') {
      keys.push(route.request().headers()['idempotency-key'])
      if (keys.length === 1) {
        expect((await route.fetch()).ok()).toBe(true)
        return route.abort()
      }
    }
    await route.continue()
  })
  await button(p, '删除对话 等后文').click()
  await button(p, '停止并删除').click()
  await expect(p.getByRole('dialog').getByRole('alert')).toContainText('结果不明')
  await button(p, '停止并删除').click()
  await expect(p.getByText('从一句灵感开始')).toBeVisible()
  await expect.poll(() => closedStreams).toBeGreaterThan(before)
  expect(keys).toEqual([expect.any(String), keys[0]])
  await p.goto(old)
  await expect(p.getByText('从一句灵感开始')).toBeVisible()
  await expect(p.getByRole('log')).not.toContainText('一盏灯')
  await expect(p.getByLabel('本轮问题')).toBeEditable()
  expect(calls).toHaveLength(2)
})

test('删除原对话后分支仍可阅读并从共享轮次另聊', async ({ page: p }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '黄昏的灯塔')
  await button(p, '从第 1 轮另聊').click()
  await plan(p, '晴天的渡口')
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  await button(p, '删除对话 黄昏的灯塔').click()
  await button(p, '确认删除').click()
  await expect(button(p, '黄昏的灯塔')).toHaveCount(0)
  await p.reload()
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  await button(p, '从第 1 轮另聊').click()
  await plan(p, '海岛之夏')
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  expect(JSON.parse(calls[3]).history).toHaveLength(1)
  await expect(button(p, '晴天的渡口')).toBeVisible()
  await expect(button(p, '海岛之夏')).toBeVisible()
})

test('策划删除确认时他页已续聊，拒绝删除并能打开最新一轮', async ({ page: p, context }) => {
  await p.goto('/new?mode=dialogue')
  await plan(p, '搁浅的船')
  await expect(button(p, '选择旧信')).toBeEnabled()
  await button(p, '删除对话 搁浅的船').click()
  const other = await context.newPage()
  await other.goto(p.url())
  await button(other, '选择旧信').click()
  await expect(other.getByText('已讨论 2 轮')).toBeVisible()
  await button(p, '确认删除').click()
  await expect(p.getByRole('dialog').getByRole('alert')).toContainText('对话已变化')
  await button(p, '返回列表').click()
  await expect(p.locator('.thread [aria-current]')).toHaveCount(0)
  await button(p, '搁浅的船').click()
  await expect(p.getByText('已讨论 2 轮')).toBeVisible()
  expect(calls).toHaveLength(3)
})
