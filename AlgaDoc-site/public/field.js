'use strict';
// Field geometry is persisted in WGS84. The canvas, measurements and hit
// testing all share the renderer's centre, projection and shoreline rings.
const fieldTools=(()=>{
 const {esc,stamp,num}=monitor;
 const titles={point:'Inspect point',zone:'Draw zone',saved:'Saved on this lake',timeline:'Timeline'};
 let active='',points=[],editing=null,confirmDelete=false,selected=null,previousLayer,dirty=true;
 let marks=[],cachedLake;
 const sameLake=m=>streams.reservoir(m.site)===streams.reservoir(chosen);
 const sampleSite=p=>({...streams.pack(chosen),x:p.x,y:p.y});
 const sampleAt=p=>streams.samples(sampleSite(p))[0];
 const pointValue=p=>num(sampleAt(p)?.value,5);
 const depth=p=>depthValue(chosen,p)||'—';
 function project(p){
   const u=wrap(p.x*rad-chosen.lon)*cos(chosen.lat)/chosen.span,v=(chosen.lat-p.y*rad)/chosen.span;
   const a=cos(yaw)*u-sin(yaw)*v,b=sin(yaw)*u+cos(yaw)*v;
   const size=spanPx*zoomLocal/(1.-b*sin(pitch)*.22);
   return [cx+a*size,cy+b*size*cos(pitch)];
 }
 function polygonArea(vertices){
   const p=vertices[0];
   if(!p)return 0;
   // Spherical trapezoids, km². Unwrap each edge at the antimeridian.
   let area=0,a=vertices.at(-1);
   for(const b of vertices){
     area+=wrap(rad*(b.x-a.x))*(sin(rad*a.y)+sin(rad*b.y));a=b;
   }
   return abs(area)*6371**2/2;
 }
 const km=points=>{
   const n=polygonArea(points);
   return n<.01?Math.round(n*1e6)+' m²':n.toFixed(n<1?3:2)+' km²';
 };
 function intersects(a,b,c,d){
   const side=(p,q,r)=>(q.x-p.x)*(r.y-p.y)-(q.y-p.y)*(r.x-p.x);
   if(max(a.x,b.x)<min(c.x,d.x)||max(c.x,d.x)<min(a.x,b.x)||
      max(a.y,b.y)<min(c.y,d.y)||max(c.y,d.y)<min(a.y,b.y))return false;
   return side(a,b,c)*side(a,b,d)<=0&&side(c,d,a)*side(c,d,b)<=0;
 }
 function check(vertices,closed){
   const n=vertices.length;
   if(n<2)return '';
   const local=(x,y)=>({x:degrees(x-chosen.lon/rad),y});
   const path=vertices.map(v=>local(v.x,v.y));
   const edges=closed?n:n-1;
   const i=edges-1,a=path[i],b=path[(i+1)%n];
   if(hypot(b.x-a.x,b.y-a.y)<.000002)return 'Choose a different position.';
   for(let j=closed?1:0;j<i-1;j++)if(intersects(a,b,path[j],path[j+1]))return 'Edges cannot cross.';
   for(const ring of chosen.rings){
     let c=local(...ring.at(-1));
     for(const xy of ring){
       const d=local(...xy);
       if(intersects(a,b,c,d))return 'Keep all edges inside the water.';
       c=d;
     }
     if(closed){
       let inside=false,v=path.at(-1);
       for(const w of path){
         if((v.y>c.y)!==(w.y>c.y)&&c.x<(w.x-v.x)*(c.y-v.y)/(w.y-v.y)+v.x)inside=!inside;
         v=w;
       }
       if(inside)return 'Draw around the island.';
     }
   }
   if(closed&&polygonArea(vertices)<.000001)return 'Add a corner to form an area.';
   return '';
 }
 function loadPoint(p){
   if(!p)return;
   const s=sampleSite(p);
   streams.history(s);streams.refresh(s,'water');
   prepareDepth(chosen);
 }
 // Reuse the same cached grid used for Depth. Large raster downloads
 // still require confirmation and an unavailable depth never blocks a save.
 async function prepareDepth(s){
   if(!canShowDepth(s)||s.bathy||s.fieldDepth||s.depthRequest)return;
   const ctrl=s.fieldDepth=new AbortController();
   const timer=setTimeout(()=>ctrl.abort(),75000);
   try{
     s.largeDepth=await modelDepth(s,ctrl.signal,false);
   }catch{if(!ctrl.signal.aborted)s.depthFailed=true}
   finally{
     clearTimeout(timer);
     if(s===chosen&&s.fieldDepth===ctrl){
       if(active==='point')sampleInfo();
       else if(active==='saved')list();
       wake();
     }
   }
 }
 function tap(p){
   if(active==='timeline')return;
   if(!p){if(active)monitor.toast('Choose a point inside the shoreline.');return}
   const next={x:p.x,y:p.y};
   if(active==='zone'){
     if(points.length>=100)return monitor.toast('This zone has reached 100 vertices.');
     const message=check([...points,next],false);
     if(message)return monitor.toast(message);
     points.push(next);dirty=true;form();wake();return;
   }
   if(active!=='point')open('point');
   points=[next];selected=sampleSite(next);dirty=true;
   loadPoint(next);form();wake();
 }
 function open(tool,existing){
   if(!chosen?.rings.length||direction<0||!(tool in titles))return;
   if(existing?.station)return stationUI.open(sampleSite(existing.points[0]),existing.name,existing.id);
   if(!active){
     previousLayer=layer;
     if(layer!==6||chosen.depthRequest)switchLayer(6);
   }
   timeline.close();clearTimeout(tapTimer);
   active=tool;editing=existing?.id||null;confirmDelete=false;dirty=true;
   points=existing?.points.slice()||[];selected=null;
   $('atlas').dataset.tool=active;
   $('hint').textContent=active==='timeline'?'Drag to rotate · Esc to close':active==='zone'?'Click water to add vertices · Esc to close':'Click water to inspect · Esc to close';
   $('fieldPane').hidden=false;
   $('fieldTitle').textContent=editing?(active==='point'?'Saved point':'Edit zone'):titles[active];
   $('detail').scrollTop=0;
   $('fieldBar').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.tool===active));
   $('editor').replaceChildren();
   if(active==='timeline')timeline.open();
   else if(active==='saved'){
     list();for(const m of current())if(m.kind==='point')loadPoint(m.points[0]);
   }else{
     if(active==='point'&&points[0])selected=sampleSite(points[0]);
     form(existing?.name);
     if(selected){loadPoint(points[0]);sampleInfo()}
   }
   wake();
 }
 function close(){
   if(!active)return;
   timeline.close();active='';points=[];selected=editing=null;dirty=true;
   delete $('atlas').dataset.tool;$('fieldPane').hidden=true;$('editor').replaceChildren();
   $('fieldBar').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',false));
   $('detail').scrollTop=0;
   if(chosen&&layer!==previousLayer&&direction>=0)switchLayer(previousLayer);
   if(chosen)updateLayer();
   wake();
 }
 const current=()=>streams.state.marks.filter(sameLake);
 function sampleInfo(){
   if(!selected||!$('sampleInfo'))return;
   const p=points[0],s=streams.get(selected),latest=sampleAt(p);
   if($('loadDepth'))$('loadDepth').hidden=!!chosen.bathy;
   const source=latest?stamp(latest.observed_at)+' UTC':s.busy.water||s.busy.history?'Checking Sentinel-2…':'No sample here';
   const note=streams.waterNote(selected);
   $('sampleInfo').innerHTML='<div class="coord mono">'+esc(formatPoint(p.x,p.y,5))+'</div>'+
     '<div class="meter"><div><small>Water depth</small><strong>'+esc(!chosen.bathy&&chosen.fieldDepth&&!chosen.depthFailed&&!chosen.largeDepth&&!chosen.fieldDepth.signal.aborted?'Loading…':depth(p))+'</strong></div><div><small>NDCI · 100 × 100 m</small><strong>'+pointValue(p)+'</strong></div></div>'+
     '<div class="field-note">'+(note?esc(note)+' ':'')+(latest?esc(source)+' · Sentinel-2'+(s.failed.water||s.water?.mode!=='live'||!s.water.observations.includes(latest)?' · Saved':''):note?'':esc(source))+
     (!streams.service&&!latest?' · Offline archive':'')+'</div>';
 }
 function form(name){
   const zone=active==='zone',n=points.length;
   const label=name??$('markName')?.value??'';
   const invalid=zone&&n>=3?check(points,true):'';
   const hint=!n?(zone?'Click at least three places on the water to outline your zone.':'Click the water to sample a location. You can save several points and compare them.'):
     zone?(invalid||(n<3?'Choose '+(3-n)+' more '+(n===1?'vertices.':'vertex.'):'The last edge closes automatically.')):'';
   const empty=zone?'Zone':'Point';
   const taken=new Set(current().map(m=>m.name));
   let i=1,defaultName;
   do{defaultName=empty+' '+String(i++).padStart(2,'0')}while(taken.has(defaultName));
   $('editor').innerHTML=(hint?'<div class="field-note">'+hint+'</div>':'')+
     (zone?'<div class="zone-info"><span>'+n+' vertices'+(n>2&&!invalid?' · ≈ '+km(points):'')+'</span><button id="undoVertex" '+(n?'':'disabled')+'>Undo</button></div>':'<div id="sampleInfo"></div>')+
     (n?'<form id="saveMark"><input id="markName" autocomplete="off" aria-label="Name" maxlength="64" placeholder="'+defaultName+'" value="'+esc(label)+'"><button class="solid" '+(invalid||zone&&n<3?'disabled':'')+'>'+(editing?'Update':'Save '+active)+'</button></form>':'')+
     (editing?'<button id="removeMark">Delete '+active+'</button>':'')+
     (n&&!zone?'<button id="trackPoint" class="field-action">Monitor this point ↗</button>':'')+
     (n&&!zone?'<button id="archivePoint" class="field-action" aria-haspopup="dialog">Sentinel-2 archive ↗</button>':'')+
     (!n&&!zone?'<button id="stationPoint" class="field-action">Use lake station ↗</button>':'')+
     (n&&!zone&&!chosen.bathy&&canShowDepth(chosen)?'<button id="loadDepth" class="field-action">Open depth map ↗</button>':'');
   if(zone)$('undoVertex').onclick=()=>{points.pop();dirty=true;form();wake()};
   else sampleInfo();
   if($('loadDepth'))$('loadDepth').onclick=()=>{previousLayer=6;close();switchLayer(5)};
   if($('trackPoint'))$('trackPoint').onclick=()=>stationUI.open(selected,$('markName').value.trim()||defaultName,editing);
   if($('archivePoint'))$('archivePoint').onclick=()=>satelliteHistory.open(selected);
   if($('stationPoint'))$('stationPoint').onclick=()=>{
     if(includesWater(chosen.shoreFeature||chosen,chosen.x,chosen.y))tap(chosen);
     else monitor.toast('Select a point within the shoreline.');
   };
   if(n)$('saveMark').onsubmit=e=>{
     e.preventDefault();
     if(invalid||zone&&n<3)return;
     const mark={id:editing||crypto.randomUUID(),site:streams.pack(chosen),kind:active,points,
       name:$('markName').value.trim()||defaultName};
     const all=streams.state.marks;
     if(editing&&!all.some(m=>m.id===editing))return monitor.toast('This item has been deleted.');
     streams.state.marks=[mark,...all.filter(m=>m.id!==mark.id)];
     commit();
   };
   if(editing)$('removeMark').onclick=()=>{
     if(!confirmDelete){confirmDelete=true;$('removeMark').textContent='Confirm deletion';return}
     streams.state.marks=streams.state.marks.filter(m=>m.id!==editing);commit();
   };
 }
 function commit(){
   const ok=streams.save();monitor.index();open('saved');
   if(!ok)monitor.toast('Browser storage unavailable. Check the sync status.');
 }
 function list(){
   const all=current(),pins=all.filter(m=>m.kind==='point'),zones=all.filter(m=>m.kind==='zone');
   const row=m=>{
     const p=m.points[0],sample=sampleAt(p);
     const date=sample?stamp(sample.observed_at)+' UTC':streams.get(sampleSite(p)).busy.water?'Loading…':'No sample';
     return '<button class="field-row" data-mark="'+esc(m.id)+'"><span><b>'+esc(m.name)+'</b><small>'+esc(m.kind==='zone'?m.points.length+' vertices':date)+'</small></span>'+
       (m.kind==='point'?'<span>'+esc(depth(p).replace(' · Model',''))+'</span><span>'+pointValue(p)+'</span>':'<span>≈ '+km(m.points)+'</span>')+'</button>';
   };
   $('editor').innerHTML=(pins.length?'<div class="field-row mono"><span>Point · UTC</span><span>Depth</span><span>NDCI</span></div>'+pins.map(row).join(''):'')+
     (zones.length?'<div class="zone-list"><div class="field-row mono"><span>Zone</span><span>Area</span></div>'+zones.map(row).join('')+'</div>':'')+
     (all.length?'':'<div class="field-note">Save points to compare their depth and latest available samples. Outline a zone to measure its area.</div>')+
     '<div class="field-bottom"><button data-tool="point">+ Point</button><button data-tool="zone">+ Zone</button><small id="storageState">'+esc(workspace.status)+'</small></div>';
 }
 function changed(s,type){
   if(!active||!chosen)return;
   if(active==='timeline')timeline.changed(s,type);
   else if(active==='point'&&selected&&streams.key(selected)===streams.key(s))sampleInfo();
   else if(active==='saved'&&['water','history'].includes(type))list();
 }
 function restored(){dirty=true;if(active==='saved')list();wake()}
 function render(){
   const svg=$('sketch');
   const visible=chosen&&phase===1&&!direction&&layer===6&&active!=='timeline';
   svg.style.display=visible?'block':'none';
   timeline.position();
   if(!visible)return;
   if(cachedLake!==chosen||dirty){
     marks=current().filter(m=>m.id!==editing);
     if(points.length)marks.push({points,kind:active});
     svg.replaceChildren();
     for(const m of marks){
       const g=document.createElementNS(svg.namespaceURI,'g');
       if(m.id)g.dataset.mark=m.id;else g.classList.add('draft');
       g.innerHTML=m.kind==='zone'?'<polygon/>'+(!m.id?m.points.map(()=>'<circle r="3"/>').join(''):''):
         '<circle r="7"/><path d="M0 -14V-4M0 4v10M-14 0h10M4 0h10"/><circle class="core" r="2"/>';
       svg.append(g);
     }
     cachedLake=chosen;dirty=false;
   }
   marks.forEach((m,i)=>{
     const el=svg.children[i],path=m.points.map(project);
     if(m.kind==='point')el.setAttribute('transform','translate('+path[0]+')');
     else{
       el.firstChild.setAttribute('points',path.join(' '));
       if(!m.id)path.forEach((p,j)=>el.children[j+1].setAttribute('transform','translate('+p+')'));
     }
   });
 }
 function init(){
   document.addEventListener('click',e=>{
     const b=e.target.closest('[data-tool]:not(#atlas),[data-mark]');
     if(!b)return;
     if(b.dataset.mark){const m=current().find(m=>m.id===b.dataset.mark);if(m)open(m.kind,m)}
     else if(active===b.dataset.tool)close();else open(b.dataset.tool);
   });
   $('exitField').onclick=close;
   timeline.init();
 }
 return {init,render,tap,close,open,changed,restored,project,get active(){return active}};
})();
