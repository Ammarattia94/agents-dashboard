const version='ammar-studio-shell-6'
const files=['./','./app.js?v=5','./analytics.js?v=6','./analytics.css?v=6','./art.json?v=4','./app.css?v=2','./manifest.webmanifest','./apple-touch-icon.png','./icon-192.png','./icon-512.png']
self.addEventListener('install',event=>event.waitUntil(caches.open(version).then(c=>c.addAll(files.map(file=>new Request(file,{cache:"reload"})))).then(()=>self.skipWaiting())))
self.addEventListener('activate',event=>event.waitUntil(Promise.all([self.clients.claim(),caches.delete('ammar-studio-shell-1'),caches.delete('ammar-studio-shell-2'),caches.delete('ammar-studio-shell-3'),caches.delete('ammar-studio-shell-4'),caches.delete('ammar-studio-shell-5')])))
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url)
 if(url.origin!==self.location.origin||!files.some(file=>new URL(file,self.registration.scope).pathname===url.pathname))return
 event.respondWith((async()=>{
  const cache=await caches.open(version)
  try{
   const response=await fetch(event.request,{cache:'no-cache'})
   if(!response.ok)return await cache.match(event.request,{ignoreSearch:true})||response
   await cache.put(event.request,response.clone())
   return response
  }catch{return cache.match(event.request,{ignoreSearch:true})}
 })())
})
