'use strict';
// A time sample has its own scene, coordinates and source time. Never use the
// basemap to stand in for a missing acquisition or attach a demo risk to it.
const timeline=(()=>{
 const {esc,stamp,num}=monitor;
 const library='assets/scenes/index.json',cache=new Map();
 let packaged={},site,items=[],demo=false,index=0,left=0,compare=false,fraction=.5;
 let generation=0,timer,playing=false,ready=false,drag=false;
 function init(){
   if(window.atlasFiles?.[library])packaged=window.atlasFiles[library];
   else fetch(library).then(r=>r.json()).then(v=>packaged=v).catch(()=>{});
   const handle=$('divider');
   handle.onpointerdown=e=>{drag=true;handle.setPointerCapture(e.pointerId)};
   handle.onpointermove=e=>{
     if(!drag||!site)return;
     const [a,b]=extent();fraction=clamp((e.clientX-a)/(b-a));wake();
   };
   handle.onlostpointercapture=()=>drag=false;
   handle.onkeydown=e=>{
     if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
     e.preventDefault();e.stopPropagation();
     fraction=e.key==='Home'?0:e.key==='End'?1:clamp(fraction+(e.key==='ArrowLeft'?-.03:.03));wake();
   };
 }
 function extent(){
   const r=min(spanPx*zoomLocal*.46,small.matches?width*.5-53:width*.255);
   return [cx-r,cx+r];
 }
 const boundary=()=>{const [a,b]=extent();return lerp(a,b,fraction)};
 function position(){
   const wipe=$('wipe');
   if(site&&ready&&!demo&&$('byline').textContent!=='Copernicus · Sentinel-2 L2A')$('byline').textContent='Copernicus · Sentinel-2 L2A';
   wipe.hidden=!(site&&ready&&compare&&phase===1&&direction===0);
   if(wipe.hidden)return;
   const h=min(spanPx*zoomLocal*.92,height*(small.matches?.4:.65));
   wipe.style.cssText='top:'+cy+'px;left:'+boundary()+'px;height:'+h+'px';
   $('divider').setAttribute('aria-valuenow',Math.round(fraction*100));
   wipe.classList.toggle('near-left',boundary()<114);
   wipe.classList.toggle('near-right',boundary()>width-114);
 }
 function uniforms(s){
   const active=site===s&&layer===6,photos=active&&!demo&&ready;
   const fallback='shore/'+s.id;
   const u={earlier:[8,photos?'time-a':fallback],later:[9,photos?'time-b':fallback],
     comparisonMode:photos?1:active&&demo?2:0,splitX:compare?boundary()*canvas.width/width:-1,leftStatus:0};
   if(active){
     u.baseStatus=demo?code(index):4;
     if(demo)u.leftStatus=code(left);
     u.fiction=demo?1:0;
   }
   return u;
 }
 const code=i=>monitor.kinds[monitor.assessment(site,i).status].number;
 function bounds(s){
   const x=s.lon/rad,y=s.lat/rad,h=s.span/(2*rad),w=h/cos(s.lat);
   return {west:x-w,east:x+w,north:y+h,south:y-h};
 }
 async function scene(s,o){
   const id=o.scene_id;
   if(!id)throw Error('Missing scene');
   const box=bounds(s),key=id+JSON.stringify(box);
   if(cache.has(key))return cache.get(key);
   const matches=meta=>meta?.scene_id===id&&Object.keys(box).every(k=>abs(meta.bounds[k]-box[k])<.000002);
   const request=(async()=>{
     let meta=packaged[id],src;
     if(matches(meta)){
       const file='assets/scenes/'+meta.file;
       src=window.bundle?.[file]||file;
     }else{
       if(window.bundle||!navigator.onLine)throw Error('Not downloaded');
       const res=await fetch('/scenes?'+new URLSearchParams({scene:id,...box}),{signal:AbortSignal.timeout(60000)});
       if(!res.ok)throw Error('Missing scene');
       meta=await res.json();
       if(!matches(meta))throw Error('Incorrect scene bounds');
       src='data:image/png;base64,'+meta.image;
     }
     const img=new Image();img.src=src;await img.decode();
     return {img,partial:!!meta.partial};
   })();
   cache.set(key,request);
   if(cache.size>6)cache.delete(cache.keys().next().value);
   try{return await request}catch(e){cache.delete(key);throw e}
 }
 function open(){
   site=chosen;fraction=.5;compare=false;
   const photos=streams.samples(site);
   demo=monitor.simulated(site)&&(!photos.length||window.bundle&&!photos.some(o=>packaged[o.scene_id])||site.id==='garda');
   populate();streams.history(site);
 }
 function stop(){
   clearTimeout(timer);playing=false;
   if($('timePlay'))$('timePlay').textContent='Play';
 }
 function close(){
   if(site)updateSource(chosen);
   stop();site=null;generation++;ready=false;drag=false;
   $('wipe').hidden=true;
 }
 const title=i=>demo?monitor.time(i)+' UTC':stamp(items[i]?.observed_at).split(' · ')[0];
 const frames=()=>demo?[0,1,2]:streams.samples(site).slice(0,30).reverse();
 function changed(s,type){
   if(!site||demo||streams.key(s)!==streams.key(site)||!['water','history',undefined].includes(type))return;
   if(!items.length||JSON.stringify(items)!==JSON.stringify(frames()))populate(items[index]?.observed_at);
 }
 function populate(date){
   stop();items=frames();
   const n=items.length,found=date?items.findIndex(o=>o.observed_at===date):-1;
   index=found>=0?found:demo?monitor.clock:max(n-1,0);
   left=max(0,index-1);compare=compare&&n>1&&index>0;
   $('editor').innerHTML='<div class="time-source"><button id="rgbTime" aria-pressed="'+!demo+'">Sentinel-2</button>'+
     '<button id="archiveTime" aria-haspopup="dialog">Archive ↗</button>'+
     (monitor.simulated(site)?'<button id="demoTime" aria-pressed="'+demo+'">Demo alerts</button>':'')+'</div>'+
     (n?'<div id="timeReading"></div><div class="scrub"><button id="timePlay" '+(n<2?'disabled':'')+'>Play</button><input id="timeRange" aria-label="Observation time" type="range" min="0" max="'+(n-1)+'" value="'+index+'" '+(n<2?'disabled':'')+'></div>'+
       '<div class="timeEnds mono"><span>'+esc(title(0))+'</span><span>'+esc(title(n-1))+'</span></div>'+
       '<div class="timeCompare"><button id="compareTime" '+(n<2?'disabled':'')+'>Before / after</button><select id="beforeTime" aria-label="Earlier observation" hidden></select></div><div id="coverage" class="field-note" role="status"></div>':
       '<div class="field-note">'+(streams.get(site).busy.water?'Looking for clear satellite samples…':'No dated scenes for this lake station. The map shows the base layer.')+'</div>');
   $('rgbTime').onclick=()=>{demo=compare=false;populate()};
   $('archiveTime').onclick=()=>{stop();satelliteHistory.open(site)};
   if($('demoTime'))$('demoTime').onclick=()=>{demo=true;compare=false;populate()};
   if(!n){updateSource(site);ready=false;generation++;wake();return}
   $('timeRange').oninput=e=>{stop();index=+e.target.value;if(!index)compare=false;update()};
   $('timePlay').onclick=()=>{
     if(playing){stop();return}
     playing=true;compare=false;$('timePlay').textContent='Pause';
     index=index===n-1?0:index+1;update();
   };
   $('compareTime').onclick=()=>{
     stop();compare=!compare;
     if(compare){index=index||n-1;left=index-1;fraction=.5}
     update();
   };
   $('beforeTime').onchange=e=>{left=+e.target.value;update()};
   update();
 }
 function describe(i){
   if(demo){
     const a=monitor.assessment(site,i);
     return '<div><small>'+monitor.time(i)+' UTC</small><strong data-state="'+a.status+'">'+esc(monitor.label(site,a))+'</strong></div>';
   }
   const o=items[i];
   return '<div><small>'+esc(stamp(o.observed_at))+'</small><strong>'+num(o.value,5)+'</strong></div>';
 }
 async function update(){
   const ticket=++generation;updateSource(site);
   ready=false;wake();
   left=min(left,max(0,index-1));
   $('timeReading').innerHTML='<div class="meter">'+(compare?describe(left):'')+describe(index)+'</div>'+
     '<small>'+(demo?'Simulation · 27 Dec 2026':'Station NDCI · UTC')+'</small>';
   $('timeRange').value=index;$('timeRange').setAttribute('aria-valuetext',title(index));
   $('compareTime').setAttribute('aria-pressed',compare);
   $('beforeTime').hidden=!compare;
   if(compare){
     $('beforeTime').innerHTML=items.slice(0,index).map((_,k)=>'<option value="'+k+'">'+esc(title(k))+'</option>').join('');
     $('beforeTime').value=left;
     const spans=$('wipe').querySelectorAll('span');
     spans[0].textContent=title(left);spans[1].textContent=title(index);
   }
   const note=$('coverage');
   if(demo){
     ready=true;
     note.textContent=monitor.assessment(site,index).reason+(compare?' Drag the divider to compare.':'');
   }else{
     note.textContent='Loading true colour… Base layer visible.';
     try{
       const [a,b]=await Promise.all([scene(site,items[compare?left:index]),scene(site,items[index])]);
       if(ticket!==generation)return;
       putTexture('time-a',a.img);putTexture('time-b',b.img);ready=true;
       note.textContent='True colour · '+(a.partial||b.partial?'Stripes mark missing coverage.':compare?'Drag the divider to compare.':'Clouds may obscure the water.');
     }catch{
       if(ticket!==generation)return;
       note.textContent='Image unavailable. Showing the base map and dated point samples.';
       if(!window.bundle){
         const b=document.createElement('button');b.textContent='Retry';b.onclick=()=>{stop();update()};note.append(' ',b);
       }
     }
   }
   wake();
   if(playing)timer=setTimeout(()=>{
     if(index>=items.length-1)stop();else{index++;update()}
   },1650);
 }
 function clockChanged(){
   if(site&&demo){stop();index=monitor.clock;if(!index)compare=false;update()}
 }
 return {init,open,close,changed,uniforms,position,clockChanged};
})();
