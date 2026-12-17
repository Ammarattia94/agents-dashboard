const version='ammar-studio-shell-1'
const files=['./','./app.js','./analytics.js','./analytics.css','./art.json','./app.css','./manifest.webmanifest','./apple-touch-icon.png','./icon-192.png','./icon-512.png']
self.addEventListener('install',event=>event.waitUntil(caches.open(version).then(c=>c.addAll(files)).then(()=>self.skipWaiting())))
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()))
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url)
 if(url.origin!==self.location.origin||!files.some(file=>new URL(file,self.registration.scope).pathname===url.pathname))return
 event.respondWith((async()=>{
  const cache=await caches.open(version)
  try{
   const response=await fetch(event.request)
   if(!response.ok)return await cache.match(event.request,{ignoreSearch:true})||response
   await cache.put(event.request,response.clone())
   return response
  }catch{return cache.match(event.request,{ignoreSearch:true})}
 })())
})
