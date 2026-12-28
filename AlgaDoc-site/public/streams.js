'use strict';
// Coordinates identify a sample, even when several points share one HydroLAKES ID.
// Never use the temporary GPU mesh name "remote" as a data or subscription key.
const streams=(()=>{
 const point=(x,y)=>y.toFixed(6)+','+x.toFixed(6);
 const key=s=>String(s.lakeId||'point')+'@'+point(s.x,s.y);
 const archive=new Map(),records=new Map(),active=new Map();
 const capacity={weather:3,water:2,risk:2};
 const inflight={weather:new Set(),water:new Set(),risk:new Set()};
 const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 const local=location.protocol!=='file:'&&['localhost','127.0.0.1','[::1]'].includes(location.hostname);
 const reservoir=s=>data.find(d=>d.lakeId&&d.lakeId===s.lakeId)?.id||s.reservoir_id||(s.lakeId?'hydrolakes-'+s.lakeId:'point@'+point(s.x,s.y));
 const query=s=>'?lat='+s.y.toFixed(6)+'&lon='+s.x.toFixed(6)+'&reservoir_id='+encodeURIComponent(reservoir(s));
 let riskEnabled=false,snapshots=false;
 const useSnapshot=s=>snapshots&&!!(s.lakeId||s.rings?.length);
 let service=false,loaded=false,timer;
 const state={marks:[],actions:[],following:[],read:[],updates:[],saved:{},demo:false};
 const validPoint=s=>s&&Number.isFinite(s.x)&&Math.abs(s.x)<=180&&Number.isFinite(s.y)&&Math.abs(s.y)<=90;
 function restore(stored){
   try{
     if(!stored)return;
     if(Array.isArray(stored.marks))state.marks=stored.marks.filter(m=>m&&validPoint(m.site)&&typeof m.id==='string'&&
       typeof m.name==='string'&&['point','zone'].includes(m.kind)&&Array.isArray(m.points)&&
       (m.kind==='point'?m.points.length===1:m.points.length>=3&&m.points.length<=100)&&m.points.every(validPoint));
     if(Array.isArray(stored.following))state.following=stored.following.filter(validPoint);
     if(Array.isArray(stored.read))state.read=stored.read.filter(id=>typeof id==='string');
     if(Array.isArray(stored.updates))state.updates=stored.updates.filter(e=>validPoint(e.site)&&(e.sample?.observed_at||e.live&&e.asOf&&["priority","watch","routine","unknown"].includes(e.status)));
     if(stored.saved&&typeof stored.saved==='object')state.saved=stored.saved;
     state.demo=false;
     state.actions=Array.isArray(stored.actions)?stored.actions.filter(a=>a&&typeof a.id==='string'&&
       typeof a.key==='string'&&typeof a.action==='string'&&typeof a.note==='string'&&typeof a.at==='string'&&Number.isFinite(Date.parse(a.at))):[];
   }catch{}
 }
 function save(){
   return workspace.save();
 }
 const isFollowing=s=>state.following.some(o=>key(o)===key(s));
 function origin(s){
   return exploreSites.find(d=>key(d)===key(s))||s;
 }
 function pack(s){
   const {name,country,x,y,lakeId,depth,volumeSource}=s;
   return {name,country,x,y,lakeId,depth,volumeSource,reservoir_id:reservoir(s)};
 }
 function toggleFollow(s){
   if(isFollowing(s)){
     state.following=state.following.filter(o=>key(o)!==key(s));
     delete state.saved[key(s)];
   }else{
     state.following.push(pack(s));
     const r=get(s);
     r.lastStatus=undefined;
     const update=currentRisk(s)&&recordStatus(s,r.risk);
     remember(s);
     if(update)monitor.notify(update);
     refresh(s);
   }
   if(local)setTimeout(checkServer,1000);
   return save();
 }
 function get(s){
   const id=key(s);
   if(!records.has(id)){
     const record=archive.get(point(s.x,s.y)),last=state.saved[id];
     const r={busy:{},failed:{},problem:{},water:record?.water||null,weather:record?.weather||null,past:[]};
     if(record?.assessment?.mode==='archive'&&record.water?.mode==='archive'&&
        record.request.as_of===record.assessment.as_of&&record.request.lat===s.y&&record.request.lon===s.x){
       r.archiveRisk=record.assessment;r.archiveWater=record.water;
     }
     if(last&&location.protocol!=='file:'){
       for(const type of ['water','weather'])if(last[type]?.available_at)r[type]={...last[type],mode:'archive',checked:0};
       r.past=last.past||[];r.lastStatus=last.lastStatus;
     }
     if(record?.history)r.past=[...record.history,...r.past];
     records.set(id,r);
   }
   return records.get(id);
 }
 function remember(s){
   const {water,weather,past,lastStatus}=get(s);
   state.saved[key(s)]={water,weather,past:past.slice(0,20),lastStatus};
 }
 function samples(s){
   const {water,past}=get(s);
   return [...new Map([...past,...(water?.observations||[])].map(o=>[Date.parse(o.observed_at),o])).values()]
     .sort((a,b)=>Date.parse(b.observed_at)-Date.parse(a.observed_at));
 }
 function waterNote(s){
   const r=get(s),w=r.water;
   if(r.busy.water)return '';
   if(r.failed.water)return r.problem.water||'Satellite data unavailable.';
   if(!w||w.mode!=='live'||!service||!navigator.onLine)return '';
   if(w.source_status==='degraded')return 'Some satellite scenes could not be read.';
   if(w.empty_reason==='filtered_out')return 'Scenes were found, but none passed the water and quality checks.';
   if(w.empty_reason==='no_scenes')return 'Earth Search found no scenes here in the last 45 days.';
   return '';
 }
 // A no-data result has no validity window. Its separate retry time only
 // controls how long to show the explanation for the missing assessment.
 const expiry=b=>Date.parse(b.status==='unknown'?b.recheck_at:b.valid_until);
 const matches=(b,r)=>b.input_times?.water===r.water?.available_at&&
   (b.weather_mode==='unavailable'?!!r.failed.weather:
     b.input_times?.weather===r.weather?.available_at&&b.weather_mode===r.weather?.mode);
 function currentRisk(s){
   const r=get(s),b=r.risk;
   return navigator.onLine&&service&&b&&!r.failed.risk&&!r.failed.water&&
     (!r.failed.weather||b.weather_mode==='unavailable')&&matches(b,r)&&expiry(b)>Date.now()?b:null;
 }
 function recordStatus(s,block){
   const r=get(s),previous=r.lastStatus;
   r.lastStatus=block.status;
   if(previous===block.status||(!previous&&!['watch','priority'].includes(block.status)))return;
   const scene=r.water.observations[0]?.observed_at||'empty';
   const id=[key(s),'risk',previous||'first',block.status,scene].join('/');
   if(state.updates.some(e=>e.id===id))return;
   const update={id,live:true,site:pack(s),asOf:block.as_of,quality:block.data_quality,previous,reason:block.summary||block.reasons.join(' '),status:block.status};
   state.updates=[update,...state.updates].slice(0,50);
   return update;
 }
 function receive(s,type,block,saveNow=true){
   const r=get(s);
   let update;
   if(type==='water'){
     const latest=block.observations[0],previous=samples(s);
     r.past=previous.slice(0,60);
     if(!riskEnabled&&isFollowing(s)&&latest&&previous[0]&&Date.parse(latest.observed_at)>Date.parse(previous[0].observed_at)){
       const id=key(s)+'/'+latest.observed_at;
       if(!state.updates.some(e=>e.id===id)){
         // Group by arrival of the update. The image may have been captured days earlier.
         update={id,site:pack(s),sample:latest,asOf:block.available_at||new Date().toISOString()};
         state.updates=[update,...state.updates].slice(0,50);
       }
     }
   }
   if(type==='risk'){
     if(isFollowing(s))update=recordStatus(s,block);
     clearTimeout(r.expire);
     r.expire=setTimeout(()=>{
       monitor.changed(s,'risk');
       if(isFollowing(s)||chosen&&key(s)===key(chosen))refresh(s);
     },Math.min(2147483600,Math.max(0,expiry(block)-Date.now()+50)));
   }
   r[type]=block;
   if(saveNow&&isFollowing(s)){remember(s);save()}
   if(update)monitor.notify(update);
 }
 function checkBlock(s,type,block){
   if((block.mode!=='live'&&!(type==='weather'&&block.mode==='archive'))||
      !validPoint({x:block.lon,y:block.lat})||point(block.lon,block.lat)!==point(s.x,s.y)||
      (block.reservoir_id&&block.reservoir_id!==reservoir(s))||
      (type==='risk'?!(expiry(block)>Date.now()&&['watch','routine','priority','unknown'].includes(block.status)&&Array.isArray(block.reasons))
        :!Array.isArray(block[type==='water'?'observations':'forecast'])))throw new Error('Mismatched observation');
   if(type==='water')block.observations=block.observations.filter(o=>o.metric==='ndci'&&o.unit==='1'&&Number.isFinite(o.value));
 }
 function acceptInputs(s,block){
   const {water,weather}=block.inputs;
   const missing=block.weather_mode==='unavailable';
   if(missing&&(weather!=null||block.input_times?.weather!==null))throw new Error('Unexpected forecast');
   const checked=Date.now(),asOf=Date.parse(block.as_of);
   for(const [type,input] of missing?[['water',water]]:[['water',water],['weather',weather]]){
     checkBlock(s,type,input);
     if(input.reservoir_id!==reservoir(s)||!(Date.parse(input.available_at)<=asOf))throw new Error('Invalid station input');
     input.checked=checked;
   }
   if(block.reservoir_id!==reservoir(s)||!matches(block,{water,weather,failed:{weather:missing}}))
     throw new Error('Assessment inputs differ');
   // Commit only after verifying both readings. A partial response must never colour a different lake.
   const r=get(s);
   delete block.inputs;
   r.failed.water=false;delete r.problem.water;
   r.failed.weather=missing?checked:false;delete r.problem.weather;
   if(missing){
     if(r.weather)r.weather={...r.weather,mode:'archive',checked:0};
   }else receive(s,'weather',weather,false);
   receive(s,'water',water,false);
 }
 async function request(s,type,force=false,background=false){
   const r=get(s),id=key(s)+'/'+type;
   if(!service||!navigator.onLine||active.has(id))return;
   const snapshot=type==='risk'&&snapshots;
   const oldHour=(type==='weather'||snapshot)&&(Date.parse(r.weather?.forecast?.[0]?.for_time)<=Date.now()||
      r.weather?.mode==='live'&&Date.now()-Date.parse(r.weather.available_at)>=900000);
   if(snapshot&&!force&&!oldHour&&currentRisk(s)){
     const ttl=r.failed.weather||r.weather?.mode==='archive'?30000:r.water?.source_status==='degraded'?300000:600000;
     if(Date.now()-r.risk.checked<ttl)return;
   }
   const ttl=type==='water'?(r.water?.source_status==='degraded'?300:1800):r.weather?.mode==='archive'?30:600;
   if(!force&&type!=='risk'&&!oldHour&&!r.failed[type]&&Date.now()-(r[type]?.checked||0)<ttl*1000)return;
   if(!force&&r.failed[type]&&Date.now()-r.failed[type]<30000)return;
   const ctrl=new AbortController();
   const job={ctrl,s,started:false,background,snapshot};
   active.set(id,job);r.busy[type]=true;r.failed[type]=false;delete r.problem[type];
   if(snapshot)r.busy.water=r.busy.weather=true;
   let limit,release;
   const slot=new Promise(resolve=>release=resolve);
   try{
     // Ignore brief visits. Once the server starts a lookup, let it populate
     // the point cache. Aborting the browser alone cannot free a raster worker.
     if(!force&&!(snapshot&&background))await pause(type==='water'?550:220);
     while(!ctrl.signal.aborted&&inflight[type].size>=capacity[type])await Promise.race(inflight[type]);
     if(ctrl.signal.aborted||!navigator.onLine)return;
     job.started=true;inflight[type].add(slot);
     limit=setTimeout(()=>ctrl.abort('timeout'),type==='weather'?30000:100000);
     const url='/observations/'+type+query(s)+(snapshot?'&snapshot=1':'');
     let response;
     for(let attempt=0;attempt<5;attempt++){
       response=await fetch(url,{signal:ctrl.signal,cache:'no-store'});
       if(response.status!==429)break;
       await pause(800*2**attempt);
     }
     if(!response.ok){
       const failure=await response.json().catch(()=>({}));
       r.problem[type]=response.status===504?'The source timed out.':response.status===429?'The service is busy.':
         type==='water'&&failure.source_status==='unavailable'?'Earth Search is unavailable.':
         type==='water'&&failure.empty_reason==='read_errors'?'Earth Search found scenes, but reading failed.':
         failure.source_unavailable&&type==='weather'?'No current forecast from Open-Meteo.':
         failure.source_unavailable&&type==='water'?'Sentinel-2 check failed.':'Could not verify source data.';
       throw new Error('Source unavailable');
     }
     const block=await response.json();
     if(ctrl.signal.aborted||!navigator.onLine)return;
     checkBlock(s,type,block);
     if(snapshot)acceptInputs(s,block);
     if(type==='risk'&&!matches(block,r)){
       // A new forecast can arrive while a satellite query crosses the hour.
       // Re-read both server caches before displaying or notifying.
       if(!r.retryAt||Date.now()-r.retryAt>30000){
         r.retryAt=Date.now();
         setTimeout(()=>refresh(s,null,true),100);
       }
       throw new Error('Observation timestamps changed');
     }
     block.checked=Date.now();
     delete r.problem[type];
     receive(s,type,block);
   }catch{
     if(!ctrl.signal.aborted||ctrl.signal.reason==='timeout'){
       r.failed[type]=Date.now();
       if(type!=='risk'&&r[type])r[type]={...r[type],mode:'archive',checked:0};
     }
   }finally{
     clearTimeout(limit);inflight[type].delete(slot);release();
     if(active.get(id)?.ctrl===ctrl){
       active.delete(id);r.busy[type]=false;
       if(snapshot)r.busy.water=r.busy.weather=false;
       if(type!=='risk')assess(s,true);
       monitor.changed(s,snapshot?'snapshot':type);
       if(snapshot&&r.failed.risk&&navigator.onLine){
         // Keep the individual charts usable if the assessment service is down.
         await Promise.all(['weather','water'].map(k=>request(s,k,force,background)));
       }
       if((type==='weather'||snapshot)&&(r.failed.weather||r.weather?.mode==='archive')&&navigator.onLine){
         clearTimeout(r.weatherRetry);
         r.weatherRetry=setTimeout(()=>{
           if(isFollowing(s)||chosen&&key(chosen)===key(s))refresh(s,'weather');
         },31000);
       }
     }
   }
 }
 async function history(s){
   const r=get(s);
   if(!local||r.history||r.busy.history)return;
   r.busy.history=true;
   try{
     const response=await fetch('/observations/history'+query(s),{cache:'no-store',signal:AbortSignal.timeout(6000)});
     if(!response.ok)return;
     const {observations}=await response.json();
     r.past=[...observations,...samples(s)].filter(o=>o.metric==='ndci'&&o.unit==='1'&&Number.isFinite(o.value)&&Number.isFinite(Date.parse(o.observed_at)));
     r.past=samples(s).slice(0,60);r.history=true;
   }catch{}finally{r.busy.history=false;monitor.changed(s,'history')}
 }
 function assess(s,force=false){
   // An unmapped coordinate may be sea or land. Lake thresholds do not apply.
   if(snapshots||!s.lakeId&&!s.rings?.length)return;
   const r=get(s);
   if(riskEnabled&&!r.busy.weather&&!r.busy.water&&!r.failed.water&&r.water?.mode==='live'&&
      (r.weather?.checked||r.failed.weather)&&(force||!currentRisk(s)))return request(s,'risk',force);
 }
 function refresh(s,type,force=false){
   if(!s||!loaded)return;
   if(useSnapshot(s))return request(s,'risk',force);
   if(!type||type==='weather')request(s,'weather',force);
   if(!type||type==='water')request(s,'water',force);
   assess(s);
 }
 function cancelOthers(site){
   for(const [id,{ctrl,s,started,background,snapshot}] of active)if(!started&&!background&&(!site||key(s)!==key(site))&&!isFollowing(s)){
     ctrl.abort();active.delete(id);
     get(s).busy[id.split('/').pop()]=false;
     if(snapshot)get(s).busy.water=get(s).busy.weather=false;
   }
 }
 // Keep the split provider serial. Bundled stations use the risk request limit.
 let polling=false,again=false,checkedExplore=false;
 async function poll(){
   if(!service||!navigator.onLine)return;
   // The selected station must not wait behind a long raster lookup at a
   // different lake, especially on the hour or when connectivity returns.
   if(chosen)refresh(chosen);
   if(polling){again=true;return}
   polling=true;
   try{
     const queue=new Map([...state.following,...(!state.demo&&!document.hidden?exploreSites:[])].map(s=>[key(s),origin(s)]));
     const pending=queue.values();
     const worker=async()=>{
       for(const s of pending){
         if(!navigator.onLine)break;
         if(chosen&&key(chosen)===key(s)||!isFollowing(s)&&(document.hidden||state.demo||!s.item))continue;
         if(useSnapshot(s))await request(s,'risk',false,true);
         else{
           await Promise.all(['weather','water'].map(k=>request(s,k,false,true)));
           await assess(s);
         }
       }
     };
     await Promise.all(Array.from({length:snapshots?capacity.risk:1},worker));
   }finally{
     if(!checkedExplore&&!document.hidden){checkedExplore=true;monitor.index()}
     polling=false;
     if(again){again=false;setTimeout(poll,0)}
   }
 }
 // The worker never writes the browser's workspace. Merge its last result
 // before the first foreground poll so a transition is announced only once.
 let checks=null,checking=false;
 async function checkServer(){
   if(!local||checking||!navigator.onLine)return;
   checking=true;
   try{
     const response=await fetch('/monitoring',{cache:'no-store',signal:AbortSignal.timeout(3500)});
     if(!response.ok)throw Error();
     const info=await response.json();
     checks=info;
     const sites=new Map(state.following.map(s=>[key(s),s]));
     let changed=false;
     for(const check of info.checks){
       const s=sites.get(check.key);
       if(!s||!check.status)continue;
       const r=get(s);
       if(r.lastStatus===check.status||r.risk&&Date.parse(r.risk.as_of)>=Date.parse(check.checked_at))continue;
       r.lastStatus=check.status;
       remember(s);changed=true;
     }
     const known=new Set(state.updates.map(e=>e.id));
     const incoming=info.updates.filter(e=>e.live&&validPoint(e.site)&&sites.has(key(e.site))&&!known.has(e.id));
     if(incoming.length){
       const latest=[...incoming,...state.updates].sort((a,b)=>Date.parse(b.asOf||b.sample?.observed_at)-Date.parse(a.asOf||a.sample?.observed_at)).slice(0,50);
       if(latest.some(e=>!known.has(e.id))){
         state.updates=latest;changed=true;
         if(isReady)monitor.notify(latest.filter(e=>!known.has(e.id)));
       }
     }
     if(changed)save();
   }catch{checks=null}
   finally{checking=false;if(isReady)stationUI.sync()}
 }
 async function connect(){
   if(!local&&!window.AlgaDocHosted)return;
   try{
     const response=await fetch('/observations/status',{cache:'no-store',signal:AbortSignal.timeout(window.AlgaDocHosted?18000:2500)});
     const flags=response.ok?await response.json():{};
     checkedExplore=false;service=flags.enabled===true;riskEnabled=flags.risk===true;
     snapshots=riskEnabled&&flags.risk_snapshot===true;
   }catch{service=snapshots=false}
   if(chosen){refresh(chosen);monitor.changed(chosen)}
   clearTimeout(timer);timer=setTimeout(poll,snapshots?0:1200);
 }
 async function init(rows){
   for(const r of rows)archive.set(point(r.request.lon,r.request.lat),r);
   await workspace.init(state,restore);await checkServer();loaded=true;
   if(window.AlgaDocHosted)connect().then(()=>monitor.resync());
   else await connect();
   window.addEventListener('online',async()=>{
     for(const r of records.values())r.failed={};
     await checkServer();await connect();monitor.resync();
   });
   window.addEventListener('offline',()=>{
     for(const {ctrl} of active.values())ctrl.abort('offline');
     for(const r of records.values()){
       for(const type of ['water','weather'])if(r[type])r[type]={...r[type],mode:'archive',checked:0};
       r.risk=null;
     }
     monitor.resync();
   });
   document.addEventListener('visibilitychange',async()=>{if(!document.hidden)await checkServer();poll()});
   if(local)setInterval(()=>{if(!document.hidden&&state.following.length)checkServer()},15000);
   // Expire a forecast on its UTC hour even on a long-running open globe.
   function nextHour(){
     setTimeout(()=>{poll();nextHour()},3600000-Date.now()%3600000+250);
   }
   if(local)nextHour();
   setInterval(async()=>{if(local&&!service&&navigator.onLine){await connect();monitor.resync()}else poll()},5*60000);
 }
 return {init,key,origin,get,samples,history,pack,reservoir,refresh,cancelOthers,isFollowing,toggleFollow,state,save,poll,
   currentRisk,waterNote,checkServer,get checks(){return checks},get checkingExplore(){return service&&navigator.onLine&&riskEnabled&&!checkedExplore},get riskEnabled(){return riskEnabled},get service(){return service&&navigator.onLine}};
})();
