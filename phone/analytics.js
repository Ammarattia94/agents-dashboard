'use strict'
const names={}
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const fmt=(v,opts)=>new Date(v).toLocaleString('en-GB',{timeZone:'Africa/Cairo',...opts})
const time=v=>v?fmt(v,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'Unavailable'
const figure=n=>n==null?'—':Number(n).toLocaleString('en-US')
const age=v=>{let n=Math.max(0,Math.floor((Date.now()-Date.parse(v))/1000));return n>=86400?Math.floor(n/86400)+'d':n>=3600?Math.floor(n/3600)+'h '+Math.floor(n%3600/60)+'m':n<60?n+'s':Math.floor(n/60)+'m '+n%60+'s'}
function ageLabels(){
 for(const el of document.querySelectorAll('[data-age]')){
  el.textContent=age(el.dataset.age)+' ago'
  el.classList.toggle('late',Date.now()-Date.parse(el.dataset.age)>600000)
 }
}
function lists(rows,source){
 const posted=v=>Date.parse(v.published||v.at)||0
 const recent=[...rows].sort((a,b)=>posted(b)-posted(a))
 const best=recent.filter(x=>x.views!=null).sort((a,b)=>Number(b.views)-Number(a.views)||posted(b)-posted(a))
 function row(x){
  const href=source==='YouTube'?'https://youtu.be/'+encodeURIComponent(x.id):/^https:\/\/(www\.)?(instagram|tiktok)\.com\//.test(x.url||'')?x.url:''
  const tag=href?'a':'div'
  return `<${tag} class="videoItem" ${href?'href="'+esc(href)+'" target="_blank" rel="noopener"':''} title="${esc(x.title)} · ${time(x.published||x.at)}"><span dir="auto">${esc(x.title||source)}</span><small><b>${x.pending?'Awaiting count':x.views==null?'Views unavailable':figure(x.views)+' views'}</b> ${posted(x)?fmt(posted(x),{day:'numeric',month:'short'}):''}</small></${tag}>`
 }
 const live=recent[0]?.publicAt;const group=(title,arr)=>'<section><h3>'+title+(title==='Latest'&&live?' <time class="tick" data-age="'+live+'"></time>':'')+'</h3>'+arr.slice(0,3).map(row).join('')+(arr.length>3?'<details><summary>More</summary>'+arr.slice(3).map(row).join('')+'</details>':'')+'</section>'
 return recent.length?'<div class="rankings" aria-label="'+source+'">'+group('Latest',recent)+(best.length?group('Most viewed',best):source==='Instagram'?group('Most liked',recent.filter(r=>r.likes!=null).sort((a,b)=>b.likes-a.likes)):'')+'</div>':''
}
function ytSummary(data){
 const known=v=>Number.isSafeInteger(v)&&v>=0
 const valid=v=>known(v)?v:null
 const rows=Object.entries(data.accounts.yt).map(([key,id])=>{
  const y=data[key]?.yt||{}, videos=y.recent||[],totals=y.totals||{}
  const complete=y.complete===true&&videos.length===y.videos
  const views=complete?valid(totals.views):null,likes=complete?valid(totals.likes):null
  return {key,label:(key==='mmi'&&y.name)||names[key]||y.name||key,complete,views,likes,rate:views>0&&likes!==null?100*likes/views:null,
   comments:complete?valid(totals.comments):null,subs:valid(y.subscribers),channel:valid(y.views),count:valid(y.videos),
   saved:data.gaps?.includes(key+'-yt')||!y.updated||Date.now()-Date.parse(y.updated)>1800000,videos}
 })
 const sum=field=>rows.length&&rows.every(r=>known(r[field]))?rows.reduce((n,r)=>n+r[field],0):null
 const views=sum('views'),likes=sum('likes'),comments=sum('comments'),channel=sum('channel'),subs=sum('subs'),count=sum('count')
 const rate=views>0&&likes!==null?likes*100/views:null
 const best=views>0?rows.flatMap(r=>r.videos.filter(v=>known(v.views)&&v.views>0&&v.id).map(v=>({...v,channel:r.label}))).sort((a,b)=>b.views-a.views)[0]:null
 return {rows,views,likes,comments,subs,count,rate,channel,best,avg:views!==null&&count?Math.round(views/count):null}
}
let ytMeasure='views',ytExpanded=false
function ytOverview(){
 const root=$('ytOverview')
 if(!root)return
 const x=ytSummary(audience), n=x.rows.length
 const pct=v=>v==null?'—':v>0&&v<.01?'<0.01%':v.toFixed(2)+'%'
 const metric=(label,v)=>'<div><dt>'+label+'</dt><dd>'+esc(v)+'</dd></div>'
 const incomplete=x.rows.filter(r=>!r.complete).length
 const saved=x.rows.filter(r=>r.saved).length
 const caution=[incomplete?incomplete+' incomplete channel '+(incomplete===1?'list':'lists'):'',saved===n?'Saved YouTube totals · Waiting for fresh data':saved?saved+' of '+n+' channels showing saved totals':''].filter(Boolean).join(' · ')
 const lead=x.best?'<div class="ovLead"><span>Most viewed · '+esc(x.best.channel)+'</span><a dir="auto" target="_blank" rel="noopener" href="https://youtu.be/'+encodeURIComponent(x.best.id)+'">'+esc(x.best.title||'Open video')+'</a><b>'+figure(x.best.views)+' views</b></div>':''
 const focus=root.contains(document.activeElement)?document.activeElement.dataset.measure:null
 root.innerHTML=`<div class="ovTotals"><div class="ovHead"><h3>All channels</h3><span class="ovTag">${n} channels · ${figure(x.count)} public videos</span></div>
 <dl class="ovTiles">${metric('Video views',figure(x.views))+metric('Likes',figure(x.likes))+metric('Subscribers',figure(x.subs))+metric('Avg. views',figure(x.avg))+metric('Like rate',pct(x.rate))+metric('Comments',figure(x.comments))}</dl></div>
 <button type="button" class="ovMore" aria-controls="ytCompare ytInsights" aria-expanded="${ytExpanded}">${ytExpanded?'Hide comparison':'Compare channels'}</button>
 <div class="ovBreakdown" id="ytCompare"><div class="ovHead"><h3>By channel</h3><div class="ovSwitch" role="group" aria-label="Compare channels by"><button type="button" data-measure="views">Views</button><button type="button" data-measure="likes">Likes</button><button type="button" data-measure="rate">Like rate</button></div></div><div class="ovRows"></div></div>
 <div class="ovSummary" id="ytInsights">${lead}<span class="ovNote">Channel views · ${figure(x.channel)}</span>${caution?'<span class="ovCaution">'+esc(caution)+'</span>':''}</div>`
 const more=root.querySelector('.ovMore')
 more.onclick=()=>{
  ytExpanded=!ytExpanded
  more.setAttribute('aria-expanded',String(ytExpanded))
  more.textContent=ytExpanded?'Hide comparison':'Compare channels'
 }
 function rank(){
  const list=x.rows.slice().sort((a,b)=>(b[ytMeasure]??-1)-(a[ytMeasure]??-1))
  const max=list[0]?.[ytMeasure]||1
  root.querySelectorAll('[data-measure]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.measure===ytMeasure)))
  const pane=root.querySelector('.ovRows')
  pane.setAttribute('aria-label',({views:'Views on public videos',likes:'Likes on public videos',rate:'Likes divided by public video views'})[ytMeasure])
  pane.innerHTML=list.map(r=>{
   const value=r[ytMeasure],w=value==null?0:100*value/max
   return `<a class="ovRow ${esc(r.key)}" href="#yt-card-${esc(r.key)}"><span>${esc(r.label)}</span><svg viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true"><rect width="${w}" height="8" rx="2"/></svg><strong>${ytMeasure==='rate'?esc(pct(value)):figure(value)}</strong></a>`
  }).join('')
 }
 root.querySelectorAll('[data-measure]').forEach(button=>button.onclick=()=>{ytMeasure=button.dataset.measure;rank()})
 rank()
 if(focus)root.querySelector('[aria-pressed=true]').focus({preventScroll:true})
}
function channelView(){
 ytOverview()
 const expanded=[...document.querySelectorAll('.studioColumns details')].map(d=>d.open)
 const tile=(name,value)=>'<div><b>'+figure(value)+'</b><small>'+name+'</small></div>'
 const when=(k,s,v)=>'<small class="fresh">'+(v&&audience.gaps?.includes(k+'-'+s)?'Saved · ':'')+(v?'<time title="'+time(v)+' Cairo" data-age="'+esc(v)+'"></time>':'Unavailable')+'</small>'
 const {yt,ig,tt}=audience.accounts
 $('channels').innerHTML=Object.entries(yt).map(([k,id])=>{
  const y=audience[k]?.yt||{},v=y.recent||[],n=v.length,total=y.totals||{},inventory=y.inventory
  const report=y.report,reported=y.views
  const average=n&&total.views!=null?Math.round(total.views/n):null
  const note=y.complete?(n?'All '+n+' public videos':'No public videos'):(n?'Sample of '+n+' public videos':'Public video data unavailable')
  const differs=y.complete&&reported!=null&&total.views!=null&&reported!==total.views
  const channelTime=y.channelUpdated&&y.channelUpdated!==y.updated?' · Channel counter as of '+time(y.channelUpdated)+' Cairo':''
  const counter=differs?'<span class="counterDiff"> · YouTube totals can update later</span>':''
  const label=esc((k==='mmi' && y.name)||names[k]||y.name||k)
  const inv=inventory?'<div class="inv">'+figure(inventory.scheduled)+' scheduled · '+figure(inventory.private)+' private · '+figure(inventory.unlisted)+' unlisted'+(inventory.next?' · Next '+time(inventory.next)+' Cairo':'')+'</div>':''
  const delta=report?.subscribersGained!=null&&report?.subscribersLost!=null?report.subscribersGained-report.subscribersLost:null
  return `<article class="aud ${k}" id="yt-card-${esc(k)}"><img class="channelArt" data-art="${k}-banner.jpg" alt="${label}">
   <div class="channelName"><strong>${label}</strong>${when(k,'yt',y.updated)}</div>
   <div class="numbers primary">${tile('Channel views',reported)+tile('Views',total.views)}</div>
   <div class="numbers counts">${tile('Subscribers',y.subscribers)+tile('Public videos',y.videos)}</div>
   <div class="numbers">${tile('Avg. views',average)+tile('Likes',total.likes)+tile('Comments',total.comments)}</div>
   <div class="subhead counter">${note}${counter}${esc(channelTime)}</div>${inv}
   ${lists(v,'YouTube')}
   ${report?'<div class="subhead">Last 28 days · '+time(y.reportUpdated||y.updated)+'</div><div class="numbers">'+tile('Minutes watched',report.estimatedMinutesWatched)+tile('Avg. seconds',report.averageViewDuration)+tile('Net subscribers',delta)+'</div>':''}
   <div class="source"><a target="_blank" rel="noopener" href="https://studio.youtube.com/channel/${id}/analytics"><i class="redplay">▶</i> YouTube Studio ↗</a><a target="_blank" rel="noopener" href="https://www.youtube.com/channel/${id}">Channel ↗</a></div>
  </article>`
 }).join('')
 $('instagram').innerHTML='<table aria-label="Instagram profiles"><thead><tr><th>Account</th><th>Followers</th><th>Posts</th><th>Likes</th><th>Comments</th></tr></thead><tbody>'+Object.entries(ig).map(([k,handle])=>{
  const p=audience[k]?.ig||{},img=k==='mmi'?channelBase+'/mmi-instagram.png':'/'+k+'-instagram.jpg'
  const sample=field=>'<td>'+figure(p[field])+'<small>'+(p[field+'N']!=null?figure(p[field+'N'])+' posts':'')+'</small></td>'
  return `<tr class="${k}"><th><div class="igName"><img data-art="${img.split('/').pop()}" alt=""><div><a href="https://www.instagram.com/${handle}/" target="_blank" rel="noopener">@${handle}</a>${when(k,'ig',p.updated)}${p.statsUpdated&&p.statsUpdated!==p.updated?'<small>Engagement · '+time(p.statsUpdated)+'</small>':''}</div></div></th><td>${figure(p.followers)}</td><td>${figure(p.posts)}</td>${sample('likes')}${sample('comments')}</tr>`
 }).join('')+'</tbody></table><p class="smallNote">Followers and posts come from Meta. Likes and comments cover up to 25 recent posts per account.</p>'
 $('sharedTT').innerHTML=Object.entries(tt).map(([k,handle])=>{
  const p=audience[k]?.tt||{},posts=p.recent||[],t=p.totals||{}
  const caption=k==='both'?'Hakam + Toons':'Masri Made It'
  const oldest=p.statsUpdated?' · Oldest reading '+time(p.statsUpdated):''
  return `<article class="aud tt ${k}"><div class="channelName"><a href="https://www.tiktok.com/@${handle}" target="_blank" rel="noopener">${caption} · @${handle} ↗</a>${when(k,'tt',p.updated)}</div>
  <div class="numbers">${tile('Followers',p.followers)+tile('Profile likes',p.hearts)}</div>
  ${posts.length?'<div class="subhead">'+posts.length+' tracked videos'+oldest+'</div><div class="numbers engagement">'+['views','likes','comments','shares'].map(key=>tile(key[0].toUpperCase()+key.slice(1),t[key])).join('')+'</div>'+lists(posts,'TikTok'):'<div class="subhead">No public video readings yet</div>'}
  </article>`
 }).join('')
 document.querySelectorAll('.studioColumns details').forEach((d,i)=>d.open=!!expanded[i])
 ageLabels()
}
