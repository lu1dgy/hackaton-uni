'use strict';
// The demo clock drives fictional alerts only. Measurements and forecasts use UTC
// from their sources and never acquire a risk category based on the NDCI value.
const monitor=(()=>{
 const state=streams.state;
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
 const stationCode=s=>stationUI.find(s)?.station.role==='intake'?'Intake':
   s.custom||s.i===-1?'Point':({kinneret:'K',geneva:'GE',garda:'GA',tahoe:'T',baikal:'B'}[s.id]||'P')+'-01';
 let clock=1,view='overview',mine=false,selectedDate=null,hour=0,toastTimer;
 let followedPins=[],pendingOpen=null;
 const simulated=s=>state.demo&&!s.custom&&!!demo[s.id];
 function assessment(s,i=clock){
   if(!simulated(s)){
     const r=streams.get(s),sample=r.water?.observations[0];
     const risk=streams.currentRisk(s);
     if(risk){
       const action={monitor:'Continue regular monitoring.',review_observation:'Review the satellite observations.',priority_review:'Prioritize a field check.',refresh_data:'Check again after the next satellite pass.'};
       return {status:risk.status,reason:risk.summary||risk.reasons[0],action:action[risk.action_id]||'Review the observations.',
         live:true,asOf:risk.as_of,validUntil:risk.status==='unknown'?null:risk.valid_until,recheckAt:risk.recheck_at,
         reasons:risk.reasons,limitation:risk.limitation,quality:risk.data_quality,weatherMode:risk.weather_mode};
     }
     const busy=r.busy.water||r.busy.risk||r.busy.weather;
     const reason=!navigator.onLine?'Offline. Showing saved observations.':r.failed.water?streams.waterNote(s):
       r.busy.water?'Checking Sentinel-2 for a clear water sample.':busy?'Checking the latest observations.':
       r.failed.risk?'The assessment could not be verified.':sample?'A saved satellite sample is available.':'No current satellite observation.';
     const action=busy?'The assessment will appear here.':!streams.service?(location.protocol==='file:'?'Open AlgaDoc.command for live monitoring.':'Reconnect for updates.'):
       s.rings?.length===0?'Check that the point is on water.':'Check the source dates or refresh the observations.';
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
 const label=(s,a)=>simulated(s)||a.live?kinds[a.status].label:a.busy?'Checking…':'Unassessed';
 function toast(message){
   clearTimeout(toastTimer);
   $('toast').textContent=message;$('toast').hidden=false;
   toastTimer=setTimeout(()=>$('toast').hidden=true,3400);
 }
 function closeMenus(){
   const open=!$('inbox').hidden||!$('modeMenu').hidden;
   $('inbox').hidden=$('modeMenu').hidden=true;
   $('mode').setAttribute('aria-expanded',false);$('bell').setAttribute('aria-expanded',false);
   return open;
 }
 function menu(button,id){
   const show=$(id).hidden;closeMenus();
   if(!show)return;
   if(id==='inbox')inbox();
   $(id).hidden=false;$(button).setAttribute('aria-expanded',true);
 }
 function setMode(demoOn,i=clock){
   fieldTools.close();state.demo=false;closeMenus();setTime(i);streams.poll();
 }
 function setTime(i,announce=false){
   const previous=clock;
   clock=i;
   $('mode').querySelector('span').textContent=state.demo?'Demo':!streams.service?'Archive':streams.riskEnabled?'Live':'Data';
   $('mode').title=state.demo?'Simulated alerts · 27 Dec 2026, '+time(clock)+' UTC':streams.service?'Source dates and model assessments':'Saved data only';
   $('mode').classList.toggle('demo',state.demo);
   $('demoMode').setAttribute('aria-pressed',state.demo);$('actualMode').setAttribute('aria-pressed',!state.demo);
   $('clock').hidden=!state.demo;
   for(const bar of [$('clock'),$('times')])bar.querySelectorAll('button').forEach((b,k)=>b.setAttribute('aria-pressed',k===i));
   if(chosen){
     showStatus=true;
     if(view==='history'&&!simulated(chosen))view='overview';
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
   return simulated(s)||a.live?'<span class="badge" data-state="'+a.status+'">'+glyph(a.status)+kinds[a.status].label+'</span>':
     '<span class="badge plain">'+(streams.samples(s).length?day(streams.samples(s)[0].observed_at):'—')+'</span>';
 }
 function index(){
   const marked=new Map(state.marks.map(m=>[streams.reservoir(m.site),m.site]));
   for(const s of state.following)marked.delete(streams.reservoir(s));
   const count=state.following.length+marked.size;
   $('count').textContent=count;
   $('explore').setAttribute('aria-pressed',!mine);$('mine').setAttribute('aria-pressed',mine);
   $('following').hidden=!mine;$('list').hidden=mine||!!$('query').value.trim();
   $('matches').hidden=mine||!$('query').value.trim();$('search').hidden=mine;
   $('listTitle').textContent=mine?count+' saved':$('query').value.trim()?'World':streams.service&&!state.demo?'05 stations':'05 offline';
   $('compareBtn').disabled=mine&&state.following.length<2;
   $('compareBtn').title=mine?'Compare followed lakes':'Compare the five stations';
   const saved=ordered();
   for(const s of data){
     const a=assessment(s);
     s.pin.dataset.state=simulated(s)||a.live?a.status:'neutral';
     s.pin.classList.toggle('saved',streams.isFollowing(s));
     s.pin.title=s.name+(simulated(s)?' · '+label(s,a)+' · Simulation':a.live?' · '+label(s,a):'');
     s.item.querySelector('.go,.badge')?.remove();s.item.insertAdjacentHTML('beforeend',badge(s));
     s.item.classList.toggle('saved',streams.isFollowing(s));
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
     $('following').innerHTML='<div class="empty"><h3>Keep an eye on a lake</h3><p>Open a lake and choose Follow to see its updates here.</p><button>Explore lakes '+arrow+'</button></div>';
     $('following').querySelector('button').onclick=()=>browse(false);
   }
   for(const s of followedPins)s.pin.remove();
   followedPins=saved.filter(s=>!s.item).map((s,k)=>{
     const pin=document.createElement('button');
     pin.className='pin saved';pin.hidden=true;
     const a=assessment(s);
     pin.dataset.state=a.live?a.status:'neutral';
     pin.title=s.name+' · '+formatPoint(s.x,s.y,4)+(a.live?' · '+label(s,a):'');
     pin.innerHTML='<i></i><span class="stem"></span><span class="flag"></span>';
     pin.querySelector('.flag').textContent=s.name;
     pin.onclick=()=>visit(s);pin.setAttribute('aria-label','Fly to '+s.name);
     $('pins').append(pin);
     return {pin,lat:s.y*rad,lon:s.x*rad,i:10+k,dx:24,dy:48};
   });
   wake();
 }
 function browse(saved){
   mine=saved;clearSearch();index();$('index').scrollTop=0;
 }
 function visit(s,options={}){
   closeMenus();fieldTools.close();
   if($('comparison').open)$('comparison').close();
   const launch=()=>{
     pendingOpen={key:streams.key(s),...options};
     if(chosen&&streams.key(chosen)===pendingOpen.key){
       if(direction<0){after=null;direction=1}
       open(chosen);wake();
     }else if(s.item)focusLake(s);
     else selectPoint([s.x,s.y],null,true,s);
   };
   if(chosen&&!s.item&&streams.key(s)!==streams.key(chosen)){after=launch;leave(true)}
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
 function inbox(){
   const list=events(),unread=list.filter(e=>!state.read.includes(e.id)).length;
   $('bell').querySelector('i').hidden=!unread;
   $('bell').setAttribute('aria-label','Notifications, '+unread+' unread');
   $('dismissAll').hidden=!unread;
   $('messages').replaceChildren();
   for(const e of list){
     const b=document.createElement('button'),real=!!e.sample,k=e.status||'unknown';
     b.className='event';b.dataset.state=k;
     b.classList.toggle('unread',!state.read.includes(e.id));
     const desc=real?'New satellite sample':(e.previous&&kinds[e.previous]?kinds[e.previous].label+' → ':'')+kinds[k].label+(e.live?' · Model':' · Demo');
     b.innerHTML='<span class="event-icon">'+(real?'<span class="square"></span>':glyph(k))+'</span><span><b>'+esc(stationUI.name(e.site))+'</b><small>'+desc+' · '+esc(stamp(real?e.sample.observed_at:e.asOf))+' UTC</small><span>'+esc(real?'NDCI '+num(e.sample.value,5):e.reason)+'</span>'+(e.quality?'<small>Data quality · '+esc(e.quality.level)+'</small>':'')+'</span>';
     b.onclick=()=>{
       if(!state.read.includes(e.id))state.read.push(e.id);
       streams.save();inbox();
       if(e.live&&state.demo)setMode(false);
       visit(e.site,real?{sample:e.sample}:{i:e.i});
     };
     $('messages').append(b);
   }
   if(!list.length)$('messages').innerHTML='<p class="empty">No new observations. Follow a point to see status changes here.</p>';
 }
 function notify(e){inbox();if(!state.demo)toast(e.site.name+' · '+(e.live?kinds[e.status].label+' · Model':'New satellite sample'))}
 function compare(){
   const sites=mine?ordered():data;
   const root=$('compareBody');
   root.innerHTML='<p>'+(mine?'My lakes':'Five stations')+' · '+(state.demo?'Demo alerts, 27 Dec 2026 at '+time(clock)+' UTC. ':'')+'Observations have independent dates.</p><div class="table-wrap"><table><thead><tr><th>Lake</th><th>'+(state.demo?'Demo status':'Assessment')+'</th><th>Sample · UTC</th><th>NDCI</th><th>Mean depth</th></tr></thead><tbody></tbody></table></div><p class="note">The index describes one 100 × 100 m sample per lake. Depths marked ≈ use modelled volumes. Select a lake to see its sources.</p>';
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
   let message=block?.available_at?stamp(block.available_at)+' UTC':'';
   if(r.failed[type])message=block?'Last saved · '+message:'Source unavailable.';
   if(type==='weather'&&block?.mode==='archive'&&!r.failed.weather){
     const minutes=Math.max(0,Math.floor((Date.now()-Date.parse(block.available_at))/60000));
     message=(minutes<60?minutes+' min':Math.floor(minutes/60)+' h')+' ago · '+message;
   }
   if(!streams.service&&!block)message=navigator.onLine?'Open the full local atlas for updates.':'Offline. Reconnect for updates.';
   return '<div class="refresh row"><span>'+esc(message)+'</span>'+(streams.service?'<button data-refresh="'+type+'" '+(r.busy[type]?'disabled':'')+'>Refresh</button>':'')+'</div>';
 }
 function overview(){
   const s=chosen,r=streams.get(s),a=assessment(s),sim=simulated(s);
   const archived=r.weather?.mode==='archive'||r.failed.weather||!streams.service;
   const old=archived&&Date.now()-Date.parse(r.weather?.available_at)>6*3600000;
   const first=old?null:r.weather?.forecast?.find(o=>Date.parse(o.for_time)>Date.now()),latest=r.water?.observations[0];
   $('status').innerHTML=glyph(a.status)+label(s,a);$('status').dataset.state=a.status;
   $('statusMode').textContent=sim?'Simulation':a.live?'Model':'Observations';
   $('reason').textContent=a.reason;
   $('advice').textContent=!s.rings.length&&a.status==='unknown'?'Choose a point on a mapped lake.':a.action;
   const details=$('evidence'),q=a.quality;
   details.hidden=!a.live;
   if(a.live){
     const summary=q?'Data quality · '+q.level+' · '+num(q.weather_coverage,0)+'% weather':'Assessment details';
     const fields={air_temp_c:'temperature',wind_m_s:'wind',precip_mm:'precipitation',shortwave_w_m2:'solar radiation'};
     const missing=(q?.missing_fields||[]).map(k=>fields[k]||k).join(', ');
     const images=q?q.water_observations+' usable '+(q.water_observations===1?'image':'images')+
       (Number.isFinite(q.latest_usable_age_hours)?' · latest '+num(q.latest_usable_age_hours,1)+' h ago':''):'';
     const period=a.validUntil?'Valid until '+stamp(a.validUntil):'Next check '+stamp(a.recheckAt);
     const extra=a.reasons.filter(reason=>reason!==a.reason).join(' ');
     details.innerHTML='<summary>'+esc(summary)+'</summary>'+
       (q?'<p>'+esc(images)+'<br>'+esc(missing?'Missing weather fields: '+missing:'All weather fields available')+'</p>':'')+
       (extra?'<p>'+esc(extra)+'</p>':'')+'<p>'+esc(a.limitation)+'</p><p>Assessed '+esc(stamp(a.asOf))+' UTC<br>'+esc(period)+' UTC</p>';
   }
   if(a.live&&a.weatherMode!=='live')$('advice').textContent+=' Water only. '+(a.weatherMode==='archive'?'Forecast archived.':'Forecast unavailable.');
   $('times').hidden=!sim;
   const brief=(tab,title,stat,sub)=>'<button class="summary" data-open="'+tab+'"><small>'+title+'</small><strong>'+esc(stat)+'</strong><small>'+esc(sub)+'</small></button>';
   const empty=kind=>r.busy[kind]?'Loading…':kind==='weather'&&r.weather?.forecast?.length?'Archive':r.failed[kind]?'Retry':'No data';
   $('quicklook').innerHTML=brief('water','NDCI',num(latest?.value,5),latest?day(latest.observed_at)+' · '+(r.water.mode==='live'&&!r.failed.water&&streams.service?'Sample':'Archive'):empty('water'))+
     brief('weather','Air temp.',num(first?.air_temp_c,1,'°C'),first?day(first.for_time)+' · '+first.for_time.slice(11,16):empty('weather'))+
     brief('weather','Wind',num(first?.wind_m_s,1,' m/s'),first?(r.weather.mode==='live'&&!r.failed.weather&&streams.service?'Forecast':'Archive'):empty('weather'));
 }
 function water(){
   const s=chosen,block=streams.get(s).water,items=streams.samples(s);
   const v=items.find(o=>o.observed_at===selectedDate)||block?.observations[0]||items[0];
   const older=v&&!block?.observations.some(x=>Date.parse(x.observed_at)===Date.parse(v.observed_at));
   const shown=older?{mode:'archive',available_at:v.available_at}:block;
   const heading=sourceBar('water','Sentinel-2 · '+stationCode(s),shown);
   const note=streams.waterNote(s);
   if(!v)return heading+'<p class="empty">'+esc(note||(s.rings.length===0?'No mapped lake at this point.':streams.get(s).busy.water?'Checking recent scenes for a clear 100 × 100 m patch of water…':'No satellite observations available.'))+'</p>'+refreshNote('water',block);
   const source=/^https:\/\/earth-search\.aws\.element84\.com\//.test(v.source)?'<a href="'+esc(v.source)+'" target="_blank" rel="noopener">Scene ↗</a>':'';
   const dates=items.indexOf(v)>2?[...items.slice(0,2),v]:items.slice(0,3);
   return heading+(note?'<p class="note">'+esc(note)+'</p>':'')+'<div class="reading"><b>'+num(v.value,5)+'</b> NDCI '+source+'</div>'+
     '<div class="mono">'+(older?'Saved · ':'')+esc(stamp(v.observed_at))+' UTC</div>'+
     '<div class="samples">'+dates.map(o=>'<button data-sample="'+esc(o.observed_at)+'" aria-pressed="'+(o===v)+'">'+day(o.observed_at)+'</button>').join('')+'</div>'+
     row('Usable pixels',num(v.valid_pixels,0)+' / '+num(v.total_pixels,0))+row('Sample area','100 × 100 m')+
     '<p class="note">NDCI is a satellite index at the marked point. It cannot confirm a bloom or toxin levels.</p>'+refreshNote('water',shown);
 }
 function weather(){
   const w=streams.get(chosen).weather,rows=w?.forecast||[];
   const archived=w?.mode==='archive'||streams.get(chosen).failed.weather||!streams.service;
   const complete=rows.filter(row=>['air_temp_c','wind_m_s','precip_mm','shortwave_w_m2'].every(k=>Number.isFinite(row[k]))).length;
   const heading=sourceBar('weather','Open-Meteo'+(rows.length?' · '+complete+'/24 h':''),w);
   const historical=archived&&(Date.now()-Date.parse(w?.available_at)>6*3600000||Date.parse(rows.at(-1)?.for_time)<=Date.now());
   const r=streams.get(chosen);
   if(!rows.length)return heading+'<p class="empty">'+(r.busy.weather?'Fetching the hourly forecast…':esc(r.problem.weather||'No forecast available.'))+'</p>'+refreshNote('weather',w);
   const note=historical?'Historical forecast. Check the dates before using these values.':
     r.failed.weather?r.problem.weather||'Update failed. Showing the saved forecast.':
     archived&&w.checked&&streams.service?'Open-Meteo unavailable. Showing the saved forecast.':
     complete<rows.length?'Some hours have missing measurements.':'';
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
   box.innerHTML=heading+(note?'<p class="note">'+esc(note)+'</p>':'')+'<div class="reading"><b id="air"></b> air</div><div class="mono" id="valid"></div>'+graph+'<div class="row mono ticks">'+ticks+'</div><div id="values"></div>'+refreshNote('weather',w);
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
   out+='<div class="mono history-title">Satellite samples · UTC</div>';
   for(const o of items)out+='<button class="historical" data-sample="'+esc(o.observed_at)+'"><span>'+esc(stamp(o.observed_at))+'</span><small>'+num(o.value,5)+'</small>'+arrow+'</button>';
   if(streams.reservoir(s)==='kinneret')out='<button id="weatherArchive" class="timeline-link">Weather archive · Station A '+arrow+'</button>'+out;
   if(s.rings.length)out='<button class="timeline-link" data-tool="timeline">Open timeline '+arrow+'</button>'+out;
   out='<button id="satelliteArchive" class="timeline-link" aria-haspopup="dialog">Sentinel-2 archive '+arrow+'</button>'+out;
   return out+(items.length?'':'<p class="note">No observations saved for this point.</p>');
 }
 function display(){
   const s=chosen;if(!s)return;
   const a=assessment(s),on=(simulated(s)||a.live)&&view!=='water'&&view!=='weather';
   waterState=on?kinds[a.status].number:4;
   $('atlas').style.setProperty('--alert',kinds[a.status].ink);
   if(!on)$('tag').hidden=true;
   $('tag').textContent=label(s,a)+(a.live?' · Model':' · Demo');$('tag').dataset.on=on?'yes':'no';
   $('signal').querySelector('span').textContent=on?'Lake status':'Shoreline';
   $('station').querySelector('span').textContent=stationCode(s);
   $('station').setAttribute('aria-label','Water sample at '+stationCode(s));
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
   if(!s){pendingOpen=null;$('atlas').classList.remove('readout');return}
   const target=pendingOpen?.key===streams.key(s)?pendingOpen:null;
   pendingOpen=null;
   $('dimensions').open=$('evidence').open=false;
   showStatus=true;hour=0;
   view=target?.sample?'water':'overview';selectedDate=target?.sample?.observed_at||null;
   if(target?.sample&&!streams.samples(s).some(o=>o.observed_at===selectedDate))streams.get(s).past.push(target.sample);
   if(target?.i!=null){setTime(target.i);if(layer!==6)switchLayer(6)}
   streams.refresh(s);
   display();updateStatus();$('detail').scrollTop=0;
   if(target?.marks)fieldTools.open('saved');
 }
 function changed(s,type){
   fieldTools.changed(s,type);stationUI.changed(s);
   if(chosen&&streams.key(chosen)===streams.key(s)){
     if(view===type||!type||type==='risk'||view==='overview'||view==='history'&&type==='water')display();
     else if(type==='water')$('station').dataset.on=streams.samples(s).length?'yes':'no';
   }
   if(type==='water'||type==='risk'){
     if(mine||!state.demo)index();
     if($('comparison').open)compare();
   }
   wake();
 }
 async function init(rows){
   await streams.init(rows);
   $('explore').onclick=()=>browse(false);$('mine').onclick=()=>browse(true);
   $('compareBtn').onclick=compare;$('closeCompare').onclick=()=>$('comparison').close();
   $('bell').onclick=()=>menu('bell','inbox');$('mode').onclick=()=>menu('mode','modeMenu');
   $('actualMode').onclick=()=>setMode(false);
   $('dismissAll').onclick=()=>{state.read=[...new Set([...state.read,...events().map(e=>e.id)])].slice(-150);streams.save();inbox()};
   document.addEventListener('pointerdown',e=>{
     if(!e.target.closest('.popover,#mode,#bell'))closeMenus();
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
   $('clock').querySelectorAll('button').forEach((b,i)=>b.onclick=()=>setTime(i,true));
   setTime(1);
 }
 function resync(){setTime(clock);fieldTools.restored()}
 return {init,open,setTime,setMode,changed,notify,changeView,simulated,assessment,toast,index,visit,resync,
   esc,stamp,time,num,kinds,label,get clock(){return clock},get view(){return view},
   get pins(){return followedPins},get onlySaved(){return mine}};
})();
