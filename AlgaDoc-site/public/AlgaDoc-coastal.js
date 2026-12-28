'use strict';
// This panel has its own coordinates and observations. It never requests lake scores.
const AlgaDocCoastal=(()=>{
 const by=id=>document.getElementById(id), el=id=>by('co-'+id);
 const dialog=document.createElement('dialog');
 dialog.id='coastal';
 dialog.setAttribute('aria-label','Coastal waters');
 dialog.innerHTML=
  '<div class="co-top"><div><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 8q2.5-3 5 0t5 0 5 0 5 0M2 13q2.5-3 5 0t5 0 5 0 5 0M2 18q2.5-3 5 0t5 0 5 0 5 0"/></svg>Coastal waters</div>'+
  '<button id="co-close" autofocus aria-label="Close coastal waters">×</button></div>'+
  '<div class="co-content"><div class="co-tools">'+
  '<select id="co-sites" aria-label="Saved coastal areas"><option>Loading coastal areas…</option></select>'+
  '<button id="co-pick">Pick on globe</button></div>'+
  '<div id="co-layout" hidden><div class="co-heading"><div><span id="co-sea" class="mono"></span><h2 id="co-name"></h2></div>'+
  '<span class="mono" id="co-mode"></span></div>'+
  '<div class="co-columns"><div class="co-left"><div id="co-map"></div>'+
  '<div class="co-grid-note">9 targets · 400 m apart <span id="co-position"></span></div>'+
  '<form id="co-form" novalidate><label>Latitude<input id="co-lat" type="number" inputmode="decimal" required step="any" min="-85" max="85"></label>'+
  '<label>Longitude<input id="co-lon" type="number" inputmode="decimal" required step="any" min="-180" max="180"></label>'+
  '<button id="co-check">Check area</button></form>'+
  '<p id="co-form-note"></p></div>'+
  '<div class="co-right"><div class="co-date"><b id="co-date"></b><span id="co-valid"></span></div>'+
  '<div id="co-values"><button data-metric="chl"><span>Chlorophyll a</span><strong id="co-chl"></strong> mg/m³</button>'+
  '<button data-metric="tsm"><span>Suspended matter</span><strong id="co-tsm"></strong> g/m³</button></div>'+
  '<div id="co-series"><div class="co-subhead"><span id="co-legend"></span><span id="co-days"></span></div>'+
  '<div id="co-plot" role="group" aria-label="Choose an observation date"></div>'+
  '<div class="co-subhead"><span id="co-start"></span><span>• &nbsp; Gap</span><span id="co-end"></span></div><p id="co-change" aria-live="polite"></p></div>'+
  '<p id="co-coverage"></p><p id="co-empty"></p></div></div></div>'+
  '<p id="co-notice" role="status"></p>'+
  '<div id="co-bottom" hidden><div class="co-source"><span>Sentinel-3 OLCI · Surface estimates</span><button id="co-csv">Download CSV ↓</button></div>'+
  '<p>These readings cannot confirm a bloom, identify a species or predict conditions at an intake.</p>'+
  '<details><summary>Source and coverage</summary><p id="co-receipt"></p><a id="co-scene" rel="noopener" target="_blank"></a>'+
  '<p>AlgaDoc uses one scene per UTC day, preferring the most usable pixels. Values are medians of at least three distinct marine pixels sampled on the grid. Land, inland water, cloud, glint and shoreline flags can leave gaps. A missing day has no accepted reading in this search.</p>'+
  '<p>Contains modified Copernicus Sentinel-3 data. <a href="https://planetarycomputer.microsoft.com/dataset/sentinel-3-olci-wfr-l2-netcdf" target="_blank" rel="noopener">OLCI Level 2 · CHL_NN and TSM_NN ↗</a></p>'+
  '<p>Basemap cropped from Sentinel-2 cloudless by <a href="https://cloudless.eox.at/" target="_blank" rel="noopener">EOX IT Services GmbH</a>, modified Copernicus Sentinel data 2016, <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a>.</p></details>'+
  '<details id="co-taxa"><summary>Taxon reference</summary><div></div></details>'+
  '<details><summary>Climate context</summary><p>NOAA’s Relative Oceanic Niño Index was +2.2 °C for September–November 2026. This preliminary value describes the tropical Pacific. El Niño can shift rainfall and ocean circulation, with different effects along each coast. These satellite readings use no climate adjustment.</p>'+
  '<p><a href="https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/" target="_blank" rel="noopener">NOAA Pacific index ↗</a> &nbsp; <a href="AlgaDoc-operator.html#enso" target="_blank" rel="noopener">2023–24 lake comparison ↗</a></p></details></div></div>';
 document.body.append(dialog);
 const banner=document.createElement('div');
 banner.id='co-picker';banner.hidden=true;
 banner.innerHTML='<span>Zoom in and select a point at sea</span><button>Cancel</button>';
 by('atlas').append(banner);
 const standalone=location.protocol==='file:';
 const DAY=86400000;
 const stamp=d=>new Date(d).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
 const shortDate=d=>new Date(d).toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
 const number=v=>v===0?'0':v<.001?v.toPrecision(2):v.toFixed(v<1?3:2);
 const coords=(y,x)=>Math.abs(y).toFixed(4)+'° '+(y<0?'S':'N')+'  '+Math.abs(x).toFixed(4)+'° '+(x<0?'W':'E');
 const set=(id,value)=>{el(id).textContent=value};
 let sites=[],current=null,selected,metric='chl',request,version=0;
 const key='assets/AlgaDoc-coastal.json';
 async function load(){
   try{
     const archive=window.atlasFiles?.[key]||await (await fetch(key)).json();
     sites=archive.sites.filter(s=>/^[a-z-]+$/.test(s.id)&&valid(s));
   }catch{sites=[]}
   el('sites').replaceChildren(new Option('Saved coastal areas',''));
   for(const s of sites)el('sites').add(new Option(s.name,s.id));
   el('sites').options[0].disabled=true;
   el('sites').disabled=!sites.length;
 }
 function valid(s){
   return s&&Number.isFinite(s.lat)&&Number.isFinite(s.lon)&&Math.abs(s.lat)<=85&&Math.abs(s.lon)<=180&&
     ['ok','partial','no_data'].includes(s.status)&&Array.isArray(s.rows)&&
     Number.isInteger(s.scenes_checked)&&s.scenes_checked>=s.rows.length&&s.scenes_found>=s.scenes_checked&&
     Date.parse(s.end)-Date.parse(s.start)===13*DAY&&Number.isFinite(Date.parse(s.checked_at))&&
     s.rows.every((r,i)=>r.date>=s.start&&r.date<=s.end&&(!i||s.rows[i-1].date>r.date)&&
       /^[a-zA-Z0-9_.-]+$/.test(r.scene)&&Number.isFinite(r.chl)&&r.chl>=0&&Number.isFinite(r.tsm)&&r.tsm>=0&&
       r.total===9&&r.valid>=3&&r.valid<=9);
 }
 const ready=load();
 function stop(){
   version++;
   request?.abort();request=null;
   el('check').disabled=false;
   el('form').removeAttribute('aria-busy');
 }
 function choose(row){
   selected=row;
   set('date',stamp(row.date)+' · UTC');
   set('valid',row.valid+' / 9 pixels');
   set('chl',number(row.chl));set('tsm',number(row.tsm));
   const earlier=current.rows[current.rows.indexOf(row)+1];
   const change=earlier?row[metric]-earlier[metric]:0;
   set('change',earlier?(change>0?'+':change<0?'−':'')+number(Math.abs(change))+
     (metric==='chl'?' mg/m³':' g/m³')+' since '+shortDate(earlier.date)+' · previous reading':'First reading in this period');
   for(const b of el('plot').querySelectorAll('button'))b.setAttribute('aria-pressed',b.dataset.date===row.date);
   set('scene','Scene · '+row.scene+' ↗');
   el('scene').href='https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-3-olci-wfr-l2-netcdf/items/'+encodeURIComponent(row.scene);
 }
 function chart(){
   const {rows,start,end}=current;
   el('plot').replaceChildren();
   const label=metric==='chl'?'Chlorophyll a':'Suspended matter',unit=metric==='chl'?'mg/m³':'g/m³';
   for(const b of dialog.querySelectorAll('[data-metric]'))b.setAttribute('aria-pressed',b.dataset.metric===metric);
   set('legend',label+' · '+unit);
   set('days',rows.length+' / 14 days');
   set('start',shortDate(start));set('end',shortDate(end));
   const max=Math.max(1e-8,...rows.map(r=>r[metric]));
   for(let d=Date.parse(start);d<=Date.parse(end);d+=DAY){
     const date=new Date(d).toISOString().slice(0,10);
     const row=rows.find(r=>r.date===date),bar=document.createElement(row?'button':'span');
     bar.title=stamp(date)+' · '+(row?number(row[metric])+' '+unit:'No usable reading');
     if(row){
       bar.dataset.date=date;
       bar.setAttribute('aria-label',bar.title);
       bar.style.setProperty('--value',Math.max(2,row[metric]/max*100)+'%');
       bar.onclick=()=>choose(row);
     }else bar.setAttribute('aria-hidden','true');
     el('plot').append(bar);
   }
   if(selected)choose(selected);
 }
 function inputs(lat,lon){
   el('lat').value=String(lat);el('lon').value=String(lon);
 }
 function hint(){
   set('form-note',standalone?'Open the local server or the website to check new areas.':'Choose a point on the map or enter coordinates. Check an area offshore for better coverage.');
 }
 function draw(site,mode){
   current=site;selected=site.rows?.[0];
   el('layout').hidden=el('bottom').hidden=false;
   el('sites').value=site.id||'';
   set('sea',site.sea||'Marine observations');set('name',site.name||'Selected area');
   set('position',coords(site.lat,site.lon));set('mode',mode);set('notice','');
   inputs(site.lat,site.lon);hint();
   window.AlgaDocCoastalMap.show(el('map'),site,standalone?null:(y,x)=>{
     inputs(+y.toFixed(6),+x.toFixed(6));draft();
   });
   el('values').hidden=el('series').hidden=el('csv').hidden=el('scene').hidden=!selected;
   set('date','');set('valid','');set('coverage','');set('empty','');set('receipt','');
   if(!site.rows)return;
   const coverage=site.scenes_checked+' of '+site.scenes_found+' returned scenes checked';
   set('coverage',coverage+(site.status==='partial'?' · Partial results':'')+'.');
   set('receipt',stamp(site.start)+' – '+stamp(site.end)+' UTC. Checked '+stamp(site.checked_at)+
     ' at '+new Date(site.checked_at).toISOString().slice(11,16)+' UTC. '+(mode==='Archive'?'Saved archive.':'Up to six recent scenes. Results may be cached for six hours.'));
   if(selected)chart();
   else{
     set('date','No usable marine readings');
     set('empty',site.reason==='dateline'?'The grid crosses the date line. Move it away from 180° longitude.':
       !site.scenes_found?'No scenes returned for this area.':
       'Too few clear marine pixels. Try a point farther offshore.');
     set('valid',shortDate(site.start)+' – '+shortDate(site.end));
   }
 }
 function draft(){
   if(request){
     stop();
     if(!current?.rows)set('mode','Cancelled');
   }
   const p=pointInput();
   if(p&&current&&current.lat===p.lat&&current.lon===p.lon){hint();return}
   set('notice','');
   set('form-note','Press Check area to move the grid. The map and readings still refer to the area above.');
 }
 function pointInput(){
   const lat=el('lat').valueAsNumber,lon=el('lon').valueAsNumber;
   return Math.abs(lat)<=85&&Math.abs(lon)<=180?{lat:+lat.toFixed(6),lon:+lon.toFixed(6)}:null;
 }
 function modal(){
   banner.hidden=true;by('atlas').classList.remove('co-picking');
   if(!dialog.open)dialog.showModal();
   dialog.scrollTop=0;
   el('pick').hidden=standalone||typeof chosen!=='undefined'&&!!chosen;
   el('form').hidden=standalone;
 }
 function link(id){
   // Private coordinates are never written to the address bar.
   if(id||location.hash.startsWith('#coastal'))history.replaceState(null,'',location.pathname+location.search+(id?'#coastal/'+id:''));
 }
 async function open(id){
   stop();modal();
   const run=version;
   await ready;
   if(run!==version||!dialog.open)return;
   const site=id?sites.find(s=>s.id===id):sites[0];
   if(!site){
     el('layout').hidden=el('bottom').hidden=true;
     window.AlgaDocCoastalMap.clear();
     current=null;
     set('notice',id?'Area unavailable. Choose a saved area.':'Saved coastal areas unavailable.');
     return;
   }
   link(site.id);draw(site,'Archive');
 }
 async function check(p){
   if(!p){set('form-note','Enter a latitude from −85 to 85 and a longitude from −180 to 180.');return}
   stop();
   const run=version;
   const same=current&&current.lat===p.lat&&current.lon===p.lon;
   const previous=same&&current.rows?current:null;
   const known=sites.find(s=>s.lat===p.lat&&s.lon===p.lon);
   link(known?.id);
   if(!previous)draw({...p,id:known?.id,name:known?.name,sea:known?.sea},'Checking');
   el('check').disabled=true;el('form').setAttribute('aria-busy','true');
   set('form-note','Checking up to six Sentinel-3 scenes…');
   const ctrl=request=new AbortController();
   const timer=setTimeout(()=>ctrl.abort(),53000);
   try{
     const response=await fetch('/observations/coastal?lat='+p.lat.toFixed(6)+'&lon='+p.lon.toFixed(6),
       {signal:ctrl.signal,cache:'no-store'});
     const result=await response.json();
     if(run!==version||!dialog.open)return;
     if(!response.ok||!valid(result)||result.lat!==p.lat||result.lon!==p.lon)throw Error();
     if(!result.rows.length&&previous?.rows.length){
       set('notice','No usable readings in this check. Keeping the dated results above.');
       hint();
     }else{
       draw({...result,id:known?.id,name:known?.name,sea:known?.sea},'Source check');
       el('sites').value='';
     }
   }catch{
     if(run!==version||!dialog.open)return;
     if(!previous)set('mode','Unavailable');
     set('notice','The source could not be reached. '+(previous?'Keeping the dated results above.':'Retry or choose a saved area.'));
     hint();
   }finally{
     clearTimeout(timer);
     if(run===version){request=null;el('check').disabled=false;el('form').removeAttribute('aria-busy')}
   }
 }
 function point(x,y){
   if(Math.abs(y)>85){banner.querySelector('span').textContent='Select a latitude between 85° S and 85° N';return}
   if(standalone){open();return}
   stop();
   current=null;
   modal();
   check({lat:+y.toFixed(6),lon:+x.toFixed(6)});
 }
 function cancel(){
   banner.hidden=true;by('atlas').classList.remove('co-picking');clearTimeout(tapTimer);
 }
 el('pick').onclick=()=>{
   if(typeof isReady==='undefined'||!isReady||chosen){set('notice','Wait for the globe to load, then try again.');return}
   stop();cancelPick();clearSearch();dialog.close();
   by('atlas').classList.add('co-picking');
   banner.hidden=false;
   banner.querySelector('span').textContent='Zoom in and select a point at sea';
   by('earth').focus();
 };
 banner.querySelector('button').onclick=cancel;
 el('sites').onchange=()=>open(el('sites').value);
 el('form').oninput=draft;
 el('form').onsubmit=e=>{e.preventDefault();check(pointInput())};
 for(const b of dialog.querySelectorAll('[data-metric]'))b.onclick=()=>{metric=b.dataset.metric;chart()};
 el('csv').onclick=()=>{
   const lines=['latitude,longitude,date_utc,chlorophyll_a_mg_m3,suspended_matter_g_m3,usable_pixels,targets,scene_id'];
   for(const r of current.rows)lines.push([current.lat,current.lon,r.date,r.chl,r.tsm,r.valid,r.total,r.scene].join(','));
   const a=document.createElement('a');
   a.download='AlgaDoc-coastal-'+(current.id||'area')+'-'+current.end+'.csv';
   a.href=URL.createObjectURL(new Blob([lines.join('\r\n')+'\r\n'],{type:'text/csv'}));
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
 };
 el('taxa').ontoggle=async()=>{
   const box=el('taxa').querySelector('div');
   if(!el('taxa').open||box.querySelector('select'))return;
   try{
     const path='assets/AlgaDoc-taxa.json';
     const taxa=Object.values(window.atlasFiles?.[path]||await (await fetch(path)).json());
     const marine=r=>r.habitat.split(',').some(v=>['marine','brackish'].includes(v.trim()));
     taxa.sort((a,b)=>Number(marine(b))-Number(marine(a))||a.name.localeCompare(b.name));
     const note=document.createElement('p'),select=document.createElement('select'),profile=document.createElement('p');
     note.textContent=taxa.filter(marine).length+' of '+taxa.length+' taxa have marine or brackish habitat records. No local species observations are linked here.';
     select.setAttribute('aria-label','General taxon reference');
     taxa.forEach((r,i)=>select.add(new Option(r.name,i)));
     select.onchange=()=>{
       const r=taxa[select.selectedIndex];
       profile.textContent=r.group+' · '+r.habitat.replaceAll('_',' ').replaceAll(',',', ')+'. '+r.shape;
     };
     box.replaceChildren(note,select,profile);select.onchange();
   }catch{box.textContent='Reference unavailable.'}
 };
 by('openCoast').onclick=()=>open();
 by('coastHere').onclick=()=>point(chosen.x,chosen.y);
 el('close').onclick=()=>dialog.close();
 dialog.addEventListener('close',()=>{
   if(dialog.open)return;
   stop();link();window.AlgaDocCoastalMap.clear();
 });
 function linked(){
   const m=location.hash.match(/^#coastal(?:\/([a-z-]+))?$/);
   if(m)open(m[1]);else if(dialog.open)dialog.close();
 }
 window.addEventListener('hashchange',linked);
 linked();
 return {sites:()=>sites,open,point,cancel,picking:()=>!banner.hidden};
})();
