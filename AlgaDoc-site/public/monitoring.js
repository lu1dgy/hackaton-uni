'use strict';
// The demo clock drives fictional alerts only. Measurements and forecasts use UTC
// from their sources and never acquire a risk category based on the NDCI value.
const monitor=(()=>{
 const state=streams.state;
 // Fade the scroll edge only when there is more to read. Leave the final control fully visible.
 const side=document.getElementById('detail');
 const edge=()=>side.toggleAttribute('data-more',side.scrollHeight-side.scrollTop>side.clientHeight+2);
 const resize=new ResizeObserver(edge);
 for(const item of [side,...side.children])resize.observe(item);
 side.addEventListener('scroll',edge,{passive:true});
 const kinds={
   routine:{label:'Routine',number:1,ink:'#7ad7aa',shape:'<circle cx="12" cy="12" r="8"/><path d="m8.5 12 2.4 2.4 4.8-5"/>'},
   watch:{label:'Watch',number:2,ink:'#f2bc6f',shape:'<path d="m12 2 10 10-10 10L2 12Z M12 8v5m0 3v.1"/>'},
   priority:{label:'Priority',number:3,ink:'#ff806c',shape:'<path d="M12 3 1.7 20h20.6Z M12 9v4m0 3v.1"/>'},
   unknown:{label:'Unknown',number:0,ink:'#b8c8d0',shape:'<circle cx="12" cy="12" r="8.2" stroke-dasharray="3 3"/><path d="M9 12h6"/>'}
 };
 const glyph=k=>'<svg aria-hidden="true" viewBox="0 0 24 24">'+kinds[k].shape+'</svg>';
 const arrow='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 12h16m-6-6 6 6-6 6"/></svg>';
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const num=(v,n=1,unit='')=>Number.isFinite(v)?v.toFixed(n).replace('-','−')+unit:'—';
 const day=iso=>iso?new Date(iso).toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'}):'—';
 const stamp=iso=>iso?day(iso)+' '+iso.slice(0,4)+' · '+iso.slice(11,16):'—';
 const time=i=>['08:00','09:00','10:00'][i];
 const date=i=>'2026-12-27T'+time(i)+':00Z';
 const demo={
    kinneret:['routine','watch','unknown'],
    geneva:['routine','routine','routine'],
    garda:['watch','priority','priority'],
    tahoe:['unknown','unknown','routine'],
    baikal:['routine','routine','watch']
 };
 let clock=1,view='overview',mine=false,selectedDate=null,hour=0,toastTimer;
 let followedPins=[],pendingOpen=null,preview=[];
 function displayRisk(s){
   const live=streams.currentRisk(s);
   return live&&live.status!=='unknown'?live:streams.get(s).archiveRisk||live;
 }
 const simulated=s=>state.demo&&!s.custom&&!!demo[s.id];
 function assessment(s,i=clock){
   if(!simulated(s)){
     const r=streams.get(s),sample=r.water?.observations[0];
     const risk=displayRisk(s);
     if(risk){
       const action={monitor:'Continue routine checks.',review_observation:'Review the latest images.',priority_review:'Prioritize a field check.',refresh_data:'Check again after the next satellite pass.'};
       return {status:risk.status,reason:risk.summary||risk.reasons[0],action:action[risk.action_id]||'Review the observations.',
         live:risk.mode==='live',archived:risk.mode==='archive',asOf:risk.as_of,validUntil:risk.status==='unknown'?null:risk.valid_until,recheckAt:risk.recheck_at,
         reasons:risk.reasons,limitation:risk.limitation,quality:risk.data_quality,weatherMode:risk.weather_mode};
     }
     const busy=r.busy.water||r.busy.risk||r.busy.weather;
     const reason=!navigator.onLine?'Offline.':r.failed.water?streams.waterNote(s):
       r.busy.water?'Looking for clear Sentinel-2 images…':busy?'':
       r.failed.risk?'Could not verify the assessment.':sample?'':'No current satellite sample.';
     const action=busy||!streams.service?'':r.failed.water||r.failed.risk?'Refresh the water observations to retry.':'';
     return {status:'unknown',reason,action,busy,asOf:null};
   }
   const status=demo[s.id][i],at=['07:00','08:00','09:00'][i];
   const [reason,action]={
     routine:['No surface change reported at '+at+' UTC.','Continue regular monitoring.'],
     watch:['Surface change reported at '+at+' UTC.','Compare the latest water observations.'],
     priority:['A second report flags the southern basin.','Check the hatched area first.'],
     unknown:['No recent water observation.','Check again after the next satellite pass.']
   }[status];
   return {status,reason,action,asOf:date(i)};
 }
 const label=(s,a)=>simulated(s)||a.live||a.archived?kinds[a.status].label:a.busy?'Checking…':'Unassessed';
 function toast(message){
   clearTimeout(toastTimer);
   $('toast').textContent=message;$('toast').hidden=false;
   toastTimer=setTimeout(()=>$('toast').hidden=true,3400);
 }
 function closeMenus(){
   const open=!$('inbox').hidden;
   $('inbox').hidden=true;
   $('bell').setAttribute('aria-expanded',false);
   return open;
 }
 function setMode(demoOn,i=clock){
   fieldTools.close();state.demo=false;closeMenus();setTime(i);streams.poll();
 }
 function setTime(i,announce=false){
   const previous=clock;
   clock=i;
   const mode=state.demo?'Demo':!streams.service?'Archive':streams.riskEnabled?'Live':'Observations';
   $('mode').querySelector('span').textContent=mode==='Observations'?'Samples':mode;
   $('mode').title={Demo:'Simulated alerts',Archive:'Saved observations and forecasts',Live:'Live monitoring. Saved readings are marked Archive.',Observations:'Observations only. Assessments unavailable.'}[mode];
   $('mode').classList.toggle('live',mode==='Live');
   $('times').querySelectorAll('button').forEach((b,k)=>b.setAttribute('aria-pressed',k===i));
   if(chosen){
     showStatus=true;
     display();updateStatus();
   }
   index();inbox();wake();
   if(fieldTools.active==='timeline')timeline.clockChanged();
   if(announce&&clock>previous&&state.demo){
     const alerts=events().filter(e=>e.i>previous&&streams.isFollowing(e.site)&&!state.read.includes(e.id));
     if(alerts.length){
       const e=alerts[0];
       toast(e.site.name+' · '+kinds[e.status].label+' · Demo'+(alerts.length>1?' +'+(alerts.length-1):''));
     }
   }
 }
 function ordered(){
   const weight=s=>kinds[assessment(s).status].number;
   return state.following.map(streams.origin).sort((a,b)=>weight(b)-weight(a)||a.name.localeCompare(b.name));
 }
 function badge(s){
   const a=assessment(s);
   if(simulated(s)||a.live||a.archived)return '<span class="badge" data-state="'+a.status+'">'+glyph(a.status)+kinds[a.status].label+(a.archived&&window.AlgaDocHosted?' · '+day(a.asOf):'')+'</span>';
   const date=streams.samples(s)[0]?.observed_at;
   if(!date)return '<span class="badge plain">No sample</span>';
   const title='Last sample · '+esc(stamp(date))+' UTC';
   return '<time class="badge plain" datetime="'+esc(date)+'" title="'+title+'" aria-label="'+title+'">'+day(date)+'</time>';
 }
 function colourPin(pin,s,a){
   const status=label(s,a)+(a.archived?' · '+day(a.asOf):'');
   pin.dataset.state=a.status;
   pin.style.setProperty('--tone',kinds[a.status].ink);
   pin.setAttribute('aria-description',status);
   pin.title=s.name+' · '+status+(simulated(s)?' · Simulation':'');
 }
 function index(){
   const marked=new Map(state.marks.map(m=>[streams.reservoir(m.site),m.site]));
   for(const s of state.following)marked.delete(streams.reservoir(s));
   const count=state.following.length+marked.size;
   $('count').textContent=count;$('count').hidden=!count;
   $('explore').setAttribute('aria-pressed',!mine);$('mine').setAttribute('aria-pressed',mine);
   $('following').hidden=!mine;$('list').hidden=mine||!!$('query').value.trim();
   $('matches').hidden=mine||!$('query').value.trim();
   // A dated archive may fill a gap on the map, never a live notification.
   const eligible=new Map();
   for(const s of exploreSites){
     const r=streams.get(s),risk=displayRisk(s);
     const water=risk?.mode==='archive'?r.archiveWater:r.water;
     if(!risk||risk.status==='unknown'||water?.mode!==risk.mode)continue;
     if(water.observations.some(o=>Number.isFinite(o.value)&&Date.parse(o.observed_at)<=Date.parse(risk.as_of)))
       eligible.set(s,kinds[risk.status].number);
   }
   // Give alerts a slot first, retaining the order of the visible rows.
   const featured=['kinneret','baikal','malawi','tahoe','titicaca'];
   const weight=s=>featured.includes(s.id)?100-featured.indexOf(s.id):eligible.get(s);
   const ranked=[...eligible.keys()].sort((a,b)=>weight(b)-weight(a));
   const top=new Set(ranked.slice(0,5));
   preview=ranked.slice(0,5);
   const list=$('list'),note=$('exploreNote');
   const archived=preview.filter(s=>displayRisk(s)?.mode==='archive');
   const archiveDate=archived.length&&displayRisk(archived[0]).as_of;
   note.hidden=preview.length>0&&!archiveDate;
   note.classList.toggle('archive-date',!!archiveDate);
   const message=archiveDate?(archived.length===preview.length?'Archived checks · '+day(archiveDate)+' '+archiveDate.slice(0,4):'Dated statuses are archived'):streams.checkingExplore?'Checking satellite observations…':'No current assessments. Search for a lake to see its records.';
   if(note.textContent!==message)note.textContent=message;
   $('compareBtn').hidden=mine?state.following.length<2:preview.length<2;
   $('compareBtn').title=mine?'Compare followed lakes':'Compare listed lakes';
   const saved=ordered();
   for(const s of exploreSites){
     const a=assessment(s);
     colourPin(s.pin,s,a);
     s.pin.classList.toggle('saved',streams.isFollowing(s));
     s.item.querySelector('.go,.badge')?.remove();s.item.insertAdjacentHTML('beforeend',badge(s));
     s.item.classList.toggle('saved',streams.isFollowing(s));
     if(!top.has(s))s.item.remove();
   }
   // Reuse the existing buttons so a background refresh keeps keyboard focus.
   let before=null;
   for(let i=preview.length-1;i>=0;i--){
     const el=preview[i].item;
     if(el.parentNode!==list||el.nextElementSibling!==before)list.insertBefore(el,before);
     before=el;
   }
   $('following').replaceChildren();
   for(const s of saved){
     const b=document.createElement('button');
     b.className='site';
     const image=s.item?.querySelector('.profile').outerHTML||'<svg viewBox="0 0 24 24"><path d="M12 22S5 15 5 10a7 7 0 0 1 14 0c0 5-7 12-7 12Z"/><circle cx="12" cy="10" r="2"/></svg>';
     b.innerHTML=image+'<span class="copy"><b>'+esc(stationUI.name(s))+'</b><small>'+esc(s.item?s.country:formatPoint(s.x,s.y,5))+'</small></span>'+badge(s);
     b.onclick=()=>visit(s);
     $('following').append(b);
   }
   for(const s of marked.values()){
     const b=document.createElement('button');
     b.className='site';
     b.innerHTML='<span class="copy"><b>'+esc(s.name)+'</b><small>Saved points &amp; zones</small></span>'+arrow;
     b.onclick=()=>visit(streams.origin(s),{marks:true});$('following').append(b);
   }
   if(!count){
     $('following').innerHTML='<div class="empty"><p>Follow a lake or save a point to see it here.</p><button>Explore lakes '+arrow+'</button></div>';
     $('following').querySelector('button').onclick=()=>browse(false);
   }
   for(const s of followedPins)s.pin.remove();
   followedPins=saved.filter(s=>!s.item).map((s,k)=>{
     const pin=document.createElement('button');
     pin.className='pin saved';pin.hidden=true;
     const a=assessment(s);
     colourPin(pin,s,a);
     pin.title+=' · '+formatPoint(s.x,s.y,4);
     pin.innerHTML='<i></i><span class="stem"></span><span class="flag"></span>';
     pin.querySelector('.flag').textContent=s.name;
     pin.onclick=()=>visit(s);pin.setAttribute('aria-label','Fly to '+s.name);
     $('pins').append(pin);
     return {pin,lat:s.y*rad,lon:s.x*rad,i:10+k,dx:24,dy:48};
   });
   wake();
 }
 function browse(saved,keepQuery=false){
   mine=saved;
   if(!keepQuery)clearSearch();
   index();$('index').scrollTop=0;
 }
 function visit(s,options={}){
   closeMenus();fieldTools.close();
   if($('comparison').open)$('comparison').close();
   const launch=()=>{
     pendingOpen={key:streams.key(s),...options};
     if(chosen&&streams.key(chosen)===pendingOpen.key){
       if(direction<0){after=null;direction=1}
       open(chosen);wake();
     }else if(s.item&&!s.previewFeature)focusLake(s);
     else selectPoint([s.x,s.y],null,true,s);
   };
   if(chosen&&(!s.item||s.previewFeature)&&streams.key(s)!==streams.key(chosen)){after=launch;leave(true)}
   else launch();
 }
 function followUI(){
   const enabled=streams.isFollowing(chosen);
   $('follow').hidden=!chosen.rings.length;
   $('follow').setAttribute('aria-pressed',enabled);
   $('follow').querySelector('span').textContent=enabled?'Following':'Follow';
   $('follow').title=enabled?'Stop following this point':'Save to My lakes and receive in-app updates';
 }
 function events(){
   const entries=(state.demo?[]:state.updates).map(e=>({...e,site:streams.origin(e.site)}));
   if(state.demo){
     for(let i=clock;i>=0;i--)for(const s of data){
       const status=demo[s.id][i];
       if(i?status===demo[s.id][i-1]:status==='routine'||status==='unknown')continue;
       entries.push({id:'demo/'+s.id+'/'+i,site:s,i,...assessment(s,i)});
     }
   }
   return entries;
 }
 // Old satellite messages did not store a separate arrival time.
 const eventDate=e=>e.asOf||e.sample?.observed_at;
 const eventTime=e=>Date.parse(eventDate(e));
 const unreadEvent=e=>!state.read.includes(e.id);
 function eventButton(e,grouped=false){
   const b=document.createElement('button'),real=!!e.sample,k=e.status||'unknown';
   b.className='event';b.dataset.state=k;b.dataset.eventId=e.id;
   b.classList.toggle('unread',unreadEvent(e));
   const desc=real?'New satellite sample':(e.previous&&kinds[e.previous]?kinds[e.previous].label+' → ':'')+kinds[k].label+(e.live?' · Model':' · Demo');
   const reason=real?'NDCI '+num(e.sample.value,5)+(e.asOf?' · Image '+stamp(e.sample.observed_at)+' UTC':''):e.reason;
   b.innerHTML='<span class="event-icon">'+(real?'<span class="square"></span>':glyph(k))+'</span><span>'+
     (grouped?'':'<b>'+esc(stationUI.name(e.site))+'</b>')+
     '<small>'+(unreadEvent(e)?'<span class="sr-only">Unread · </span>':'')+desc+' · '+esc(stamp(eventDate(e)))+' UTC</small>'+
     '<span>'+esc(reason)+'</span>'+(e.quality?'<small>Data quality · '+esc(e.quality.level)+'</small>':'')+'</span>';
   b.onclick=()=>{
     if(unreadEvent(e))state.read.push(e.id);
     streams.save();inbox();
     if(e.live&&state.demo)setMode(false);
     visit(e.site,real?{sample:e.sample}:{i:e.i});
   };
   return b;
 }
 function eventGroup(items){
   const group=document.createElement('details'),summary=document.createElement('summary');
   const latest=items.at(-1),newItems=items.filter(unreadEvent);
   const urgent=newItems.some(e=>e.status==='priority');
   const lastLabel=latest.sample?'Satellite sample':kinds[latest.status].label;
   group.className='event-group';
   group.dataset.firstId=items[0].id;
   group.dataset.state=urgent?'priority':latest.status||'unknown';
   summary.innerHTML='<b>'+esc(stationUI.name(latest.site))+'</b><small>Latest · '+lastLabel+' · '+
     esc(stamp(eventDate(latest)))+' UTC</small><span>'+items.length+' updates · 24 h</span>'+
     (newItems.length?'<strong>'+newItems.length+' unread'+(urgent?' · Priority':'')+'</strong>':'');
   group.append(summary);
   for(const item of [...items].reverse())group.append(eventButton(item,true));
   return group;
 }
 function inbox(){
   const list=events(),unread=list.filter(unreadEvent).length;
   // Storage is newest first. Keep delivery order for events sharing a timestamp.
   const cards=AlgaDocAlertGroups.group(list.reverse(),e=>state.demo?e.id:streams.key(e.site),eventTime);
   cards.sort((a,b)=>eventTime(b.items.at(-1))-eventTime(a.items.at(-1)));
   $('bell').querySelector('i').hidden=!unread;
   $('bell').setAttribute('aria-label','Notifications, '+unread+' unread');
   $('dismissAll').hidden=!unread;
   const messages=$('messages');
   const opened=new Set([...messages.querySelectorAll('details[open]')].map(d=>d.dataset.firstId));
   const focus=document.activeElement;
   messages.replaceChildren();
   for(const {items} of cards){
     const node=items.length===1?eventButton(items[0]):eventGroup(items);
     if(opened.has(items[0].id))node.open=true;
     messages.append(node);
   }
   // Incoming updates should not remove the operator's keyboard focus.
   if(focus?.dataset.eventId){
     const row=[...messages.querySelectorAll('button')].find(b=>b.dataset.eventId===focus.dataset.eventId);
     if(row?.closest('details'))row.closest('details').open=true;
     row?.focus({preventScroll:true});
   }else if(focus?.parentElement?.dataset.firstId){
     [...messages.querySelectorAll('details')].find(d=>d.dataset.firstId===focus.parentElement.dataset.firstId)?.querySelector('summary').focus({preventScroll:true});
   }
   if(!list.length)$('messages').innerHTML='<p class="empty">'+(state.following.length?'No alerts yet.':'Follow a point to receive alerts.')+'</p>';
   return cards;
 }
 function notify(incoming){
   const cards=inbox();
   if(state.demo)return;
   const updates=[].concat(incoming),ids=new Set(updates.map(e=>e.id));
   // A delayed message can predate an already announced card.
   const first=new Set(cards.filter(c=>c.items.every(e=>ids.has(e.id))).map(c=>c.items[0].id));
   // A new Priority assessment always breaks through, even during an open window.
   const fresh=updates.filter(e=>first.has(e.id)||e.status==='priority');
   const e=fresh.find(e=>e.status==='priority')||fresh[0];
   if(e)toast(stationUI.name(e.site)+' · '+(e.live?kinds[e.status].label+' · Model':'New satellite sample')+
     (fresh.length>1?' +'+(fresh.length-1):''));
 }
 function compare(){
   const sites=mine?ordered():preview;
   if(sites.length<2){$('comparison').close();return}
   const root=$('compareBody');
   const depthNote=sites.some(s=>s.depth>0&&s.volumeSource===3)?' ≈ marks depths based on estimated volumes.':'';
   root.innerHTML=(state.demo?'<p>Demo alerts · 27 Dec 2026 · '+time(clock)+' UTC</p>':'')+
     '<div class="table-wrap"><table><thead><tr><th>'+(mine?'My lakes':'Lake')+'</th><th>'+(state.demo?'Demo status':'Status')+'</th><th>Sample · UTC</th><th>NDCI</th><th>Mean depth</th></tr></thead><tbody></tbody></table></div>'+
     '<p class="note">NDCI covers 100 × 100 m at each point. Sample times are in UTC.'+depthNote+'</p>';
   for(const s of sites){
     const a=assessment(s),v=streams.samples(s)[0],tr=document.createElement('tr');
     tr.innerHTML='<td><button>'+esc(stationUI.name(s))+arrow+'</button></td><td data-state="'+a.status+'">'+label(s,a)+'</td><td>'+esc(stamp(v?.observed_at))+'</td><td>'+num(v?.value,5)+'</td><td>'+(s.depth>0?(s.volumeSource===3?'≈ ':'')+num(s.depth,1,' m'):'—')+'</td>';
     tr.querySelector('button').onclick=()=>visit(s);root.querySelector('tbody').append(tr);
   }
   if(!$('comparison').open)$('comparison').showModal();
 }
 const row=(title,value)=>'<div class="measure"><span>'+title+'</span><b>'+value+'</b></div>';
 function sourceBar(type,provider,block){
   const r=streams.get(chosen);
   const sub=r.busy[type]?(block?.mode==='archive'?'Archive · Updating':'Updating…'):r.failed[type]?(block?'Archive':'Update failed'):block?.mode==='live'&&streams.service?(block.source_status==='degraded'?'Partial':'Updated'):block?'Archive':'Unavailable';
   return '<div class="sourcebar row"><strong>'+provider+'</strong><span class="mono">'+sub+'</span></div>';
 }
 function refreshNote(type,block){
   const r=streams.get(chosen);
   const received=block?.available_at?'Retrieved '+stamp(block.available_at)+' UTC':'';
   const issued=block?.issued_at?'Issued '+esc(stamp(block.issued_at))+' UTC<br>':'';
   if(!received&&!issued&&!streams.service)return '';
   return '<div class="refresh row"><span>'+issued+esc(received)+'</span>'+(streams.service?'<button data-refresh="'+type+'" '+(r.busy[type]?'disabled':'')+'>Refresh</button>':'')+'</div>';
 }
 function overview(){
   const s=chosen,r=streams.get(s),a=assessment(s),sim=simulated(s);
   const archived=r.weather?.mode==='archive'||r.failed.weather||!streams.service;
   const old=archived&&Date.now()-Date.parse(r.weather?.available_at)>6*3600000;
   const first=old?null:r.weather?.forecast?.find(o=>Date.parse(o.for_time)>Date.now()),latest=r.water?.observations[0];
   AlgaDocAlgae.show(s);
   $('status').innerHTML=glyph(a.status)+label(s,a);$('status').dataset.state=a.status;
   $('statusMode').textContent=sim?'Simulation':a.archived?'Archive · '+day(a.asOf):a.live?'Model':'';
   $('reason').textContent=a.reason;
   $('advice').textContent=!s.rings.length?'No mapped lake here. Lake alerts are off.':a.action;
   $('openOutlook').hidden=!s.rings.length;
   $('coastHere').hidden=location.protocol==='file:'||!!s.rings.length||Math.abs(s.y)>85;
   const reason=$('reason');
   reason.hidden=!a.reason;
   // Keep raw optical indices behind the local quality disclosure for live readings.
   if(!a.live&&!a.archived)$('advice').before(reason);
   $('advice').hidden=!$('advice').textContent;
   const details=$('evidence'),q=a.quality;
   details.hidden=!a.live&&!a.archived;
   if(a.live||a.archived){
     const summary=q?'Data quality · '+q.level:'Assessment details';
     const fields={air_temp_c:'temperature',wind_m_s:'wind',precip_mm:'precipitation',shortwave_w_m2:'solar radiation'};
     const missing=(q?.missing_fields||[]).map(k=>fields[k]||k).join(', ');
     const images=q?q.water_observations+' usable '+(q.water_observations===1?'image':'images')+
       (Number.isFinite(q.latest_usable_age_hours)?' · latest '+num(q.latest_usable_age_hours,1)+(a.archived?' h before assessment':' h ago'):''):'';
     const coverage=q?'Weather coverage '+num(q.weather_coverage,0)+'%'+(missing?' · gaps in '+missing:''):'';
     const period=a.validUntil?'Valid until '+stamp(a.validUntil):'Next check '+stamp(a.recheckAt);
     const extra=a.reasons.filter(reason=>reason!==a.reason).join(' ');
     details.innerHTML='<strong>'+esc(summary)+'</strong>'+
       (q?'<p>'+esc(images)+'<br>'+esc(coverage)+'</p>':'')+
       (extra?'<p>'+esc(extra)+'</p>':'')+'<p>'+esc(a.limitation)+'</p><p>Assessed '+esc(stamp(a.asOf))+' UTC<br>'+esc(period)+' UTC</p>';
   }
   if(a.live||a.archived)details.prepend(reason);
   $('times').hidden=!sim;
   const brief=(tab,title,stat,sub)=>'<button class="summary" data-open="'+tab+'"><small>'+title+'</small><strong>'+esc(stat)+'</strong><small>'+esc(sub)+'</small></button>';
   const empty=kind=>r.busy[kind]?'Loading…':r.failed[kind]?'Unavailable':'No data';
   const sample=latest?day(latest.observed_at)+(!streams.service||r.water.mode==='live'&&!r.failed.water?'':' · Archive'):empty('water');
   const forecast=first?
     brief('weather','Air temp.',num(first.air_temp_c,1,'°C'),day(first.for_time)+' · '+first.for_time.slice(11,16))+
     brief('weather','Wind',num(first.wind_m_s,1,' m/s'),archived?'Archive':'Forecast'):
     r.weather?.forecast?.length?brief('weather','Weather','Archive',day(r.weather.available_at)):
     brief('weather','Weather','—',empty('weather'));
   $('quicklook').innerHTML=brief('water','NDCI',num(latest?.value,5),sample)+forecast;
 }
 function water(){
   const s=chosen,block=streams.get(s).water,items=streams.samples(s);
   const v=items.find(o=>o.observed_at===selectedDate)||block?.observations[0]||items[0];
   const older=v&&!block?.observations.some(x=>Date.parse(x.observed_at)===Date.parse(v.observed_at));
   const shown=older?{mode:'archive',available_at:v.available_at}:block;
   const heading=sourceBar('water','Sentinel-2',shown);
   const note=streams.waterNote(s);
   if(!v)return heading+'<p class="empty">'+esc(note||(s.rings.length===0?'No mapped lake at this point.':streams.get(s).busy.water?'Looking for clear Sentinel-2 images…':'No satellite samples for this point.'))+'</p>'+refreshNote('water',block);
   const source=/^https:\/\/earth-search\.aws\.element84\.com\//.test(v.source)?'<a href="'+esc(v.source)+'" target="_blank" rel="noopener">Scene ↗</a>':'';
   const dates=items.indexOf(v)>2?[...items.slice(0,2),v]:items.slice(0,3);
   return heading+(note?'<p class="note">'+esc(note)+'</p>':'')+'<div class="reading"><b>'+num(v.value,5)+'</b> NDCI '+source+'</div>'+
     '<div class="mono">'+esc(stamp(v.observed_at))+' UTC</div>'+
     (dates.length>1?'<div class="samples">'+dates.map(o=>'<button data-sample="'+esc(o.observed_at)+'" aria-pressed="'+(o.observed_at===v.observed_at)+'">'+day(o.observed_at)+'</button>').join('')+'</div>':'')+
     row('Usable pixels',num(v.valid_pixels,0)+' / '+num(v.total_pixels,0))+row('Sample area','100 × 100 m')+
     '<p class="note">NDCI is a satellite index for this point. It cannot confirm a bloom or toxin levels.</p>'+refreshNote('water',shown);
 }
 function weather(){
   const w=streams.get(chosen).weather,rows=w?.forecast||[];
   const archived=w?.mode==='archive'||streams.get(chosen).failed.weather||!streams.service;
   const complete=rows.filter(row=>['air_temp_c','wind_m_s','precip_mm','shortwave_w_m2'].every(k=>Number.isFinite(row[k]))).length;
   const heading=sourceBar('weather','Open-Meteo'+(rows.length?' · '+complete+'/24 h':''),w);
   const historical=archived&&(Date.now()-Date.parse(w?.available_at)>6*3600000||Date.parse(rows.at(-1)?.for_time)<=Date.now());
   const r=streams.get(chosen);
   if(!rows.length)return heading+'<p class="empty">'+(r.busy.weather?'Fetching the hourly forecast…':esc(r.problem.weather||'No forecast available.'))+'</p>'+refreshNote('weather',w);
   const note=historical?'This forecast is out of date.':
     r.failed.weather?r.problem.weather||'Forecast update failed.':
     archived&&w.checked&&streams.service?'Open-Meteo is unavailable.':
     complete<rows.length?'Some hours have missing values.':'';
   hour=Math.min(hour,rows.length-1);
   const temps=rows.map(r=>r.air_temp_c).filter(Number.isFinite),lo=Math.min(...temps),range=Math.max(1,Math.max(...temps)-lo);
   const xs=i=>4+292*i/Math.max(1,rows.length-1),ys=t=>57-48*(t-lo)/range;
   let path='',last=false;
   rows.forEach((r,i)=>{
     const valid=Number.isFinite(r.air_temp_c);
     if(valid)path+=(last?' L':' M')+xs(i)+' '+ys(r.air_temp_c);
     last=valid;
   });
   const graph='<div class="plot"><svg class="profile" aria-hidden="true" viewBox="0 0 300 66" preserveAspectRatio="none"><path d="M0 9H300 M0 33H300 M0 57H300" class="graticule"/><path d="'+path+'"/><line id="cursor" y1="2" y2="65"/><circle id="spot" r="3.5"/></svg><input type="range" id="forecastHour" min="0" max="'+(rows.length-1)+'" value="'+hour+'" aria-label="Forecast hour"></div>';
   const ticks=[...new Set([0,Math.floor(rows.length/2),rows.length-1])].map(i=>'<span>'+rows[i].for_time.slice(11,16)+'</span>').join('');
   const box=$('readings');
   box.innerHTML=heading+(note?'<p class="note">'+esc(note)+'</p>':'')+'<div class="reading"><b id="air"></b> Air temperature</div><div class="mono" id="valid"></div>'+graph+'<div class="row mono ticks">'+ticks+'</div><div id="values"></div>'+refreshNote('weather',w);
   const draw=()=>{
     const item=rows[hour],t=item.air_temp_c;
     $('air').textContent=num(t,1,'°C');$('valid').textContent=stamp(item.for_time)+' UTC';
     $('forecastHour').setAttribute('aria-valuetext',$('valid').textContent+' '+$('air').textContent);
     $('cursor').setAttribute('x1',xs(hour));$('cursor').setAttribute('x2',xs(hour));
     $('spot').style.display=Number.isFinite(t)?'':'none';$('spot').setAttribute('cx',xs(hour));$('spot').setAttribute('cy',Number.isFinite(t)?ys(t):0);
     $('values').innerHTML=row('Wind',num(item.wind_m_s,2,' m/s')+(Number.isFinite(item.wind_from_deg)?' from '+num(item.wind_from_deg,0,'°'):''))+row('Precipitation',num(item.precip_mm,1,' mm'))+row('Solar radiation',num(item.shortwave_w_m2,0,' W/m²'));
   };
   $('forecastHour').oninput=e=>{hour=Number(e.target.value);draw()};draw();
   return null;
 }
 function historyView(){
   const s=chosen,items=streams.samples(s);
   let out='';
   if(simulated(s)){
     out='<div class="mono history-title">Simulation · 27 Dec 2026 UTC</div>';
     for(const i of [0,1,2]){
       const a=assessment(s,i);
       out+='<button class="historical" data-time="'+i+'" aria-pressed="'+(i===clock)+'" data-state="'+a.status+'">'+glyph(a.status)+'<b>'+label(s,a)+'</b><small>'+time(i)+'</small></button>';
       if(i===clock)out+='<p class="note">'+a.reason+' '+a.action+'</p>';
     }
   }
   if(items.length)out+='<div class="mono history-title">Satellite samples · UTC · NDCI</div>';
   for(const o of items)out+='<button class="historical" data-sample="'+esc(o.observed_at)+'"><span>'+esc(stamp(o.observed_at))+'</span><small>'+num(o.value,5)+'</small>'+arrow+'</button>';
   if(streams.reservoir(s)==='kinneret')out='<button id="weatherArchive" class="timeline-link">Weather archive · Station A '+arrow+'</button>'+out;
   if(s.rings.length)out='<button class="timeline-link" data-tool="timeline">Timeline '+arrow+'</button>'+out;
   out='<button id="satelliteArchive" class="timeline-link" aria-haspopup="dialog">Sentinel-2 archive '+arrow+'</button>'+out;
   return out+(items.length?'':'<p class="note">No saved samples for this point.</p>');
 }
 function display(){
   const s=chosen;if(!s)return;
   const a=assessment(s),on=(simulated(s)||a.live||a.archived)&&view!=='water'&&view!=='weather';
   waterState=on?kinds[a.status].number:4;
   $('atlas').style.setProperty('--alert',kinds[a.status].ink);
   const showTag=s.rings.length>0&&view!=='water'&&view!=='weather';
   if(!showTag)$('tag').hidden=true;
   $('tag').textContent=label(s,a)+(simulated(s)?' · Demo':a.archived?' · '+day(a.asOf):'');$('tag').dataset.on=showTag?'yes':'no';
   $('signal').querySelector('span').textContent=on?'Lake status':'Shoreline';
   $('station').querySelector('span').textContent=stationUI.find(s)?.station.role==='intake'?'Intake':'Sample';
   $('station').title='Water observations at '+stationUI.name(s);
   $('station').setAttribute('aria-label',$('station').title);
   $('station').dataset.on=s.rings.length&&(streams.samples(s).length||view==='water')?'yes':'no';
   $('station').classList.toggle('active',view==='water');
   for(const btn of document.querySelectorAll('#views button'))btn.setAttribute('aria-pressed',btn.dataset.view===view);
   $('obs').hidden=view!=='overview';$('readings').hidden=view==='overview';
   $('detail').dataset.view=view;
   $('atlas').classList.toggle('readout',view!=='overview');
   followUI();stationUI.sync();
   if(view==='overview')overview();
   else {
     const html=view==='water'?water():view==='weather'?weather():historyView();
     if(html!==null)$('readings').innerHTML=html;
   }
   wake();
 }
 function changeView(name,stamp=null){
   fieldTools.close();
   if(name==='history')streams.history(chosen);
   view=name;selectedDate=stamp;
   display();$('detail').scrollTop=0;
 }
 function open(s){
   closeMenus();$('toast').hidden=true;
   streams.cancelOthers(s);
   if(!s){AlgaDocAlgae.show(null);pendingOpen=null;$('atlas').classList.remove('readout');return}
   const target=pendingOpen?.key===streams.key(s)?pendingOpen:null;
   pendingOpen=null;
   $('pointReadings').open=$('dimensions').open=false;
   showStatus=true;hour=0;
   view=target?.sample?'water':'overview';selectedDate=target?.sample?.observed_at||null;
   if(target?.sample&&!streams.samples(s).some(o=>o.observed_at===selectedDate))streams.get(s).past.push(target.sample);
   if(target?.i!=null){setTime(target.i);if(layer!==6)switchLayer(6)}
   streams.refresh(s);
   display();updateStatus();$('detail').scrollTop=0;
   if(target?.marks)fieldTools.open('saved');
 }
 function changed(s,type){
   fieldTools.changed(s,type==='snapshot'?'water':type);stationUI.changed(s);
   if(chosen&&streams.key(chosen)===streams.key(s)){
     if(view===type||!type||type==='risk'||type==='snapshot'||view==='overview'||view==='history'&&type==='water')display();
     else if(type==='water')$('station').dataset.on=streams.samples(s).length?'yes':'no';
   }
   if(type==='water'||type==='risk'||type==='snapshot'){
     if(mine||!state.demo)index();
     if($('comparison').open)compare();
   }
   wake();
 }
 async function init(rows){
   await streams.init(rows);
   $('query').addEventListener('input',()=>{if(mine)browse(false,true)});
   $('explore').onclick=()=>browse(false);$('mine').onclick=()=>browse(true);
   $('compareBtn').onclick=compare;$('closeCompare').onclick=()=>$('comparison').close();
   $('bell').onclick=()=>{
     if(closeMenus())return;
     inbox();$('inbox').hidden=false;$('bell').setAttribute('aria-expanded',true);
   };
   $('dismissAll').onclick=()=>{state.read=[...new Set([...state.read,...events().map(e=>e.id)])].slice(-150);streams.save();inbox()};
   document.addEventListener('pointerdown',e=>{
     if(!e.target.closest('.popover,#bell'))closeMenus();
   });
   document.addEventListener('keydown',e=>{
     if(e.key==='Escape'&&closeMenus())e.stopPropagation();
   });
   $('stationLink').onclick=()=>stationUI.open(chosen);
   $('follow').onclick=()=>{
     const before=state.updates[0],stored=streams.toggleFollow(chosen);
     if(chosen.i===-1)savedTerrain(chosen,streams.isFollowing(chosen)?'save':'delete');
     followUI();index();stationUI.sync();
     if(!state.demo&&stored&&before!==state.updates[0])return;
     toast(!stored?'Changes saved for this session only.':streams.isFollowing(chosen)?'Following '+chosen.name+' · My lakes':'Removed from My lakes');
   };
   $('downloadReport').onclick=()=>{
     const s=chosen,r=streams.get(s);
     const exportBlock=type=>!r[type]||streams.service&&!r.failed[type]?r[type]:{...r[type],mode:'archive'};
     const water=exportBlock('water'),weather=exportBlock('weather');
     window.exportLakeReport({name:s.name,country:s.country,lat:s.y,lon:s.x,lakeId:s.lakeId,weather,
       water:water&&{...water,observations:streams.samples(s)},assessment:assessment(s),
       station:stationUI.find(s),actions:stationUI.actions(s),simulation:simulated(s),depth:s.depth,volumeSource:s.volumeSource});
   };
   $('detail').addEventListener('click',e=>{
     const btn=e.target.closest('button');if(!btn)return;
     const {view:to,open,sample,time,refresh}=btn.dataset;
     if(btn.id==='weatherArchive')weatherHistory.open();
     if(btn.id==='satelliteArchive')satelliteHistory.open(chosen);
     if(to||open)changeView(to||open);
     if(sample)changeView('water',sample);
     if(time!=null)setTime(+time,true);
     if(refresh){streams.refresh(chosen,refresh,true);display()}
   });
   $('station').onclick=()=>changeView('water');
   $('tag').onclick=()=>changeView(view==='history'?'overview':'history');
   setTime(1);
 }
 function resync(){setTime(clock);fieldTools.restored()}
 return {init,open,setTime,setMode,changed,notify,changeView,simulated,assessment,toast,index,visit,resync,
   esc,stamp,time,num,kinds,label,get clock(){return clock},get view(){return view},
   get pins(){return followedPins},get onlySaved(){return mine}};
})();
