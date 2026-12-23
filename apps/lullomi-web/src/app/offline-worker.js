// Only the application shell and build assets are cached here. API data never enters Cache Storage.
const assets = __ASSET_LIST__
const name = 'lullomi-shell-' + __BUILD_ID__
self.addEventListener('install', event => event.waitUntil((async () => {
 const cache = await caches.open(name)
 await cache.addAll(['/', ...assets])
 await self.skipWaiting()
})()))
self.addEventListener('activate', event => event.waitUntil((async () => {
 for(const key of await caches.keys())if(key.startsWith('lullomi-shell-') && key!==name)await caches.delete(key)
 await self.clients.claim()
})()))
self.addEventListener('fetch', event => {
 const request=event.request, url=new URL(request.url)
 if(request.method!=='GET'||url.origin!==self.location.origin)return
 if(request.mode==='navigate'&&/^\/book\/[a-f0-9-]+\/write(?:\/[a-f0-9-]+)?\/?$/.test(url.pathname)){
  event.respondWith(fetch(request).catch(async()=> (await caches.open(name)).match('/')))
 }else if(assets.includes(url.pathname)){
  event.respondWith((async()=>await (await caches.open(name)).match(url.pathname)||fetch(request))())
 }
})
