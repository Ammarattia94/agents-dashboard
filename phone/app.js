'use strict'
const $=id=>document.getElementById(id)
const fields={yt:'YouTube',ig:'Instagram',tt:'TikTok'}
const stamp=t=>t?new Date(t).toLocaleString('en-GB',{timeZone:'Africa/Cairo',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'Unavailable'
const old=t=>!t||Date.now()-Date.parse(t)>30*60*1000
let reading=null,activeKey=null,session=0,busy=false,offline=false
let db
async function store(action,value){
 if(!db)db=await new Promise((resolve,reject)=>{
  const req=indexedDB.open('ammar-studio-mobile-v1',1)
  req.onupgradeneeded=()=>req.result.createObjectStore('unlock')
  req.onsuccess=()=>{
   const connection=req.result
   connection.onclose=()=>{if(db===connection)db=null}
   connection.onversionchange=()=>{connection.close();if(db===connection)db=null}
   resolve(connection)
  }
  req.onerror=()=>reject(req.error)
 })
 return new Promise((resolve,reject)=>{
  const tx=db.transaction('unlock',action==='read'?'readonly':'readwrite')
  const bucket=tx.objectStore('unlock')
  const req=action==='read'?bucket.get('key'):action==='save'?bucket.put(value,'key'):bucket.delete('key')
  tx.oncomplete=()=>resolve(req.result)
  tx.onabort=()=>reject(tx.error)
 })
}

const savedData='studio-phone-encrypted',locked='studio-phone-locked'
// During a service worker upgrade an old cached page may still be open.
if(!$('opening')){
 const opening=document.createElement('section')
 opening.id='opening'
 opening.innerHTML='<p id="status">Opening Ammar Studio…</p><button id="retry" hidden>Try again</button><button id="manual" hidden>Use my code</button>'
 $('gate').before(opening)
 $('gate').hidden=true
 $('gate').querySelector('p').id='setupHint'
 $('gate').querySelector('.install').id='install'
 const confirm=document.createElement('div')
 confirm.hidden=true
 confirm.id='lockConfirm'
 confirm.innerHTML='Forget this device? <button id="cancelLock">Cancel</button><button id="forget">Forget and lock</button>'
 $('freshness').after(confirm)
}
const standalone=navigator.standalone||matchMedia('(display-mode: standalone)').matches
$('install').hidden=standalone||!/iPhone|iPad|iPod/.test(navigator.userAgent)
if(standalone)$('setupHint').textContent='Unlock here to remember this Home Screen icon.'
let audience={},channelBase='',art={},storageWarning='',artLabels={}
function showGate(){
 $('opening').hidden=true
 $('studio').hidden=true
 $('gate').hidden=false
}
function showReading(key,id,next,fromCache){
 if(id!==session)return
 reading=next
 activeKey=key
 offline=fromCache
 $('gate').hidden=$('opening').hidden=true
 $('studio').hidden=false
 $('pass').value=''
 render()
 if(!Object.keys(art).length)loadArt(key,id)
}
async function rememberKey(key,envelope,id){
 try{
  await store('save',key)
  const saved=await store('read')
  await decrypt(envelope,saved)
  if(session!==id)return
  try{localStorage.removeItem(locked)}catch{}
  navigator.storage?.persist?.().catch(()=>{})
  storageWarning=''
 }catch{
  if(id===session)storageWarning='This browser couldn’t save your unlock. You may need your code next time.'
 }
}
function recovery(message){
 $('opening').hidden=false
 $('gate').hidden=$('studio').hidden=true
 $('retry').hidden=$('manual').hidden=false
 $('status').textContent=message
}
async function restore(){
 const id=session
 $('retry').hidden=$('manual').hidden=true
 $('status').textContent='Opening Ammar Studio…'
 try{if(localStorage.getItem(locked))return showGate()}catch{}
 let key
 try{
  key=await Promise.race([store('read'),new Promise((_,reject)=>setTimeout(reject,5000))])
 }catch{
  if(id===session)recovery('Couldn’t read the saved unlock on this device.')
  return
 }
 if(id!==session)return
 if(!key)return showGate()
 try{
  const cached=JSON.parse(localStorage.getItem(savedData))
  if(cached){
   const data=await decrypt(cached,key)
   if(id!==session)return
   showReading(key,id,data,true)
   $('asof').textContent='Saved · '+stamp(data.updated)+' Cairo · Refreshing…'
  }
 }catch{}
 if(id===session)await refresh(key,false,true)
}
$('retry').onclick=restore
$('manual').onclick=showGate
function render(){
 const model={accounts:{yt:{},tt:{},ig:{}},gaps:[]}
 for(const platform of Object.keys(fields)){
  for(const profile of reading[platform]){
   const {key,name,handle,id,views,likes,comments,shares,posts,channelViews,recent=[],...rest}=profile
   const label=platform==='yt'?(artLabels[id]||name):name
   if(platform==='yt')names[key]=label
   model.accounts[platform][key]=id||handle||''
   model[key]??={}
   if(profile.saved||(platform==='yt'&&old(profile.updated)))model.gaps.push(key+'-'+platform)
   const totals={views,likes,comments,shares}
   model[key][platform]=platform==='yt'?{...rest,name:label,totals,views:channelViews,videos:posts,recent}
    :platform==='ig'?{...rest,posts,likes,comments}
    :{...rest,totals,recent:recent.map(row=>({...row,pending:row.views==null,url:'https://www.tiktok.com/@'+handle+'/video/'+row.id}))}
  }
 }
 audience=model
 channelView()
 for(const img of document.querySelectorAll('[data-art]')){
  if(art[img.dataset.art])img.src='data:image/jpeg;base64,'+art[img.dataset.art]
 }
 readingStatus()
}
function readingStatus(){
 const saved=reading.yt.filter(p=>p.saved||old(p.updated)).length
 const pending=offline||old(reading.updated)||saved>0
 const state=offline?'Offline':saved===reading.yt.length?'Saved YouTube totals':saved?'Some YouTube totals are saved':old(reading.updated)?'Saved':'Auto-refresh on'
 $('asof').textContent=state+' · '+(saved?'See channel times':stamp(reading.updated)+' Cairo')
 $('asof').classList.toggle('old',pending)
}
setInterval(()=>{if(!document.hidden&&reading){ageLabels();readingStatus()}},10000)
async function loadArt(key,id){
 try{
  const res=await fetch('./art.json?v=4',{cache:'no-cache',signal:AbortSignal.timeout(12000)})
  if(!res.ok)throw Error('Artwork unavailable')
  const data=await decrypt(await res.json(),key,true)
  if(id===session&&activeKey===key){
   if(!reading.yt.every(row=>data.art[row.key+'-banner.jpg']))throw Error('Incomplete banner set')
   art=data.art
   artLabels=data.youtubeNames||{}
   $('notice').textContent=storageWarning
   render()
  }
 }catch{
  if(id===session&&activeKey===key&&!Object.keys(art).length){
   $('notice').textContent='Channel banners are still loading. Retrying automatically.'
   setTimeout(()=>{if(id===session&&activeKey===key&&!Object.keys(art).length)loadArt(key,id)},15000)
  }
 }
}
const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0))
async function decrypt(envelope,key,isArt=false){
 if(envelope.version!==1)throw Error('version')
 const binary=await crypto.subtle.decrypt({name:'AES-GCM',iv:decode(envelope.iv),additionalData:new TextEncoder().encode('ammar-studio/v1')},key,decode(envelope.data))
 const data=JSON.parse(new TextDecoder().decode(binary))
 if(isArt&&data.art)return data
 if(!Object.keys(fields).every(p=>Array.isArray(data[p]))||!Date.parse(data.updated))throw Error('snapshot')
 return data
}
async function latest(signal){
 const fallback='https://raw.githubusercontent.com/Ammarattia94/7akamelahawy/studio-phone-data/latest.json?at='
 if(fallback.startsWith('https:')){
  try{
   const api='https://api.github.com/repos/Ammarattia94/7akamelahawy/contents/latest.json?ref=studio-phone-data&at='
   const response=await fetch(api+Date.now(),{cache:'no-store',credentials:'omit',headers:{Accept:'application/vnd.github.raw+json'},signal})
   if(response.ok){
    const body=await response.json()
    if(body.version===1&&body.data&&body.iv)return body
   }
  }catch{}
 }
 const response=await fetch(fallback+Date.now(),{cache:'no-store',credentials:'omit',signal})
 if(!response.ok)throw Error('offline')
 return response.json()
}
async function refresh(key=activeKey,save=false,restoring=false){
 if(!key||busy)return
 const id=session
 busy=true
 $('refresh').disabled=$('open').disabled=true
 $('error').textContent=''
 $('notice').textContent=storageWarning
 let envelope,cached=false
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000)
 try{
  try{
   envelope=await latest(controller.signal)
  }catch{
   cached=true
   try{envelope=JSON.parse(localStorage.getItem(savedData))}catch{}
   if(!envelope)throw Error('offline')
  }
  let next=await decrypt(envelope,key)
  if(!cached&&!reading)try{
   const stored=JSON.parse(localStorage.getItem(savedData))
   if(stored){
    const before=await decrypt(stored,key)
    if(Date.parse(before.updated)>Date.parse(next.updated)){next=before;cached=true}
   }
  }catch{}
  if(id!==session)return
  if(!reading||Date.parse(next.updated)>=Date.parse(reading.updated)){
   if(!cached)try{localStorage.setItem(savedData,JSON.stringify(envelope))}catch{}
  }else next=reading
  if(save)await rememberKey(key,envelope,id)
  if(id!==session)return
  $('notice').textContent=storageWarning
  showReading(key,id,next,cached)
 }catch(err){
  if(id!==session)return
  if(reading){
   offline=true
   render()
   $('notice').textContent='Refresh failed. Showing the last verified readings.'
  }else if(restoring){
   recovery(err.message==='offline'?'Your unlock is saved. Reconnect to load the dashboard.':'Couldn’t open the latest readings. Try again.')
  }else{
   $('error').textContent=err.message==='offline'?'No saved reading yet. Connect to the internet and try again.':'Unable to unlock. Check the code and try again.'
  }
 }finally{
  clearTimeout(timer)
  busy=false
  $('refresh').disabled=$('open').disabled=false
 }
}
$('pair').onsubmit=async event=>{
 event.preventDefault()
 const code=$('pass').value.replace(/[\s-]/g,'')
 if(!/^[a-f0-9]{32}$/i.test(code)){$('error').textContent='Enter all 32 letters and digits from your setup card.';return}
 const raw=Uint8Array.from(code.match(/../g),s=>parseInt(s,16))
 const key=await crypto.subtle.importKey('raw',raw,'AES-GCM',false,['decrypt'])
 raw.fill(0)
 await refresh(key,$('remember').checked)
}
$('lock').onclick=()=>{$('lockConfirm').hidden=false}
$('cancelLock').onclick=()=>{$('lockConfirm').hidden=true}
$('forget').onclick=async()=>{
 $('lockConfirm').hidden=true
 storageWarning=''
 session++
 try{localStorage.setItem('studio-phone-locked','1');localStorage.removeItem('studio-phone-encrypted')}catch{}
 activeKey=reading=null
 audience={}
 art={}
 artLabels={}
 for(const el of ['ytOverview','channels','instagram','sharedTT','notice','asof'])$(el)?.replaceChildren()
 $('studio').hidden=true
 $('pass').value=''
 try{await store('delete')}catch{$('error').textContent='Clear this site’s saved data to forget the code.'}
 showGate()
}
$('refresh').onclick=()=>refresh()
window.addEventListener('online',()=>refresh())
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()})
setInterval(()=>{if(!document.hidden)refresh()},120000)
if('serviceWorker' in navigator)navigator.serviceWorker.register('./sw.js').catch(()=>{})
restore()
