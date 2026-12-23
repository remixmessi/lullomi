import {test,expect,type Page} from '@playwright/test'
import {readFile} from 'node:fs/promises'
import {button,start,newBook,source} from './fixture'
async function capture(p:Page,name:string){
 if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/'+name+'.png',fullPage:true})
 await expect.poll(()=>p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
}
async function getFile(p:Page,label:string){const [file]=await Promise.all([p.waitForEvent('download'),button(p,label).click()]);return file.path()}
test('个人空间按作品分包，另存手记和拆书，主动包含原件才能对读',async({page:p})=>{
 await start(p);await newBook(p);await p.locator('.tiptap').fill('随灯归来。');await expect(p.getByText('已同步',{exact:true})).toBeVisible()
 await p.goto('/library');await button(p,'新建手记').click();await p.getByLabel('标题').fill('潮汐表');await p.getByLabel('手记正文').fill('初九起航');await button(p,'保存手记').click();await expect(p.getByText('初九起航')).toBeVisible()
 await p.goto('/study');await p.locator('input[type=file]').setInputFiles(source);await expect(p.getByText('手动选章')).toBeVisible()
 await p.goto('/account');await expect(p.getByText('已用空间')).toBeVisible();await capture(p,'space');await p.getByRole('link',{name:/导出个人空间/}).click()
 await p.getByLabel('导出作品 雾港').check();await capture(p,'export');await button(p,'生成 2 个文件').click();const book=await getFile(p,'下载雾港 · 作品包'),library=await getFile(p,'下载个人资料包')
 const raw=JSON.parse(await readFile(book,'utf8'));expect(raw.books).toHaveLength(1);expect(raw.studies).toHaveLength(0);expect(raw.notes).toHaveLength(0)
 const data=JSON.parse(await readFile(library,'utf8'));expect(data.books).toHaveLength(0);expect(data.notes[0].body).toBe('初九起航');expect(data.studies[0].records.study_version[0].source_status).toBe('missing')
 await p.getByLabel('导出作品 雾港').uncheck();await p.getByLabel('另含拆书原件').check();await button(p,'生成 1 个文件').click();const full=await getFile(p,'下载个人资料包')
 await p.getByRole('link',{name:'恢复资料',exact:true}).click();const pick=p.locator('input[type=file]');await pick.setInputFiles(library);await expect(p.getByText(/同名手记.*潮汐表/)).toBeVisible();await expect(p.getByText(/缺少原件 1 份/)).toBeVisible();await capture(p,'restore');await button(p,'取消').click();await pick.setInputFiles(full);await expect(p.getByText(/同名拆书/)).toBeVisible();await expect(p.getByText(/缺少原件 1 份/)).toHaveCount(0);await button(p,'确认恢复').click();await expect(p.getByText('已恢复副本')).toBeVisible();await p.getByText('查看手记').click();await expect(button(p,'潮汐表')).toHaveCount(2);await button(p,'潮汐表').last().click();await expect(p.getByRole('heading',{name:'潮汐表'})).toBeVisible();await expect(p.getByText('初九起航')).toBeVisible()
})
test('注销预览可取消，密码错误保留账号，明确确认后旧会话和下载失效',async({page:p,context})=>{
 const {username,password}=await start(p);await newBook(p);await p.goto('/export');await button(p,'生成 1 个文件').click();const [download]=await Promise.all([p.waitForEvent('download'),button(p,'下载个人资料包').click()]);await download.path()
 const other=await context.newPage();await other.goto('/account');await expect(other.getByText('已用空间')).toBeVisible()
 await p.goto('/close-account');await button(p,'查看影响清单').click();await expect(p.getByText('1 部作品')).toBeVisible();await capture(p,'closure');await button(p,'取消').click();await expect(p.getByText('已用空间')).toBeVisible()
 await p.setViewportSize({width:390,height:844});await capture(p,'space-mobile');await p.getByRole('link',{name:'查看注销影响'}).click();await button(p,'查看影响清单').click();await button(p,'继续验证身份').click();await capture(p,'closure-mobile')
 await p.getByLabel('当前登录密码').fill('synthetic-wrong');await p.getByLabel('输入用户名确认').fill(username);await expect(button(p,'确认注销账号')).toBeDisabled();await p.getByLabel(/我已核对设备/).check();await p.getByLabel(/我理解注销后/).check();await button(p,'确认注销账号').click();await expect(p.getByRole('alert')).toContainText('密码有误');await expect(p.getByLabel('当前登录密码')).toHaveValue('');expect((await p.request.get('/api/v1/me')).status()).toBe(200)
 await p.getByLabel('当前登录密码').fill(password);await button(p,'确认注销账号').click();await expect(button(p,'登录')).toBeVisible();await expect(button(other,'登录')).toBeVisible();expect((await p.request.get('/api/v1/me')).status()).toBe(401);expect((await p.request.get(download.url())).ok()).toBe(false)
})
