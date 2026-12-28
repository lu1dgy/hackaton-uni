'use strict';
// All public geographic inputs are in degrees, in x=longitude, y=latitude order.
const degrees=x=>wrap(x*rad)/rad;
function boundsFor(rings,origin){
 let west=Infinity,east=-Infinity,north=-Infinity,south=Infinity;
 for(const ring of rings)for(const [lng,y] of ring){
   const x=abs(lng-origin)>180?origin+degrees(lng-origin):lng;
   west=min(west,x);east=max(east,x);north=max(north,y);south=min(south,y);
 }
 return {west,east,north,south};
}
function includesWater(s,x,y){
 const {west,east,south,north}=s.bounds;
 if(y<south||y>north)return false;
 const mid=(west+east)/2;
 if(abs(x-mid)>180)x=mid+degrees(x-mid);
 if(x<west||x>east)return false;
 let inside=false;
 for(const ring of s.rings){
   let [a,b]=ring[ring.length-1];
   if(abs(a-mid)>180)a=mid+degrees(a-mid);
   for(let [c,d] of ring){
     if(abs(c-mid)>180)c=mid+degrees(c-mid);
     if((b>y)!==(d>y)&&x<(c-a)*(y-b)/(d-b)+a)inside=!inside;
     a=c;b=d;
   }
 }
 return inside;
}
function formatPoint(x,y,n=3){
 return abs(y).toFixed(n)+'° '+(y<0?'S':'N')+'  /  '+abs(x).toFixed(n)+'° '+(x<0?'W':'E');
}
function pointAt(px,py){
 const x=(px-cx)/(scale*zoom),y=(cy-py)/(scale*zoom);
 if(x*x+y*y>=1)return null;
 const z=Math.sqrt(1-x*x-y*y);
 return [wrap(lon+Math.atan2(x,z*cos(lat)-y*sin(lat)))/rad,Math.asin(clamp(y*cos(lat)+z*sin(lat),-1,1))/rad];
}
function onGlobe([x,y]){
 const a=x*rad-lon,b=y*rad,z=cos(b)*cos(a);
 if(z*cos(lat)+sin(b)*sin(lat)<=0)return null;
 return [cx+scale*zoom*cos(b)*sin(a),cy-scale*zoom*(sin(b)*cos(lat)-z*sin(lat))];
}
// Keep the selected ground coordinate under the cursor during wheel and pinch zoom.
let anchor=null;
function followAnchor(){
 if(!anchor)return;
 const {px,py,point:[a,b]}=anchor;
 const x=(px-cx)/(scale*zoom),y=(cy-py)/(scale*zoom);
 const z2=1-x*x-y*y;
 if(z2<=0||abs(x)>=cos(b*rad)){anchor=null;return}
 const z=Math.sqrt(z2);
 lat=clamp(Math.asin(clamp(sin(b*rad)/hypot(y,z),-1,1))-Math.atan2(y,z),-1.54,1.54);
 lon=wrap(a*rad-Math.atan2(x,z*cos(lat)-y*sin(lat)));
 if(abs(target-zoom)<.0001)anchor=null;
}

let speciesSearch=[],catalog=[],pending=null,pick=null,extraMap=null,regionRequest=null,regionTimer=0;
const normalizeName=t=>t.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim().replace(/\s+/g,' ');
function initWorld(rows,shores,depths){
 for(const s of data){
   s.rings=shores[s.id];s.bounds=boundsFor(s.rings,s.x);
   s.depth=depths[s.id].Depth_avg;s.volumeSource=depths[s.id].Vol_src;s.lakeId=depths[s.id].Hylak_id;
   s.anchor=[s.x,s.y];s.source='HydroLAKES';s.interval=s.i===0?50:100;
 }
 catalog=rows.map(s=>{
   s.bounds=boundsFor(s.rings,s.anchor[0]);
   if(s.demo){
     const local=data.find(d=>d.id===s.demo);
     s.aliases.push(s.name,local.country);
     if(s.demo==='kinneret')s.aliases.push('Кинерет','Киннерет','כנרת','Tiberias');
     Object.assign(s,local);
   }
   s.search=normalizeName([s.name,...s.aliases].join(' '));
   s.source=s.demo?'HydroLAKES':'Natural Earth';
   return s;
 });
 // Search the same named stations as the card. Never infer a station from proximity.
 Promise.all([AlgaDocAlgae.load('species'),AlgaDocAlgae.load('taxa')]).then(([db,taxa])=>{
   const names=Object.fromEntries(Object.entries(taxa).map(([k,t])=>[k,t.name]));
   speciesSearch=db.stations.map(row=>AlgaDocAlgae.stationEstimate(row,db.issued,names)).filter(Boolean)
     .sort((a,b)=>Number(b.elevated)-Number(a.elevated)||a.name.localeCompare(b.name))
     .map(v=>({...v,terms:normalizeName([v.name,v.country,v.location,v.medium,...v.list.map(x=>x.name)].join(' '))}));
   if($('query').value.trim()&&!chosen)searchWorld();
 }).catch(()=>{/* Missing station data should not prevent a lake or coordinate search. */});
 $('query').oninput=searchWorld;
 $('clear').onclick=()=>{clearSearch();$('query').focus()};
 $('search').onsubmit=e=>{
   e.preventDefault();
   const first=$('matches').querySelector('button');
   if(first&&(!first.dataset.weak||!nameRequest))first.click();
   else if(nameRequest)submitWhenReady=true;
 };
 $('cancel').onclick=cancelPick;
 $('signal').onclick=()=>{showStatus=!showStatus;updateStatus()};
 window.addEventListener('offline',()=>{if(pending){cancelPick();offlineMessage()}});
}
let nameTimer,nameRequest,submitWhenReady=false;
// Match the additional observation stations to their actual mapped lake. Use
// the observation coordinates for live checks, not the atlas label position.
function initExplore(samples){
 const candidates=[
   ['titicaca',78,'Lake Titicaca','Bolivia · Peru',32,49],
   ['malawi',18,'Lake Malawi','Malawi · Mozambique · Tanzania',51,44],
   ['taupo',1698,'Lake Taupō','New Zealand',-24,50]
 ];
 for(const [id,lakeId,name,country,dx,dy] of candidates){
   const req=samples.find(row=>row.request.reservoir_id===id)?.request;
   if(!req)continue;
   const {lon:x,lat:y}=req,feature=catalog.find(f=>!f.demo&&includesWater(f,x,y));
   if(!feature)continue;
   const {west,east,north,south}=feature.bounds,ratio=cos(y*rad);
   const project=([lng,lat])=>((lng-west)*ratio*100).toFixed(1)+','+((north-lat)*100).toFixed(1);
   const profile={w:(east-west)*ratio*100,h:(north-south)*100,d:feature.rings.map(r=>'M'+r.map(project).join('L')+'Z').join('')};
   exploreSites.push({id,lakeId,name,country,x,y,lon:x*rad,lat:y*rad,dx,dy,i:exploreSites.length,profile,
     previewFeature:{...feature,lakeId,name,country}});
 }
}
function stopSearch(){clearTimeout(nameTimer);nameRequest?.abort();nameRequest=null;submitWhenReady=false}
function clearSearch(){$('query').value='';searchWorld()}
function searchWorld(){
 stopSearch();
 const text=normalizeName($('query').value),node=$('matches');
 node.replaceChildren();
 $('list').hidden=monitor.onlySaved||!!text;node.hidden=$('clear').hidden=!text;
 if(!text)return;
 function entry(name,point,select){
   const btn=document.createElement('button'),title=document.createElement('b'),sub=document.createElement('small');
   title.textContent=name;sub.textContent=typeof point==='string'?point:formatPoint(...point);
   btn.className='site';btn.append(title,sub);btn.onclick=()=>{stopSearch();$('query').blur();select()};
   node.append(btn);return btn;
 }
 const coord=text.match(/^([+-]?\d+(?:\.\d+)?)°?\s*[,;\s]\s*([+-]?\d+(?:\.\d+)?)°?$/);
 if(coord&&abs(+coord[1])<=90&&abs(+coord[2])<=180){
    const point=[+coord[2],+coord[1]];
    entry('Open coordinates',point,()=>selectPoint(point,null,true));
    if(location.protocol!=='file:'&&abs(point[1])<=85)entry('Check coastal waters',point,()=>AlgaDocCoastal.point(...point));
    return;
 }
 for(const s of AlgaDocCoastal.sites()){
   if(text.length>=3&&normalizeName(s.name+' '+s.sea).includes(text))
     entry(s.name+' · Coastal waters',[s.lon,s.lat],()=>AlgaDocCoastal.open(s.id));
 }
 const parts=text.split(' ').filter(w=>!['lake','озеро','אגם','lago'].includes(w));
 const found=new Set();
 if(text.length>=3&&parts.length)for(const s of speciesSearch){
   if(!parts.every(w=>w==='species'||s.terms.includes(w)))continue;
   const key=s.name+' · '+s.country;
   if(found.has(key))continue;
   found.add(key);
   const caption=(s.medium==='sea'?'Sea':'Lake')+' · '+(s.elevated?'Bloom indicator':'Seasonal species')+' ↗';
   const btn=entry(key,caption,()=>location.assign('AlgaDoc-bloom.html?site='+encodeURIComponent(s.site)));
   btn.dataset.species=s.site;
 }
 const matches=catalog.filter(s=>s.name&&(parts.length?parts:[text]).every(w=>s.search.includes(w)));
 matches.sort((a,b)=>Number(b.search.startsWith(text))-Number(a.search.startsWith(text))||a.name.length-b.name.length);
 for(const s of matches.slice(0,24)){
   const btn=entry(s.name,s.anchor,()=>selectPoint(s.anchor,s,true));
   if(/^[a-z ]+$/.test(text)&&parts.length&&parts.every(w=>!normalizeName(s.name).includes(w)))btn.dataset.weak='true';
 }
 const tip=document.createElement('p');
 const help=()=>{tip.textContent=coord?'Latitude must be within ±90° and longitude within ±180°.':'No matches. Try another name or enter coordinates.'};
 if(!node.childElementCount){help();node.append(tip)}
 if(!coord&&text!=='species'&&text.length>=3&&matches.length<10&&navigator.onLine&&/\p{L}/u.test(text)&&!matches.some(s=>s.demo)){
   tip.textContent='Searching…';
   const ctrl=nameRequest=new AbortController();
   nameTimer=setTimeout(async()=>{
     const limit=setTimeout(()=>ctrl.abort(),6500);
     try{
       const more=await findLakeNames($('query').value,ctrl.signal);
       if(ctrl.signal.aborted)return;
       for(const s of more){
         if(matches.some(other=>includesWater(other,...s.anchor)))continue;
         const btn=entry(s.name+(s.country?' · '+s.country:''),s.anchor,()=>selectPoint(s.anchor,null,true));
         const other=node.querySelector('[data-weak]');if(other)node.insertBefore(btn,other);
       }
     }catch{}finally{
       clearTimeout(limit);
       if(ctrl===nameRequest){
         nameRequest=null;
         const btn=node.querySelector('button');
         if(btn){tip.remove();if(submitWhenReady)btn.click()}else help();
       }
     }
   },420);
 }
}
function notice(text,label,action){
 const box=$('notice'),btn=$('action');
 box.querySelector('span').textContent=text;
 btn.hidden=!action;btn.textContent=label||'';btn.onclick=action||null;
 box.classList.toggle('busy',!!pending);box.hidden=false;
}
function cancelPick(){
 clearTimeout(tapTimer);
 pending?.abort();pending=null;pick=null;
 $('notice').hidden=$('target').hidden=true;
}
function offlineMessage(){notice('Offline. Only saved lakes are available.','Show lakes',()=>{cancelPick();clearSearch()})}
function stopRegion(){
 if(regionRequest&&!chosen)updateSource(null);
 clearTimeout(regionTimer);regionTimer=0;regionRequest?.abort();regionRequest=null;
}
function drawPicker(){
 const marker=$('target'),pos=pick&&onGlobe(pick);
 marker.hidden=!pos||!!chosen;
 if(pos){marker.style.left=pos[0]+'px';marker.style.top=pos[1]+'px'}
}
function queueRegion(){
 if(regionTimer)return;
 if(zoom<3||chosen||pending||regionRequest||touch.size||!navigator.onLine)return;
 // The camera is already covered by a full-resolution local image.
 if(atlasNavigation.detail()?.texture&&zoom<100)return;
 if(extraMap&&abs(wrap(lon-extraMap.x*rad))<.13*extraMap.w*rad&&abs(lat-extraMap.y*rad)<.13*extraMap.h*rad&&zoom/extraMap.zoom<1.7&&zoom/extraMap.zoom>.72)return;
 regionTimer=setTimeout(async()=>{
   stopRegion();
   const q=regionRequest=new AbortController(),x=lon/rad,y=lat/rad;
   const w=min(355,width*1.46/(rad*scale*zoom*cos(lat))),h=min(179,height*1.39/(rad*scale*zoom));
   const south=max(-90,y-h/2),north=min(90,y+h/2);
   const geo={west:x-w/2,east:x+w/2,south,north};
   const requestZoom=zoom;
   $('byline').textContent='Loading imagery…';
   try{
     const map=await loadImagery(geo,Math.round(clamp(width*1.3,850,1800)),Math.round(clamp(height*1.2,800,1350)),q.signal);
     if(q.signal.aborted||chosen)return;
     putTexture('detail',map.image);
     extraMap={x,y:(north+south)/2,w,h:north-south,zoom:requestZoom,source:map.source};
     $('byline').textContent=map.source;wake();
   }catch{
     if(!q.signal.aborted&&!chosen)$('byline').textContent='Detail unavailable';
   }finally{if(regionRequest===q)regionRequest=null}
 },115);
}
// Keep only the shoreline and elevation of followed remote sites on this
// device. Observation freshness is handled separately from map availability.
async function savedTerrain(site,action='read'){
 if(!window.caches||location.protocol==='file:')return;
 try{
   const cache=await caches.open('AlgaDoc-terrain-v1');
   const path='/saved-terrain/'+encodeURIComponent(streams.key(site));
   if(action==='delete')return await cache.delete(path);
   if(action==='save'){
     if(!site.shoreFeature||!site.elevation)return;
     const payload={lake:site.shoreFeature,dem:Array.from(site.elevation)};
     await cache.put(path,new Response(JSON.stringify(payload)));
     return;
   }
   const hit=await cache.match(path);
   if(!hit)return;
   const {lake,dem}=await hit.json();
   if(lake?.lakeId===site.lakeId&&lake.rings?.length&&dem?.length===POINTS*POINTS)
     return {lake,dem:Int16Array.from(dem)};
 }catch{} // Browsers may disable storage or evict a cached map.
}
// Do not cross-wire responses when a second lake is selected during a request.
async function selectPoint(point,feature=null,precise=false,station=null){
 if(!isReady||chosen)return;
 cancelPick();stopRegion();stopSearch();vx=vy=0;anchor=null;target=zoom;
 const [x,y]=point;
 const saved=data.find(s=>s.id===feature?.demo||includesWater(s,x,y));
 if(saved){
   // Reuse the terrain mesh, preserving the exact station requested by the user.
   if(precise&&!feature?.demo&&(x!==saved.x||y!==saved.y)){
     focusLake({...saved,x,y,anchor:point,custom:true,item:null,pin:null});
   }else focusLake(saved);
   return;
 }
 if(station){
   const task=pending=new AbortController();
   const stored=await savedTerrain(station);
   if(task.signal.aborted)return;
   if(stored)return buildLocation(point,stored.lake,stored.dem);
   if(station.previewFeature)return buildLocation(point,station.previewFeature);
   pending=null;
 }
 if(!navigator.onLine){offlineMessage();return}
 if(abs(y)>85){notice('Terrain coverage ends near 85° latitude.');return}
 const coarse=feature||catalog.find(s=>!s.demo&&includesWater(s,x,y));
 pick=point;wake();
 const request=pending=new AbortController();
 const {signal}=request;
 notice('Finding the shoreline…');
 let lake=null,unavailable=false;
 const search=new AbortController(),limit=setTimeout(()=>search.abort(),5500);
 signal.addEventListener('abort',()=>search.abort(),{once:true});
 try{lake=await lookupLake(x,y,search.signal)}
 catch{unavailable=true}
 finally{clearTimeout(limit)}
 if(signal.aborted)return;
 if(lake){
   if(coarse?.name&&(feature||lake.name.startsWith('Lake #')||normalizeName(coarse.name).includes(normalizeName(lake.name))))lake.name=coarse.name;
   lake.bounds=boundsFor(lake.rings,x);
 }else if(coarse)lake=coarse;
 if(!lake&&!precise&&zoom<120){
   pending=null;
   lon=x*rad;lat=y*rad;target=min(320,zoom*6);wake();
   notice(unavailable?'Shoreline service unavailable.':'Select water or open this point.','View terrain',()=>buildLocation(point,null));
   return;
 }
 await buildLocation(point,lake);
}
function siteFor(point,lake){
 const [x,y]=point;
 let a=x,b=y,span=clamp(1.25/(zoom*rad),.028,.25);
 if(lake){
   const {west,east,south,north}=lake.bounds;
   a=degrees((west+east)/2);b=(north+south)/2;
   span=max((east-west)*cos(b*rad),north-south,.009)*1.62;
 }
 // Model coordinates are separate from the requested observation point.
 const d=span/cos(b*rad);
 return {id:'remote',i:-1,x,y,anchor:point,lon:a*rad,lat:b*rad,span:span*rad,
   rings:lake?.rings||[],shoreFeature:lake,source:lake?.source,depth:lake?.depth,volumeSource:lake?.volumeSource,lakeId:lake?.lakeId,name:lake?.name|| (lake?'Unnamed lake':'Map point'),
   country:lake?.country||lake?.source||'Map coordinates',bounds:{west:a-d/2,east:a+d/2,south:b-span/2,north:b+span/2}};
}
async function buildLocation(point,lake,cachedElevation=null){
 stopRegion();
 const s=siteFor(point,lake);
 const request=pending=pending||new AbortController(),{signal}=request;
 if(s.bounds.north>85.0511||s.bounds.south< -85.0511){
   cancelPick();notice('This extent crosses the terrain limit at 85° latitude.');return;
 }
 notice('Loading terrain…');
 try{
   const controller=s.photoRequest=new AbortController();
   signal.addEventListener('abort',()=>controller.abort(),{once:true});
   const photo=navigator.onLine&&location.protocol!=='file:'?loadImagery(s.bounds,1280,1280,controller.signal).catch(()=>null):null;
   let dem=cachedElevation;
   if(!dem){
     const preview=exploreSites.some(site=>site.previewFeature===lake);
     try{
       if(preview&&location.protocol==='file:')throw new Error('Offline shoreline');
       const tileSignal=preview?AbortSignal.any([signal,AbortSignal.timeout(5000)]):signal;
       dem=cleanTerrain(await loadElevation(s.bounds,tileSignal),s.bounds);
     }catch(error){
       if(signal.aborted||!preview)throw error;
       // Use the mapped water mask on a plane when tiles are unavailable.
       // Do not save, label or sample that plane as measured terrain.
       s.outlineOnly=true;
       dem=new Int16Array(POINTS*POINTS);
     }
   }
   if(!s.outlineOnly)s.elevation=dem;
   signal.throwIfAborted();
   dropTerrain(s.id);
   s.imageSource=null;
   putTexture('relief/'+s.id,flatTexture());
   await makeTerrain(s,dem);
   signal.throwIfAborted();
   pending=null;
   focusLake(s);
   if(!cachedElevation&&streams.isFollowing(s))savedTerrain(s,'save');
   const result=await photo;
   if(chosen!==s||controller.signal.aborted)return;
   if(result){
     s.imageSource=result.source;
     putTexture('relief/'+s.id,result.image);
   }else s.imageSource='';
   updateSource(s);wake();
 }catch(error){
   if(signal.aborted)return;
   cancelPick();
   notice('Could not load terrain.','Retry',()=>selectPoint(point,lake,true));
 }
}
function flatTexture(){
 const src=document.createElement('canvas');src.width=src.height=2;
 const ctx=src.getContext('2d');ctx.fillStyle='#697268';ctx.fillRect(0,0,2,2);return src;
}
function dropTerrain(id){
 const mesh=meshes[id];if(!mesh)return;
 gl.deleteVertexArray(mesh.vao);
 for(const buffer of mesh.buffers)gl.deleteBuffer(buffer);
 for(const key of ['relief/'+id,'shore/'+id,'depth/'+id]){if(images[key])gl.deleteTexture(images[key]);delete images[key]}
 delete meshes[id];
}


// Encode fill in R and approximate distance to the shoreline in G. Distance
// is in 1024px texture space, so the bands move with the actual lake.
function shoreTexture(site){
 const canvas=document.createElement('canvas'),n=1024;
 canvas.width=canvas.height=n;
 const ctx=canvas.getContext('2d',{willReadFrequently:true});
 ctx.fillStyle='black';ctx.fillRect(0,0,n,n);
 ctx.beginPath();
 for(const ring of site.rings){
   ring.forEach(([x,y],i)=>{
     const u=n*(.5+wrap(x*rad-site.lon)*cos(site.lat)/site.span),v=n*(.5-(y*rad-site.lat)/site.span);
     if(i)ctx.lineTo(u,v);else ctx.moveTo(u,v);
   });
   ctx.closePath();
 }
 ctx.fillStyle='red';ctx.fill('evenodd');
 // Blue carries the dashed shore plus the single illustrated demo area.
 // Additive compositing preserves the land/water mask and island holes.
 ctx.globalCompositeOperation='lighter';
 ctx.strokeStyle='rgb(0,0,76)';ctx.lineWidth=5;ctx.setLineDash([7,5]);ctx.stroke();
 if(site.id==='garda'){
   ctx.beginPath();
   for(const [x,y] of [[10.557,45.504],[10.565,45.54],[10.606,45.568],[10.643,45.563],[10.666,45.551],[10.686,45.54],[10.709,45.513],[10.708,45.482],[10.674,45.475],[10.63,45.499],[10.599,45.51]]){
     ctx.lineTo(n*(.5+wrap(x*rad-site.lon)*cos(site.lat)/site.span),n*(.5-(y*rad-site.lat)/site.span));
   }
   ctx.closePath();ctx.fillStyle='blue';ctx.fill();
 }
 const raster=ctx.getImageData(0,0,n,n),p=raster.data,d=new Float32Array(n*n).fill(44);
 for(let y=1;y<n-1;y++)for(let x=1,i=y*n+1;x<n-1;x++,i++){
   const w=p[i*4]>127;
   if((p[i*4-4]>127)!==w||(p[i*4+4]>127)!==w||(p[(i-n)*4]>127)!==w||(p[(i+n)*4]>127)!==w)d[i]=0;
   else d[i]=min(d[i],d[i-n]+1,d[i-1]+1,d[i-n-1]+1.414,d[i-n+1]+1.414);
 }
 for(let y=n-2;y>0;y--)for(let x=n-2,i=y*n+x;x>0;x--,i--){
   d[i]=min(d[i],d[i+n]+1,d[i+1]+1,d[i+n+1]+1.414,d[i+n-1]+1.414);
 }
 for(let i=0;i<d.length;i++)p[i*4+1]=d[i]*255/44;
 ctx.putImageData(raster,0,0);
 return {canvas,pixels:p};
}

function updateSource(s){
 const remote=s?.i===-1;
 const sat=document.querySelector('[data-layer="0"]');
 sat.disabled=remote&&!s.imageSource;
 sat.title=sat.disabled?(s.imageSource===null?'Loading satellite image':'Satellite imagery unavailable'):'';
 if(sat.disabled&&layer===0){layer=s.outlineOnly?6:1;updateLayer()}
 $('byline').textContent=remote?((s.imageSource??'Loading image…')||'Terrain only')+' · Mapzen':
   s?(s.i===4?'NASA GIBS · Mapzen':'EOX · Copernicus 2016 · Mapzen'):
   extraMap&&target>=3?extraMap.source:'NASA Earth Observatory';
 if(s?.outlineOnly)$('byline').textContent=(s.imageSource?s.imageSource+' · ':'')+'Natural Earth · Shoreline';
 if(s&&layer===5)$('byline').textContent=s.i===0?'UFZ · Reference level −210 m':'GLOBathy · Modelled depths';
}
function positionTag(){
 const el=$('tag');
 el.hidden=!(chosen&&el.dataset.on==='yes'&&phase>.94&&showStatus&&layer!==5);
 if(el.hidden)return;
 // Find the top of the projected lake. Anchoring to the centre meridian
 // would place labels over curved lakes such as Garda and Baikal.
 let reach=0,left=cx;
 const c=cos(yaw),sn=sin(yaw),tilt=cos(pitch),near=sin(pitch)*.22;
 for(const ring of chosen.rings){
   for(const [x,y] of ring){
     const u=wrap(x*rad-chosen.lon)*cos(chosen.lat)/chosen.span,v=(chosen.lat-y*rad)/chosen.span;
     const a=c*u-sn*v,b=sn*u+c*v;
     const size=spanPx*zoomLocal/(1.-b*near);
     if(-b*tilt*size>reach){reach=-b*tilt*size;left=cx+a*size}
   }
 }
 const length=small.matches?23:clamp(height*.055,29,65);
 if(left<(small.matches?64:width*.32+64)||left>width-72){el.hidden=true;return}
 el.style.left=left+'px';
 const anchorY=cy-reach;
 const targetY=Math.max(small.matches?(height<=660?78:height<760?87:95):(height<530?84:128),anchorY-length);
 if(targetY>anchorY-8){el.hidden=true;return}
 el.style.top=targetY+'px';
 el.style.setProperty('--lead',(anchorY-targetY)+'px');
 el.style.opacity=smooth(.94,1,phase);
}
function updateStatus(){
 $('signal').setAttribute('aria-pressed',String(showStatus));
 $('signal').querySelector('b').textContent=showStatus?'On':'Off';
 $('slash').style.display=showStatus?'none':'';
 signalIn=reduced.matches?1:0;
 wake();
}

// Same water-plane projection as the GPU and the depth probe. A button is a
// touch target, not a polygon purporting to show the area of a water change.
function positionStation(){
 const el=$('station'),s=chosen;
 // A sample marker belongs to Water. The overview uses just the shoreline status dot.
 el.hidden=!(s&&phase>.94&&layer!==5&&el.classList.contains('active')&&el.dataset.on==='yes');
 if(el.hidden)return;
 const u=wrap(s.x*rad-s.lon)*cos(s.lat)/s.span,v=(s.lat-s.y*rad)/s.span;
 const a=cos(yaw)*u-sin(yaw)*v,b=sin(yaw)*u+cos(yaw)*v;
 const size=spanPx*zoomLocal/(1.-b*sin(pitch)*.22);
 const x=cx+a*size,y=cy+b*size*cos(pitch);
 if(y<72||y>height*(small.matches?.51:.85)||x<width*(small.matches?.04:.32)||x>width-12){el.hidden=true;return}
 el.style.left=x+'px';el.style.top=y+'px';
 const offset=small.matches?64:clamp(width*.055,50,94);
 // Keep the identifier clear of the Kinneret shoreline.
 const lead=s.i===0&&layer===6?max(offset,min(spanPx*zoomLocal*.115+13,width*.22)):offset;
 el.style.setProperty('--station-lead',lead+'px');
 el.classList.toggle('reverse',x+lead+76>width);
}
