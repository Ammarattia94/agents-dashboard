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
  req.onsuccess=()=>resolve(req.result)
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

let audience={},channelBase='',art={}
function render(){
 const model={accounts:{yt:{},tt:{},ig:{}},gaps:[]}
 for(const platform of Object.keys(fields)){
  for(const profile of reading[platform]){
   const {key,name,handle,id,views,likes,comments,shares,posts,channelViews,recent=[],...rest}=profile
   names[key]=name
   model.accounts[platform][key]=id||handle||''
   model[key]??={}
   if(profile.saved)model.gaps.push(key+'-'+platform)
   const totals={views,likes,comments,shares}
   model[key][platform]=platform==='yt'?{...rest,name,totals,views:channelViews,videos:posts,recent}
    :platform==='ig'?{...rest,posts,likes,comments}
    :{...rest,totals,recent:recent.map(row=>({...row,pending:row.views==null,url:'https://www.tiktok.com/@'+handle+'/video/'+row.id}))}
  }
 }
 audience=model
 channelView()
 for(const img of document.querySelectorAll('[data-art]')){
  if(art[img.dataset.art])img.src='data:image/jpeg;base64,'+art[img.dataset.art]
 }
 $('asof').textContent=(offline?'Offline · ':old(reading.updated)?'Saved · ':'Auto-refresh on · ')+stamp(reading.updated)+' Cairo'
 $('asof').classList.toggle('old',offline||old(reading.updated))
}
setInterval(()=>{if(!document.hidden&&reading)ageLabels()},10000)
async function loadArt(key,id){
 try{
  const res=await fetch('./art.json',{cache:'force-cache'})
  const data=await decrypt(await res.json(),key,true)
  if(id===session&&activeKey===key){
   art=data.art
   render()
  }
 }catch{}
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
async function refresh(key=activeKey,save=false){
 if(!key||busy)return
 const id=session
 busy=true
 $('refresh').disabled=$('open').disabled=true
 $('error').textContent=''
 $('notice').textContent=''
 let envelope,cached=false
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000)
 try{
  try{
   envelope=await latest(controller.signal)
  }catch{
   cached=true
   try{envelope=JSON.parse(localStorage.getItem('studio-phone-encrypted'))}catch{}
   if(!envelope)throw Error('offline')
  }
  let next=await decrypt(envelope,key)
  if(!cached&&!reading)try{
   const stored=JSON.parse(localStorage.getItem('studio-phone-encrypted'))
   if(stored){
    const before=await decrypt(stored,key)
    if(Date.parse(before.updated)>Date.parse(next.updated)){next=before;cached=true}
   }
  }catch{}
  if(id!==session)return
  if(!reading||Date.parse(next.updated)>=Date.parse(reading.updated)){
   reading=next
   if(!cached)try{localStorage.setItem('studio-phone-encrypted',JSON.stringify(envelope))}catch{}
  }
  activeKey=key
  offline=cached
  $('gate').hidden=true
  $('studio').hidden=false
  $('pass').value=''
  if(save)try{await store('save',key);if(id===session)localStorage.removeItem('studio-phone-locked')}catch{$('notice').textContent='Unlocked for this session only.'}
  if(id===session){render();if(!Object.keys(art).length)loadArt(key,id)}
 }catch(err){
  if(id!==session)return
  if(reading){
   offline=true
   render()
   $('notice').textContent='Refresh failed. Showing the last verified readings.'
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
$('lock').onclick=async()=>{
 session++
 try{localStorage.setItem('studio-phone-locked','1');localStorage.removeItem('studio-phone-encrypted')}catch{}
 activeKey=reading=null
 audience={}
 art={}
 for(const el of ['channels','instagram','sharedTT','notice','asof'])$(el).replaceChildren()
 $('studio').hidden=true
 $('gate').hidden=false
 $('pass').value=''
 try{await store('delete')}catch{$('error').textContent='Clear this site’s saved data to forget the code.'}
}
$('refresh').onclick=()=>refresh()
window.addEventListener('online',()=>refresh())
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()})
setInterval(()=>{if(!document.hidden)refresh()},120000)
if('serviceWorker' in navigator)navigator.serviceWorker.register('./sw.js').catch(()=>{})
store('read').then(key=>key&&!localStorage.getItem('studio-phone-locked')&&refresh(key)).catch(()=>{})
