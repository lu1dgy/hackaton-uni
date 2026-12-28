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
  '<p class="co-bloom"><a href="AlgaDoc-bloom.html?site=ca-scrippspier">Marine species · California ↗</a> <a href="AlgaDoc-bloom.html?site=port-hacking">Australia ↗</a> <a href="AlgaDoc-bloom.html?site=nokomis">Florida ↗</a></p>'+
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
  '<details id="co-weather"><summary>Surface currents &amp; weather</summary>'+
  '<p>Forecast from the current hour · 7 days at sea and 14 days for weather. Loading sends the map centre to Open-Meteo. Satellite dates stay separate.</p>'+
  '<div class="co-wx-tools"><button id="co-wx-load">Load forecast</button><span id="co-wx-status" role="status"></span></div>'+
  '<div id="co-wx-results" hidden><div class="co-wx-tools"><select id="co-wx-hour" aria-label="Forecast time in UTC"></select>'+
  '<button id="co-wx-csv">Hourly forecast CSV ↓</button></div>'+
  '<dl id="co-wx-metrics"></dl><p id="co-wx-note"></p><p id="co-wx-grid"></p></div>'+
  '<p>Surface currents flow <b>towards</b> the bearing shown. Wind blows <b>from</b> its bearing. Coastal flows can vary within a model grid cell. Confirm conditions at intake depth locally.</p>'+
  '<p>Generated using E.U. Copernicus Marine Service Information · <a href="https://open-meteo.com/en/docs/marine-weather-api" rel="noopener" target="_blank">Open-Meteo Marine ↗</a> '+
  'and <a href="https://open-meteo.com/en/docs/ecmwf-api" rel="noopener" target="_blank">ECMWF IFS via Open-Meteo ↗</a> · '+
  '<a href="https://creativecommons.org/licenses/by/4.0/" rel="noopener" target="_blank">CC BY 4.0</a>.</p></details>'+
  '<div id="co-intake"></div>'+
  '<details id="co-taxa"><summary>Taxon reference &amp; sizes</summary><div></div></details>'+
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
 // The two model grids are independent of each other and of the OLCI pixels.
 // Only an explicit request sends the map coordinates to an external service.
 const weather=(()=>{
   const HOUR=3600000, sea={
     sea_surface_temperature:['°C',-5,55],
     ocean_current_velocity:['m/s',0],ocean_current_direction:['°',0,360]
   }, air={
     temperature_2m:['°C',-100,70],wind_speed_10m:['m/s',0],wind_direction_10m:['°',0,360],
     precipitation:['mm',0],shortwave_radiation:['W/m²',0],cloud_cover:['%',0,100],relative_humidity_2m:['%',0,100]
   };
   const load=el('wx-load'),select=el('wx-hour'),results=el('wx-results');
   const iso=time=>new Date(time).toISOString().slice(0,16);
   let controller,forecast;
   function reset(){
     controller?.abort();controller=null;forecast=null;
     load.disabled=false;load.textContent='Load forecast';
     results.hidden=true;set('wx-status','');set('wx-grid','');set('wx-note','');
     select.replaceChildren();el('wx-metrics').replaceChildren();
   }
   async function read(point,fields,hours,start,signal){
     const marine=fields===sea;
     const params=new URLSearchParams({latitude:point.lat,longitude:point.lon,cell_selection:'sea',
       hourly:Object.keys(fields).join(','),forecast_hours:hours,timezone:'GMT',wind_speed_unit:'ms'});
     if(!marine)params.set('models','ecmwf_ifs');
     const url=marine?'https://marine-api.open-meteo.com/v1/marine':'https://api.open-meteo.com/v1/forecast';
     const response=await fetch(url+'?'+params,{signal,cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer'});
     if(!response.ok)throw Error();
     const {latitude:lat,longitude:lon,hourly,utc_offset_seconds:offset,hourly_units:units}=await response.json();
     if(offset!==0||!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>90||Math.abs(lon)>180||
        !Array.isArray(hourly?.time)||hourly.time.length>hours||units?.time!=='iso8601')throw Error();
     // Reject remote grid matches. The 20 km tolerance also works across the date line.
     const dx=Math.min(Math.abs(lon-point.lon),360-Math.abs(lon-point.lon))*Math.cos(point.lat*Math.PI/180);
     if(111.32*Math.hypot(dx,lat-point.lat)>20)throw Error();
     const rows=new Map();
     for(const [i,t] of hourly.time.entries()){
       const time=Date.parse(t+'Z');
       if(!Number.isFinite(time)||iso(time)!==t||time%HOUR||rows.has(time)||(!i&&Math.abs(start-time)>HOUR))throw Error();
       if(time<start||time>=start+hours*HOUR)continue;
       const row={};
       for(const [name,[unit,min,max=Infinity]] of Object.entries(fields)){
         const values=hourly[name],n=values?.[i];
         if(units[name]===unit&&Array.isArray(values)&&values.length===hourly.time.length&&
            Number.isFinite(n)&&n>=min&&n<=max)row[name]=n;
       }
       if(!row.ocean_current_velocity)delete row.ocean_current_direction;
       if(!row.wind_speed_10m)delete row.wind_direction_10m;
       rows.set(time,row);
     }
     if(![...rows.values()].some(r=>Object.keys(r).length))throw Error();
     const complete=[...rows.values()].filter(r=>Object.keys(fields).every(name=>
       r[name]!=null||(name==='ocean_current_direction'&&r.ocean_current_velocity===0)||
       (name==='wind_direction_10m'&&r.wind_speed_10m===0))).length;
     return {lat,lon,rows,complete,hours};
   }
   function rowAt(t){
     return {...forecast.ocean?.rows.get(t),...forecast.atmosphere?.rows.get(t)};
   }
   function show(){
     const hour=Number(select.value),r=rowAt(forecast.start+hour*HOUR);
     const panel=el('wx-metrics');
     panel.replaceChildren();
     const metric=(label,value)=>{
       const cell=document.createElement('div'),term=document.createElement('dt'),data=document.createElement('dd');
       term.textContent=label;data.textContent=value;
       cell.append(term,data);panel.append(cell);
     };
     const value=(key,digits=1)=>r[key]==null?'—':r[key].toFixed(digits)+' '+(sea[key]||air[key])[0];
     const vector=(key,angle,word)=>value(key,2)+(r[key]>0?' '+word+' '+(r[angle]==null?'—':r[angle]+'°'):'');
     metric('Sea surface',value('sea_surface_temperature'));
     metric('Air · 2 m',value('temperature_2m'));
     metric('Surface current',vector('ocean_current_velocity','ocean_current_direction','to'));
     metric('Wind · 10 m',vector('wind_speed_10m','wind_direction_10m','from'));
     metric('Precipitation · prior hour',value('precipitation',2));
     metric('Sunlight · hourly mean',value('shortwave_radiation',0));
     metric('Cloud cover',value('cloud_cover',0));
     metric('Relative humidity · 2 m',value('relative_humidity_2m',0));
     set('wx-note',(hour>168?'This view requests marine data through day 7 only. ':'')+
       'A dash means unavailable. Hourly values can be interpolated, including sea temperature from 6-hour steps.');
   }
   select.onchange=show;
   load.onclick=async()=>{
     if(!current||controller)return;
     reset();
     const {lat,lon}=current,point={lat,lon};
     const ctrl=controller=new AbortController();
     load.disabled=true;set('wx-status','Loading hourly forecasts…');
     const timer=setTimeout(()=>ctrl.abort(),16000),start=Math.floor(Date.now()/HOUR)*HOUR;
     const [ocean,atmosphere]=await Promise.all([
       read(point,sea,169,start,ctrl.signal).catch(()=>null),
       read(point,air,337,start,ctrl.signal).catch(()=>null)
     ]);
     clearTimeout(timer);
     if(controller!==ctrl)return;
     controller=null;load.disabled=false;
     if(!ocean&&!atmosphere){
       set('wx-status','No usable model data. Check your connection or try another area.');return;
     }
     const fetched=new Date().toISOString();
     forecast={ocean,atmosphere,start,point,fetched};
     load.textContent='Refresh forecast';
     set('wx-status','Retrieved '+fetched.slice(0,16).replace('T',' ')+' UTC.'+
       (!ocean?' Marine model unavailable.':!atmosphere?' Weather model unavailable.':''));
     for(const hour of [0,24,72,168,336]){
       if(hour>168&&!atmosphere)continue;
       select.add(new Option((hour?'+'+hour/24+' d':'Start')+' · '+iso(start+hour*HOUR).replace('T',' ')+' UTC',hour));
     }
     const grid=(label,g)=>g?label+' · '+coords(g.lat,g.lon)+' · '+g.complete+'/'+g.hours+' complete hours':'';
     set('wx-grid',[grid('Ocean grid ≈8 km',ocean),grid('Air grid ≈9 km',atmosphere)].filter(Boolean).join('\n'));
     show();results.hidden=false;
   };
   el('wx-csv').onclick=()=>{
     const {point,start,ocean,atmosphere,fetched}=forecast;
     const keys=Object.keys({...sea,...air});
     const lines=['latitude,longitude,marine_grid_lat,marine_grid_lon,air_grid_lat,air_grid_lon,retrieved_utc,valid_utc,'+
       'marine_source,air_source,'+
       'sst_c,current_m_s,current_to_deg,air_2m_c,wind_10m_m_s,wind_from_deg,precip_previous_hour_mm,shortwave_previous_hour_mean_w_m2,cloud_pct,rh_2m_pct'];
     for(let h=0;h<=(atmosphere?336:168);h++){
       const t=start+h*HOUR,r=rowAt(t);
       lines.push([point.lat,point.lon,ocean?.lat,ocean?.lon,atmosphere?.lat,atmosphere?.lon,
         fetched,iso(t)+'Z',ocean&&h<=168?'Open-Meteo Marine / Copernicus Marine':'',
         atmosphere?'Open-Meteo / ECMWF IFS':'',...keys.map(k=>r[k])].join(','));
     }
     download('AlgaDoc-marine-weather-'+(current.id||'area')+'-'+iso(start).slice(0,10)+'.csv',lines);
   };
   return {reset};
 })();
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
   if(!current||current.lat!==site.lat||current.lon!==site.lon){
     weather.reset();
     el('intake').replaceChildren();
     const opening=el('taxa').querySelector('input');
     if(opening){opening.value='';opening.oninput()}
   }
   if(!el('intake').hasChildNodes()){
     window.AlgaDocIntake?.mount(el('intake'),{type:'sea',id:site.id||null,lat:site.lat,lon:site.lon,name:site.name||'Selected area'});
   }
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
     weather.reset();el('intake').replaceChildren();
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
   download('AlgaDoc-coastal-'+(current.id||'area')+'-'+current.end+'.csv',lines);
 };
 function download(name,lines){
   const a=document.createElement('a');
   a.download=name;
   a.href=URL.createObjectURL(new Blob([lines.join('\r\n')+'\r\n'],{type:'text/csv'}));
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
 }
 el('taxa').ontoggle=async()=>{
   const box=el('taxa').querySelector('div');
   if(!el('taxa').open||box.querySelector('select'))return;
   try{
     const taxa=Object.values(await taxonReference.catalogue());
     const marine=r=>r.habitat.split(',').some(v=>['marine','brackish'].includes(v.trim()));
     taxa.sort((a,b)=>Number(marine(b))-Number(marine(a))||a.name.localeCompare(b.name));
     const note=document.createElement('p'),select=document.createElement('select'),profile=document.createElement('p'),sizes=document.createElement('div');
     const opening=document.createElement('label'),pore=document.createElement('input');
     opening.textContent='Filter opening (µm)';
     Object.assign(pore,{type:'number',min:'0',step:'any',inputMode:'decimal',placeholder:'Optional'});
     opening.append(pore);
     note.textContent=taxa.filter(marine).length+' of '+taxa.length+' taxa have marine or brackish habitat records. No local species observations are linked here.';
     select.setAttribute('aria-label','General taxon reference');
     taxa.forEach((r,i)=>select.add(new Option(r.name,i)));
     select.onchange=pore.oninput=()=>{
       const r=taxa[select.selectedIndex];
       profile.textContent=r.group+' · '+r.habitat.replaceAll('_',' ').replaceAll(',',', ')+'. '+r.shape;
       const valid=pore.validity.valid&&(pore.value===''||pore.valueAsNumber>0);
       pore.setAttribute('aria-invalid',String(!valid));
       sizes.innerHTML=valid?taxonReference.renderSizes(r,pore.valueAsNumber):'<p>Enter an opening greater than zero.</p>';
     };
     box.replaceChildren(note,select,opening,profile,sizes);select.onchange();
   }catch{box.textContent='Reference unavailable.'}
 };
 by('openCoast').onclick=()=>open();
 by('coastHere').onclick=()=>point(chosen.x,chosen.y);
 el('close').onclick=()=>dialog.close();
 dialog.addEventListener('close',()=>{
   if(dialog.open)return;
   stop();weather.reset();el('intake').replaceChildren();current=null;link();window.AlgaDocCoastalMap.clear();
 });
 function linked(){
   const m=location.hash.match(/^#coastal(?:\/([a-z-]+))?$/);
   if(m)open(m[1]);else if(dialog.open)dialog.close();
 }
 window.addEventListener('hashchange',linked);
 linked();
 return {sites:()=>sites,open,point,cancel,picking:()=>!banner.hidden};
})();
