import {test,expect,type Page} from '@playwright/test'
import {start,original,button} from './fixture'
async function prepare(p:Page){
 await p.getByTitle('稿纸设置').click();await p.getByRole('button',{name:/^(准备离线写作|更新离线资料)$/}).click();await expect(p.getByText('离线准备完成')).toBeVisible({timeout:12000});await expect(p.getByRole('button',{name:'更新离线资料'})).toBeEnabled();await button(p,'关闭').click()
 await expect.poll(()=>p.evaluate(()=>!!navigator.serviceWorker.controller)).toBe(true)
 expect(await p.evaluate(async()=>{for(const key of await caches.keys())for(const request of await (await caches.open(key)).keys())if(new URL(request.url).pathname.startsWith('/api/'))return true;return false})).toBe(false)
}
async function localChapter(p:Page,title:string,text:string,volume?:string){
 await button(p,'离线新章').click();await p.getByLabel('章节标题').fill(title);if(volume)await p.getByLabel('所属分卷').selectOption({label:volume});await button(p,'保存到本机').click();await expect(p.getByRole('heading',{name:title,exact:true})).toBeVisible();await p.getByLabel('离线正文').fill(text);await expect(p.getByLabel('离线正文')).toHaveValue(text);await expect(p.getByText(Array.from(text).length+' 字',{exact:true})).toBeVisible();await expect(p.getByText('仅存本机').first()).toBeVisible();await expect(p.getByText(/正在保存到本机/)).toHaveCount(0)
}
test('生产构建断网刷新，旧稿冲突和离线新章独立同步，丢失提交回执不重建',async({page:p,context,browser,baseURL})=>{
 const auth=await start(p);await original(p);const url=p.url();await prepare(p)
 const other=await browser.newPage({baseURL});await other.goto('/');await other.getByLabel('用户名或邮箱').fill(auth.username);await other.getByLabel('密码',{exact:true}).fill(auth.password);await button(other,'登录').click();await expect(other.getByText('我的作品').first()).toBeVisible();await other.goto(url);await expect(other.locator('.tiptap')).toHaveText('白帆靠岸。')
 await context.setOffline(true);await p.reload();const editor=p.getByLabel('离线正文');await expect(editor).toHaveValue('白帆靠岸。');await editor.fill('本机的潮声。');await expect(p.getByText(/1 份待同步/)).toBeVisible();await localChapter(p,'返航','灯灭之前。');await expect(p.getByText(/2 份待同步/)).toBeVisible();await p.reload();await expect(editor).toHaveValue('灯灭之前。');if(process.env.LULLOMI_CAPTURE)await p.screenshot({path:process.env.LULLOMI_CAPTURE+'/offline.png'})
 await other.locator('.tiptap').fill('另一台设备。');await expect(other.getByText('已同步',{exact:true})).toBeVisible()
 let lost=false;await p.route('**/chapters',async route=>{if(!lost&&route.request().method()==='POST'){const response=await route.fetch();expect(response.status()).toBe(201);lost=true;await route.abort('failed')}else await route.continue()})
 await context.setOffline(false);await expect(p.getByRole('alert')).toContainText('连接中断');expect(lost).toBe(true);await button(p,'重新同步').click();await expect(p.getByRole('dialog')).toContainText('本机的潮声。');await expect(p.getByRole('dialog')).toContainText('另一台设备。');await button(p,'保留两份并合并').click();await expect(p.locator('.tiptap')).toBeVisible();await other.reload();await expect(other.locator('.tiptap')).toContainText('本机的潮声。');await expect(other.locator('.tiptap')).toContainText('另一台设备。');const entry=other.locator('.leftPane').getByText('返航',{exact:true});await expect(entry).toHaveCount(1);await entry.click();await expect(other.locator('.tiptap')).toHaveText('灯灭之前。');await other.close()
})
test('离线新章原卷被移除，允许另选位置，退出后锁定旧标签',async({page:p,context})=>{
 await start(p);await original(p);await button(p,'分卷').first().click();await p.getByLabel('分卷标题').fill('新篇');await button(p,'创建').click();await expect(p.getByRole('dialog')).toBeHidden();await prepare(p);const url=p.url()
 const book=url.split('/book/')[1].split('/')[0],project='/api/v1/projects/'+book,branch=(await (await p.request.get(project)).json()).main_branch_id,path=project+'/branches/'+branch
 const volume=(await (await p.request.get(path+'/volumes')).json()).items.find((v:{title:string})=>v.title==='新篇');const ver=(await (await p.request.get(path+'/chapters')).json()).order_version,csrf=(await (await p.request.get('/api/v1/auth/csrf')).json()).csrf_token
 await context.setOffline(true);await p.reload();await localChapter(p,'回望','潮涨。','新篇')
 const res=await p.request.delete(path+'/volumes/'+volume.id,{headers:{'X-CSRFToken':csrf,'If-Match':'"'+ver+'"'}});expect(res.ok()).toBe(true)
 await context.setOffline(false);await expect(p.getByRole('dialog')).toContainText('原分卷已不可用');await button(p,'确认并同步').click();await expect(p.locator('.tiptap')).toHaveText('潮涨。');await p.getByText('作品概览与资料').click();await button(p,'账号菜单').click();await button(p,'退出登录').click();await expect(button(p,'登录')).toBeVisible();await context.setOffline(true);await p.goto(url);await expect(button(p,'登录')).toBeVisible();await expect(p.getByLabel('离线正文')).toHaveCount(0)
})

test('断网组词结束无额外输入事件，过期后共享登录隔离，再用个人设备找回本机稿',async({page:p,context})=>{
 const auth=await start(p);await original(p);await prepare(p);await context.setOffline(true);await p.reload()
 const editor=p.getByLabel('离线正文');await expect(editor).toHaveValue('白帆靠岸。')
 await editor.evaluate((el:HTMLTextAreaElement)=>{el.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));el.value='潮sheng';el.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}));el.value='潮声只留在本机。';el.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'潮声'}))})
 await expect(p.getByText(/1 份待同步/)).toBeVisible();await expect(p.getByText(/正在保存到本机/)).toHaveCount(0);await p.reload();await expect(editor).toHaveValue('潮声只留在本机。')
 await context.clearCookies();await context.setOffline(false);await expect(button(p,'登录')).toBeVisible();await expect(editor).toHaveCount(0)
 async function login(shared:boolean){await p.getByLabel('用户名或邮箱').fill(auth.username);await p.getByLabel('密码',{exact:true}).fill(auth.password);if(shared)await p.getByLabel('共享设备',{exact:true}).check();await button(p,'登录').click();await expect(p.locator('form').filter({has:p.getByRole('heading',{name:'登录',exact:true})})).toHaveCount(0)}
 await login(true);await expect(p.locator('.tiptap')).toHaveText('白帆靠岸。');await p.goto('/devices');await expect(p.getByText(/共享设备不会读取/)).toBeVisible();await expect(p.getByText('潮声只留在本机。')).toHaveCount(0);await button(p,'账号菜单').click();await button(p,'退出登录').click();await login(false);await expect(button(p,'账号菜单')).toBeVisible();await p.goto('/devices');await expect(p.getByText('潮声只留在本机。')).toBeVisible()
})
test('本机新章首次回执丢失后又编辑，重连须核对两稿且目录只建一次',async({page:p,context})=>{
 await start(p);await original(p);await prepare(p);await context.setOffline(true);await p.reload();await localChapter(p,'初雪','第一版。')
 let lost=false;await p.route('**/chapters',async r=>{if(!lost&&r.request().method()==='POST'){expect((await r.fetch()).status()).toBe(201);lost=true;await r.abort('failed')}else await r.continue()})
 await context.setOffline(false);await expect(p.getByRole('alert')).toContainText('连接中断');await p.getByLabel('离线正文').fill('第二版。');await expect(p.getByText(/正在保存到本机/)).toHaveCount(0);await button(p,'重新同步').click();const d=p.getByRole('dialog');await expect(d).toContainText('第一版。');await expect(d).toContainText('第二版。');await button(p,'保留两份并合并').click();await expect(p.locator('.tiptap')).toContainText('第一版。');await expect(p.locator('.tiptap')).toContainText('第二版。');await expect(p.locator('.leftPane').getByText('初雪',{exact:true})).toHaveCount(1)
})

test('两标签从同一份待同步稿连续编辑，刷新后各保留一份',async({page:p,context})=>{
 await start(p);await original(p);await prepare(p)
 const other=await context.newPage();await other.goto(p.url());await expect(other.locator('.tiptap')).toBeVisible();await prepare(other)
 await context.setOffline(true);await p.reload()
 const editor=p.getByLabel('离线正文');await editor.fill('共同的底稿')
 await expect(p.getByText(/离线写作 · 1 份待同步/)).toBeVisible()
 await other.reload();const second=other.getByLabel('离线正文');await expect(second).toHaveValue('共同的底稿')
 await editor.fill('甲的修改');await expect(p.getByText(/正在保存到本机/)).toHaveCount(0)
 await second.fill('乙的修改');await second.press('End');await second.pressSequentially('123')
 await expect(other.getByText(/正在保存到本机/)).toHaveCount(0)
 await p.reload();await expect(p.getByText(/2 份待同步/)).toBeVisible()
 const versions=p.locator('aside button').filter({hasText:'仅存本机'})
 const texts=[]
 for(const entry of await versions.all()){await entry.click();texts.push(await editor.inputValue())}
 expect(texts.sort()).toEqual(['甲的修改','乙的修改123'].sort())
})

test('设备页的旧移除操作不会删除另一标签刚写入的副本',async({page:p,context})=>{
 await start(p);await original(p);await prepare(p)
 const devices=await context.newPage();await devices.goto('/devices');await expect(devices.getByText('登录设备',{exact:true})).toBeVisible()
 await context.setOffline(true);await p.reload();const editor=p.getByLabel('离线正文');await editor.fill('第一份本机稿')
 await expect(p.getByText(/离线写作 · 1 份待同步/)).toBeVisible()
 await p.route('**/api/v1/me',route=>route.abort('failed'))
 await context.setOffline(false);await expect(p.getByRole('alert')).toBeVisible()
 await devices.reload();await expect(devices.getByText('第一份本机稿')).toBeVisible()
 await editor.fill('更新后的本机稿');await expect(p.getByText(/正在保存到本机/)).toHaveCount(0)
 devices.once('dialog', d=>d.accept());await button(devices,'移除副本').click()
 await expect(devices.getByText('更新后的本机稿')).toBeVisible()
 await devices.reload();await expect(devices.getByText('更新后的本机稿')).toBeVisible()
})

test('另一标签先同步后本章可继续保存，旧标签不能回退缓存', async ({ page: p, context }) => {
  await start(p)
  await original(p)
  await prepare(p)
  const other = await context.newPage()
  await other.goto(p.url())
  await expect(other.locator('.tiptap')).toBeVisible()
  await prepare(other)
  await context.setOffline(true)
  await p.reload()
  await p.getByLabel('离线正文').fill('共同的底稿')
  await expect(p.getByText(/离线写作 · 1 份待同步/)).toBeVisible()
  await other.reload()
  const editor = other.getByLabel('离线正文')
  await expect(editor).toHaveValue('共同的底稿')
  let release!: () => void
  const wait = new Promise<void>((resolve) => {
    release = resolve
  })
  await other.route(
    '**/api/v1/me',
    async (r) => {
      await wait
      await r.continue()
    },
    { times: 1 },
  )
  await context.setOffline(false)
  try {
    await expect(p.locator('.tiptap')).toHaveText('共同的底稿')
  } finally {
    release()
  }
  await expect(button(other, '重新同步')).toBeEnabled()
  await expect(other.getByText(/0 份待同步/)).toBeVisible()
  await context.setOffline(true)
  await p.reload()
  await expect.soft(p.getByLabel('离线正文')).toHaveValue('共同的底稿')
  await expect(editor).toHaveValue('共同的底稿')
  await editor.fill('继续写在原章')
  await expect(other.getByText(/离线写作 · 1 份待同步/)).toBeVisible()
  await other.reload()
  await expect(editor).toHaveValue('继续写在原章')
})

test('离线七章中六章成功后仍能续写刚同步的选中章', async ({ page: p, context }) => {
  await start(p)
  await original(p)
  await prepare(p)
  await context.setOffline(true)
  await p.reload()
  for (let n = 1; n <= 7; n++) await localChapter(p, '离线章' + n, '第' + n + '段')
  let posts = 0
  await p.route('**/chapters', (r) =>
    r.request().method() === 'POST' && ++posts === 7 ? r.abort('failed') : r.continue(),
  )
  await context.setOffline(false)
  await expect(p.getByRole('alert')).toContainText('连接中断')
  await expect(button(p, '重新同步')).toBeEnabled()
  await expect(p.getByText(/1 份待同步/)).toBeVisible()
  const editor = p.getByLabel('离线正文')
  await expect(editor).toHaveValue('第7段')
  await expect(p.locator('h1')).toHaveText('离线章7')
  await editor.fill('第七章继续写')
  await expect(p.getByText(/离线写作 · 2 份待同步/)).toBeVisible()
  await context.setOffline(true)
  await p.reload()
  await expect(editor).toHaveValue('第七章继续写')
  await expect(p.locator('h1')).toHaveText('离线章7')
  await context.setOffline(false)
  await expect(p.locator('.tiptap')).toHaveText('第七章继续写')
  await expect(p.locator('.leftPane').getByText('离线章7', { exact: true })).toHaveCount(1)
})

test('本机存储失败保留文本、下载入口与离开警告', async ({ page: p, context }) => {
  await start(p)
  await original(p)
  await prepare(p)
  await context.setOffline(true)
  await p.reload()
  const editor = p.getByLabel('离线正文')
  await expect(editor).toHaveValue('白帆靠岸。')
  await p.evaluate(() => {
    IDBObjectStore.prototype.add = () => {
      throw new DOMException('full', 'QuotaExceededError')
    }
  })
  await editor.fill('尚未落盘的正文')
  await expect(p.getByRole('alert')).toContainText('下载')
  await expect(p.getByText(/正文未保存/)).toBeVisible()
  await expect(editor).toHaveValue('尚未落盘的正文')
  await expect(button(p, '重新同步')).toBeDisabled()
  await expect(button(p, '离线新章')).toBeDisabled()
  expect(
    await p.evaluate(() => !dispatchEvent(new Event('beforeunload', { cancelable: true }))),
  ).toBe(true)
  const download = p.waitForEvent('download')
  await button(p, '下载本机稿').click()
  const { readFile } = await import('node:fs/promises')
  expect(await readFile(await (await download).path(), 'utf8')).toBe('尚未落盘的正文')
})

test('失效的离线新章只读，迟到的输入仍可下载且不能串章', async ({ page: p, context }) => {
  await start(p)
  await original(p)
  await prepare(p)
  await context.setOffline(true)
  await p.reload()
  await localChapter(p, '未同步新章', '待核对的正文')
  // 模拟另一窗口移除了唯一的本机新章，此时没有对应的服务器稿。
  await p.evaluate(
    () =>
      new Promise<void>((resolve, reject) => {
        const request = indexedDB.open('lullomi-writing')
        request.onsuccess = () => {
          const db = request.result,
            tx = db.transaction('copies', 'readwrite')
          tx.objectStore('copies').clear()
          tx.oncomplete = () => {
            db.close()
            resolve()
          }
          tx.onabort = () => reject(tx.error)
        }
        request.onerror = () => reject(request.error)
      }),
  )
  await context.setOffline(false)
  const editor = p.getByLabel('离线正文')
  await expect(p.getByText(/0 份待同步/)).toBeVisible()
  await expect(editor).not.toBeEditable()
  await expect(p.getByRole('alert')).toContainText('仅可查看')
  await expect(editor).toHaveValue('待核对的正文')
  await editor.evaluate((el: HTMLTextAreaElement) => {
    el.value = '最后一次组词'
    el.dispatchEvent(new InputEvent('input', { bubbles: true }))
  })
  await expect(p.getByText(/正文未保存/)).toBeVisible()
  await expect(p.getByRole('alert')).toContainText('下载')
  await button(p, '第二章 靠岸').click()
  await expect(editor).toHaveValue('最后一次组词')
  expect(
    await p.evaluate(() => !dispatchEvent(new Event('beforeunload', { cancelable: true }))),
  ).toBe(true)
})

test('同步回执落盘失败时本机稿和原操作一起保留', async ({ page: p, context }) => {
  await start(p)
  await original(p)
  await prepare(p)
  await context.setOffline(true)
  await p.reload()
  await localChapter(p, '风灯', '稿件仍在')
  await p.evaluate(() => {
    const put = IDBObjectStore.prototype.put
    IDBObjectStore.prototype.put = function (...args: Parameters<typeof put>) {
      if (this.name === 'papers') throw new DOMException('full', 'QuotaExceededError')
      return put.apply(this, args)
    }
  })
  await context.setOffline(false)
  await expect(p.getByRole('alert')).toBeVisible()
  await expect(button(p, '重新同步')).toBeEnabled()
  await expect(p.getByText(/1 份待同步/)).toBeVisible()
  await context.setOffline(true)
  await p.reload()
  await expect(p.getByLabel('离线正文')).toHaveValue('稿件仍在')
  await context.setOffline(false)
  await expect(p.locator('.tiptap')).toHaveText('稿件仍在')
  await expect(p.locator('.leftPane').getByText('风灯', { exact: true })).toHaveCount(1)
})

test('旧在线标签重新准备离线不能覆盖新章目录或较新正文', async ({ page: p, context }) => {
  await start(p)
  await original(p)
  await prepare(p)
  const old = await context.newPage()
  await old.goto(p.url())
  await expect(old.locator('.tiptap')).toHaveText('白帆靠岸。')
  await prepare(old)
  await p.locator('.tiptap').fill('新版本')
  await expect(p.getByText('已同步', { exact: true })).toBeVisible()
  await p.getByTitle('新建章节').click()
  await p.getByLabel('章节标题', { exact: true }).fill('回家')
  await button(p, '创建').click()
  await expect(p.getByRole('heading', { name: '回家' })).toBeVisible()
  await prepare(p)
  await prepare(old)
  await context.setOffline(true)
  await old.reload()
  await expect(old.getByLabel('离线正文')).toHaveValue('新版本')
  await expect(button(old, '回家')).toBeVisible()
})
