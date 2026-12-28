'use strict';
const lakeOutlook=(()=>{
 const dialog=document.createElement('dialog');
 dialog.id='outlook';
 dialog.autofocus=true;
 dialog.setAttribute('aria-label','AlgaDoc lake outlook');
 dialog.innerHTML='<div class="ol-bar"><button id="ol-home" aria-label="Back to lake catalogue" hidden><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12H4m7-7-7 7 7 7"/></svg>Lakes</button>'+
   '<label class="ol-find"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/></svg><input id="ol-search" type="search" autocomplete="off" placeholder="Lake, country or ID" aria-controls="ol-results" aria-label="Search by lake, country or HydroLAKES ID"></label>'+
   '<button id="ol-close" aria-label="Close outlook"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M19 5 5 19"/></svg></button><div class="ol-search" id="ol-results"></div></div><div id="ol-view" class="ol-content"></div>';
 document.body.appendChild(dialog);
 const el=id=>document.getElementById('ol-'+id), fmt=(n,d=1)=>Number.isFinite(n)?n.toFixed(d):'—', pct=(v,d=0)=>Number.isFinite(v)?fmt(v*100,d)+'%':'—';
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const date=(s,n)=>new Date(Date.parse(s+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
 const dates=new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
 const day=s=>new Date(s+'T00:00:00Z');
 const issued=(s,replay=false)=>'<span class="ol-date">'+(replay?'Historical replay':'Issued')+' '+dates.format(day(s))+' UTC</span>';
 const count=n=>Number(n||0).toLocaleString('en-US');
 const server=location.protocol.startsWith('http'), hosted=window.AlgaDocHosted===true;
 const endpoint='/observations/outlook';
 let book,serial=0,selection,poll;
 const button=(id,text)=>'<button class="ol-action" id="ol-'+id+'">'+text+'</button>';
 const info=(title,body,open=false)=>'<details'+(open?' open':'')+'><summary>'+title+'</summary>'+body+'</details>';
 const table=(heads,rows)=>'<div class="ol-table"><table><thead><tr>'+heads.map(h=>'<th scope="col">'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
 const sensors={olci:'Sentinel-3',aqua:'Aqua LST',glcd:'GLCD · MODIS',recent:'Lakes_cci',season:'Rolling seasonal frequency',enso:'Seasonal + NOAA RONI',level:'Seasonal + water level',power:'NASA POWER',atmosphere:'Seasonal + NASA POWER departures'};
 const why={older_than_30_days:'over 30 days old',within_processing_delay:'processing delay',no_observation:'no usable sample',low_coverage:'limited coverage',insufficient_validation:'no consistent gain in validation',insufficient_training:'limited overlap for training',eligible:'eligible',temperature_range:'outside training range',optical_range:'outside training range'};
 const byMonth=(start,end)=>{
   const result=[];let d=new Date(start+'-01T00:00:00Z');
   while(d.toISOString().slice(0,7)<=end&&result.length<240){result.push(d.toISOString().slice(0,7));d.setUTCMonth(d.getUTCMonth()+1)}
   return result;
 };
 const metric=k=>({secchi:'Secchi depth',chlorophyll:'Chlorophyll',temperature:'Temperature',turbidity:'Turbidity',TEMP:'Temperature'}[k]||esc(k));
 const hasValue=x=>x!=null&&x!=='';
 const measurement=v=>hasValue(v)&&Number.isFinite(Number(v))?String(Number(Number(v).toPrecision(5))):esc(v);
 const stamp=d=>'<span class="ol-period">'+esc(d)+'</span>';
 function depthAt(top,unit,bottom){
   if(!hasValue(top)&&!hasValue(bottom))return 'Depth unspecified';
   return measurement(hasValue(top)?top:'?')+(hasValue(bottom)?'–'+measurement(bottom):'')+' '+esc(unit||'(unit unknown)');
 }
 const period=r=>'<span class="ol-period">'+esc(r.start)+'<small>to '+esc(r.end)+'</small></span>';
 function hydrology(v){
   let body='';
   if(v.hydrodynamics){
     const a=v.hydrodynamics;
     let panels='';
     for(const [model,q] of Object.entries(a.models)){
       panels+='<h3>'+esc(model)+'</h3>';
       if(model==='simstrat'){
         const last=q.series.at(-1);
         panels+='<p>Modelled thermocline depth · '+fmt(last[1],2)+' m on '+esc(last[0])+' · '+count(q.series.length)+' daily means.</p>';
       }else{
         panels+='<p>Grid cell at '+fmt(q.lat,4)+', '+fmt(q.lon,4)+' · depth '+fmt(q.depth_m,2)+' m. Components and speed in m/s.</p>';
         if(q.days.length)panels+=table(['Day (UTC)','East','North','Mean speed'],q.days.map(r=>[esc(r.date),fmt(r.mean_east_ms,3),fmt(r.mean_north_ms,3),fmt(r.mean_speed_ms,3)]));
       }
     }
     body+=info('Modelled currents and stratification','<p>'+(a.active?'Model output retrieved ':'Archived model output from ')+esc(a.as_of)+'. Run start time is unknown. These values cannot establish flow at the intake.</p>'+panels+
        '<small><a target="_blank" rel="noopener noreferrer" href="'+esc(a.source)+'">'+esc(a.credit)+'</a> All time steps are in the JSON download.</small>');
   }
   const site=v.station_location;
   if(site)body+='<p>Station '+esc(site.station)+' · '+esc(site.datum)+' · '+fmt(site.lat,4)+', '+fmt(site.lon,4)+'</p>';
   const levels=v.level_tracks;
   if(levels){
     const views=levels.series.map(s=>{
       const row=s.rows.at(-1),change=s.latest_change;
       const difference=change?(change[3]>0?'+':'')+fmt(change[3],2)+' m over '+change[2]+' days'+(s.latest_change_provisional?' · preliminary':''):'No consecutive cycles';
       return '<h3>'+esc(s.mission)+' · track '+esc(s.pass_no)+' · '+esc(s.version)+'</h3><p>'+row[0]+' · '+fmt(row[3],2)+' m EGM2008'+(row[6]?' · preliminary':'')+'</p><p>'+difference+'</p>'+
         recordRows(s.rows)+(s.advisories?.length?'<small>'+esc(s.advisories.join(' · '))+'</small>':'');
     });
     body+=info('Satellite water level',views.join('')+'<p>Each track has its own reference profile. Error refers to the relative level. Provisional observations can be revised.</p><small>'+esc(levels.credit)+'</small>');
   }
   if(v.paired_depths?.length){
     const rows=v.paired_depths.slice().reverse();
     const rowsHTML=table(['Date and station','Upper','Lower','Δ °C'],rows.slice(0,12).map(r=>[
       esc(r.date)+'<br>'+esc(r.station)+' · '+esc(r.source),fmt(r.upper_c,2)+' °C<br>'+fmt(r.upper_m,2)+' m',
       fmt(r.lower_c,2)+' °C<br>'+fmt(r.lower_m,2)+' m',fmt(r.delta_c,2)]));
     body+=info('Temperature difference by depth','<p>'+count(rows.length)+' matched profiles. Upper minus lower temperature can indicate stratification. It gives no current speed or direction.</p>'+rowsHTML+'<small>Up to 12 latest profiles. Download JSON for all pairs and source identifiers. VESLA © Syke and ELY Centres, ACT Office of Water and US Water Quality Portal.</small>');
   }
   return body;
 }
 function recordRows(rows){
   return table(['Date','Relative level','Error','Status'],rows.slice(-5).reverse().map(r=>[esc(r[0]),fmt(r[4],2)+' m',fmt(r[5],3)+' m',r[6]?'Preliminary':'Standard']));
 }
 function temperatureLayers(layers){
   if(!layers?.length)return '';
   const rows=layers.map(r=>[
     esc(r.source)+'<small>'+esc(r.label||r.layer)+'</small>',
     count(r.n)+'<small>'+esc(r.unit_of_count)+'</small>',
     period(r),
     (hasValue(r.value)?measurement(r.value)+' '+esc(r.unit||'(unit unknown)'):'—')+
       '<small>'+esc(r.depth||'Depth unspecified')+(r.site?' · '+esc(r.site):'')+'</small>'
   ]);
   return info('Field temperatures by depth',
     '<p>Depth and station refer to the last reading in each group. Temperature forecasts use the satellite surface scale.</p>'+
     '<div class="ol-layers">'+table(['Source and layer','Records','Period','Last reading'],rows)+'</div>');
 }
 function waterTimeline(v){
   if(v.summaryOnly)return '<p id="ol-live" role="status">'+(server?'Loading measurements…':'Measurements unavailable offline for this lake.')+'</p>';
   const obs=v.water_since_2023||{},fd=v.field_since_2023||{};
   const list=['olci','aqua','glcd'].filter(k=>obs[k]?.latest),months=byMonth('2023-01',v.issued.slice(0,7));
   let body='',coverage='<small id="ol-live" role="status">'+liveLabel(obs.refresh)+'</small>';
   if(list.length){
     body+=table(['Source','Last sample','Reading','Cells used'],list.map(k=>{
       const [d,n,limit,x]=obs[k].latest;
       return [sensors[k]+'<small>'+(k==='aqua'?'Surface temperature':'Chlorophyll-a')+'</small>',dates.format(day(d)),fmt(x,k==='aqua'?1:2)+(k==='aqua'?' °C':' mg/m³'),n+(k==='glcd'?'':' / '+limit)];
     }));
     if(obs.olci)coverage+='<p>Suspended matter '+fmt(obs.olci.latest[6],2)+' g/m³ on '+obs.olci.end+'. Turbidity requires a separate measurement.</p>';
     coverage+='<small>Sentinel-3 and GLCD estimate chlorophyll-a differently. Aqua combines eight days of daytime temperatures from the lake interior. Dates mark the end of each period.</small>';
     coverage+='<div class="ol-calendar"><div class="ol-years"><span></span>'+[...new Set(months.map(m=>m.slice(0,4)))].map(y=>'<span style="flex:'+months.filter(m=>m.startsWith(y)).length+'">'+y+'</span>').join('')+'</div>';
     for(const k of list){
       const part=obs[k],missing=new Set(part.missing_months);
       coverage+='<div class="ol-months"><span>'+sensors[k]+'</span>'+months.map(m=>{
         const present=!missing.has(m)&&m<=part.end.slice(0,7)&&m>=part.start.slice(0,7);
         return '<i class="'+(present?'has':'')+'" title="'+m+' · '+(present?'sampled':'gap')+'"></i>';
       }).join('')+'</div>';
     }
     coverage+='</div><small>Green marks months with samples. Grey marks gaps.</small>';
     for(const k of list){
       const s=obs[k],pair=v.source_checks?.[k],check=v.windows.map(w=>w.sensor_checks?.[k]).filter(Boolean);
       coverage+='<p><b>'+sensors[k]+'</b> · '+s.n+' dates from '+s.start+' to '+s.end+(check.length?' · '+[...new Set(check)].map(code=>why[code]||esc(code)).join(' / '):'')+'.</p>';
       if(pair?.test?.n>=3)coverage+='<small>CCI overlap since 2020 · '+pair.test.n+' pairs · rank correlation '+fmt(pair.test.rho,2)+' · mean absolute difference '+fmt(pair.test.mae,2)+(k==='aqua'?' °C':' mg/m³')+'.</small>';
     }
   }else if(!v.alpine)body+='<p>No satellite samples for this lake since 2023 in the archive.</p>';
   if(v.alpine){
     const a=v.alpine,match=a.oc3_vs_nn;
     body+='<h3>Alplakes satellite estimates</h3>'+
       table(['Product','Last sample','Mean','Pixels'],Object.values(a.series).map(s=>{
         const [d,x,n,total]=s.latest;
         return ['<a target="_blank" rel="noopener noreferrer" href="'+esc(s.source)+'">'+esc(s.name)+'</a><small>'+count(s.n)+' dates since '+esc(s.start)+'</small>',stamp(d),measurement(x)+' '+esc(s.unit),count(n)+' / '+count(total)];
       }))+
       '<small>Pixels refer to the image subset. These estimates are separate from the chlorophyll outlook and field samples.</small>'+
       (match?'<p>OC3 and CHL_NN overlap on '+count(match.n)+' dates. Mean absolute difference '+fmt(match.mae,2)+' mg/m³. Both use Sentinel-3 imagery.</p>':'')+
       '<small><a target="_blank" rel="noopener noreferrer" href="'+esc(a.license)+'">'+esc(a.credit)+'</a></small>';
   }
   if(Object.keys(fd).length){
     body+='<h3>Field samples · US Water Quality Portal</h3>'+table(['Parameter','Last sample','Reading','Sites'],Object.entries(fd).map(([k,t])=>[metric(k),esc(t.through),fmt(t.latest?.[2],2)+' '+esc(t.latest?.[3])+((k==='temperature'||k==='TEMP')?'<small>'+depthAt(t.latest?.[4],t.latest?.[5])+'</small>':''),t.stations]))+'<small>Each reading covers one station. Depths, methods and units vary.</small>';
   }
   if(v.station_archive){
     const a=v.station_archive;
     body+='<h3>Regional sampling · '+esc(a.country)+'</h3>'+table(['Metric','Samples','Last date','Reading'],Object.entries(a.metrics).map(([k,r])=>[metric(k),r.n,stamp(r.end),measurement(r.last.value)+' '+esc(r.last.unit)+'<small>'+depthAt(r.last.depth_top_m,'m',r.last.depth_bottom_m)+'</small>']))+
       [...new Set(Object.values(a.metrics).map(r=>'<small>'+esc(r.last.source)+' · '+esc(r.last.station)+' · '+esc(r.last.license)+'</small>'))].join('');
     if(a.station_centres){
       const n=count(a.station_centres),total=a.only_station_centres?'All '+n:n;
       body+='<p class="ol-warn">'+total+' regional '+(a.station_centres===1?'measurement':'measurements')+' · '+
         esc(a.location_note||'Only the station centre is known. Exact sampling locations are unavailable.')+'</p>';
     }
   }
   if(v.station_archive?.license_notice)body+=info('LéXPLORE · MIT licence','<small>'+esc(v.station_archive.license_notice)+'</small>');
   if(v.station_archive?.sources)coverage+='<p>'+v.station_archive.sources.map(([name,url,lic])=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(name)+'</a> · '+esc(lic)).join('<br>')+'</p>';
   if(v.toxin_monitoring){
     const a=v.toxin_monitoring;
     if(a.sample_gps===false){
       body+='<h3>Reported toxin analyses</h3><p>'+count(a.n)+' fields across '+count(a.site_dates)+' site and date combinations · '+esc(a.start)+' to '+esc(a.end)+'. '+count(a.censored)+' fields are below the reporting limit of '+fmt(a.reporting_limit_ug_L,0)+' µg/L. Fractions and analytes are reported separately. These counts do not measure concentration or the number of independent tests.</p>'+
         '<p>Named sites only. The marker locates the lake. Sample coordinates, sampling depth and current conditions are unknown. Excluded from modelling.</p><small>'+
         Object.entries(a.reports).map(([year,url])=>'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">DAERA '+esc(year)+'</a>').join(' · ')+'<br>'+a.credit.map(esc).join(' ')+'</small>';
     }else body+='<h3>Toxin tests</h3><p>'+count(a.n)+' results from '+a.stations+(a.stations===1?' station':' stations')+' · '+esc(a.start)+' to '+esc(a.end)+'. '+count(a.censored)+' results had reporting bounds. These counts cannot establish current toxin levels or water safety.</p><small><a href="'+esc(a.source[1])+'" target="_blank" rel="noopener noreferrer">'+esc(a.source[0])+'</a> · '+esc(a.source[2])+'</small>';
   }
   body+=info(list.length?'Monthly coverage and sources':'Sources and availability',coverage);
   const surveyed=v.station_archive||[...Object.values(v.gems||{}),...Object.values(v.surveys||{})].some(v=>v.end>='2023-01-01');
   if(server&&(list.length||Object.keys(fd).length||surveyed||v.alpine))body+='<div id="ol-plot">'+button('series','View time series')+'</div>';
   return body;
 }
 function liveLabel(r){
   if(!r)return server?'Checking for new images…':'Offline snapshot';
   const codes={weather_incomplete:'lagged weather incomplete',updated:'new sample',time_limit:'timed out',up_to_date:'up to date',no_new_scene:'no newer scene',no_scene:'no scene',no_new_composite:'no newer composite',no_usable_pixels:'no usable pixels',source_unavailable:'source unavailable',use_bulk_composites:'requires a multi-tile scan',insufficient_interior:'too few interior cells'};
   return (r.checked_utc?esc(r.checked_utc.slice(0,16).replace('T',' '))+' UTC · ':'')+Object.entries(r.status||{}).map(([k,v])=>esc(sensors[k]||(k.startsWith('Alplakes ')?k:'Check'))+' · '+esc(codes[v]||v)).join(' / ');
 }
 async function seriesView(r,g){
   const panel=el('plot');
   if(!panel)return;
   panel.dataset.active='true';
   panel.textContent='Loading measurements…';
   try{
     const res=await fetch(endpoint+'?lake_id='+r.lake_id+'&series=1');
     if(!res.ok)throw Error();
     const payload=await res.json();
     if(g!==serial||!dialog.open)return;
     const groups=[];
     for(const [k,rows] of Object.entries(payload.series)){
       if(sensors[k]){
         groups.push([sensors[k]+(k==='aqua'?' · °C':' · Chl-a mg/m³'),rows.map(a=>[a[0],a[3]])]);
         if(k==='olci')groups.push(['Sentinel-3 · suspended matter g/m³',rows.map(a=>[a[0],a[6]])]);
       }else{
         const stations=new Map();
         for(const [d,id,x,u,depth,du,m,,quality,integrated] of rows){
           const key=[k,id,u,hasValue(depth)?depth+' '+(du||'(unit unknown)'):'depth unspecified',m,quality,integrated].filter(Boolean).join(' · ');
           if(!stations.has(key))stations.set(key,[]);
           stations.get(key).push([d,x]);
         }
         groups.push(...[...stations.entries()].sort((a,b)=>b[1].length-a[1].length));
       }
     }
     for(const s of Object.values(payload.alpine||{})){
       if(s.rows.length)groups.push(['Alplakes · '+s.name+' · '+s.unit,s.rows.map(r=>[r[0],r[1]])]);
     }
     if(!groups.length)throw Error();
     panel.innerHTML='<select id="ol-param" aria-label="Measurement, station and units">'+groups.map(([name,a],i)=>'<option value="'+i+'">'+esc(name)+' · '+a.length+'</option>').join('')+'</select><div id="ol-graph"></div><a class="ol-action" href="'+endpoint+'?lake_id='+r.lake_id+'&amp;series=1" download="AlgaDoc-'+r.lake_id+'-observations.json">Download observations</a>';
     const graph=()=>{
       const [label,a]=groups[Number(el('param').value)],xs=a.map(x=>Date.parse(x[0])),ys=a.map(x=>x[1]);
       const mi=Math.min(...ys),ma=Math.max(...ys),lo=Date.parse('2023-01-01'),hi=Date.parse(r.issued);
       const x=t=>15+640*(t-lo)/Math.max(1,hi-lo),y=t=>112-100*(t-mi)/Math.max(.001,ma-mi);
       el('graph').innerHTML='<p>'+a.length+' dated values · range '+fmt(mi,2)+' – '+fmt(ma,2)+'</p><svg viewBox="0 0 670 146" role="img" aria-label="'+esc(label)+'">'+[2023,2024,2025,2026,2027,2028].filter(year=>year<=Number(r.issued.slice(0,4))).map(year=>'<g transform="translate('+x(Date.parse(year+'-01-01'))+' 0)"><path stroke="var(--line)" d="M0 5V122"/><text y="141" fill="var(--dim)" font-size="14">'+year+'</text></g>').join('')+a.map(([d,v],j)=>'<circle cx="'+x(xs[j]).toFixed(2)+'" cy="'+y(v).toFixed(2)+'" r="'+(a.length>250?2.3:4)+'" fill="var(--leaf)" opacity=".76"><title>'+d+' · '+fmt(v,3)+'</title></circle>').join('')+'</svg><small>Each point represents one observation.</small>';
     };
     el('param').onchange=graph;graph();
   }catch{panel.textContent='Could not load the time series.'}
 }
 function inventory(total){
   if(!book.coverage)return '';
   const use=[
     'Historical predictor. Temperature retrievals use sensor-specific quality checks.',
     'Paired clear pixels only. This is a change per day between two images.',
     'Compared with the same time of year in previous years.',
     'Variation across valid water pixels. Cloud and shore pixels are masked.',
     'Share of comparable lake area above an optical change threshold. It cannot identify a species.',
     'Historical weather is tested against seasonality. The ensemble outlook is contextual.',
     'CCI history contributes to model training. Suspended solids are reported separately.',
     'Field observations, retained with their original source.',
     'Gauges and satellite tracks use different height references. Each lake’s forecast lists any level adjustment and distinguishes experimental comparisons.',
     'Measured profiles, temperature contrasts and modeled flow remain distinct. Intake exposure requires local observations.',
     'The two satellite products have distinct local thresholds. Station corrections are evaluated on later dates.',
     'Laboratory and surveillance records. Sampling stages differ. No toxin concentration is inferred from satellite images.',
     'Plant measurements and effluent checks lack matching intake and clogging labels. No operational prediction.'
   ];
   const c=book.counts,days=book.growth?.dates?.current?.lake_days;
   let text='<p>'+count(total-c.unavailable)+' of '+count(total)+' lakes have a forecast for at least one week. '+count(c.both)+' have both. At '+count(c.unavailable)+' lakes there are too few records for a forecast.</p>'+
     (c.observed_since_2023!=null?'<p>Observations since 2023 cover '+count(c.observed_since_2023)+' lakes'+(days!=null?' and '+count(days)+' lake-days':'')+'.</p>':'')+
     '<p>'+count(c.water_le30)+' lakes have water observations within 30 days of issue, including satellite level tracks. '+count(c.quality_le30||0)+' have water quality, temperature or optical observations. Chlorophyll outlooks use recent satellite water data at '+count(c.water_used)+' lakes, recent weather or level data without recent satellite water quality at '+count(c.fresh_any-c.water_used)+' and seasonal records alone at '+count(c.season_only)+'. Weekly water forecasts on the Lakes_cci scale cover '+count(c.property_forecasts)+' lakes. Seasonal temperature references are listed separately at '+count(c.temperature_reference_any||0)+' lakes. Daytime Aqua forecasts use recent water temperatures at '+count(c.aqua_temperature_any||0)+' lakes. The groups can overlap.</p>'+
     (c.level_series!=null?'<p>Water level records cover '+count(c.level_series)+' lakes. A comparison with and without water level is available at '+count(c.level_candidate_any)+' lakes. The issued forecast uses the adjustment at '+count(c.level_applied_any)+'.</p>':'')+
     (c.glcd_2023_primary_14!=null?'<p>GLCD data from 2023–24 inform '+count(c.glcd_2023_primary_14)+' primary and '+count(c.glcd_2023_additional_14||0)+' additional seasonal estimates at 14 days. At 30 days the counts are '+count(c.glcd_2023_primary_30||0)+' and '+count(c.glcd_2023_additional_30||0)+'.</p>':'')+
     (c.enso_candidate_any!=null?'<p>NOAA RONI · '+count(c.enso_candidate_any)+' lakes have a chlorophyll comparison with and without the index. The issued forecast includes the adjustment at '+count(c.enso_applied_any)+' lakes. Historical weather comparisons cover '+count(c.enso_weather_any)+' lakes.</p>':'')+
     '<p>Each metric counts lakes with a HydroLAKES ID. Countries may include additional stations.</p>';
   for(const m of book.coverage.metrics){
     const layers=m.metric===1&&m.layers?.length;
     const summary=layers?'Water temperature by layer':esc(m.label)+' · '+count(m.lakes)+' lakes';
     const coverage=layers?
       '<p>Forecasts use satellite surface temperatures. A lake can have readings in several depth groups.</p>'+
       table(['Layer','Lakes','Countries','Period'],m.layers.map(a=>[esc(a.label),count(a.lakes),count(a.countries),period(a)])):
       '<p>'+esc(m.start)+' – '+esc(m.end)+' · '+m.countries+' countries or territories</p><p>'+use[m.metric-1]+'</p>';
     const linked=m.linked?(m.linked.lakes?'<p>Matched lakes · '+count(m.linked.lakes)+' in '+m.linked.countries+' countries · '+esc(m.linked.start)+' – '+esc(m.linked.end)+'</p>':'<p>No measurements have been matched to a lake yet.</p>'):'';
     const pressure=m.pressure_reports;
     const operation=pressure?'<h3>Reported pressure differences · Oregon</h3><p>'+count(pressure.records)+' station-days with upstream and downstream pressure in psi. Operators submitted daily forms. No confirmed clogging or backwash events.</p>'+
       table(['System','Days','Last report'],pressure.systems.map(x=>['<a href="'+esc(x.source)+'" target="_blank" rel="noopener noreferrer">'+esc(x.system)+'</a>',count(x.site_days),esc(x.end)]))+
       (pressure.source_waterbodies||[]).map(a=>'<p>'+esc(a.system)+' draws water from '+esc(a.source_name)+' (HydroLAKES '+esc(a.source_hydrolakes_id)+'). The pressure series belongs to the plant.</p>').join('')+
       '<small>'+esc(pressure.credit)+' Downstream pressure was reported as zero on '+count(pressure.systems[0].zero_after)+' Alderwood days. Those zeros have no independent confirmation.</small>':'';
     text+=info(summary,coverage+linked+operation+'<p>'+esc(m.sources.join(' · '))+'</p><small>'+esc(m.country_list.join(', '))+'</small>');
   }
   if(book.regional_archives){
     const a=book.regional_archives;
     text+='<h3>Long-term regional studies</h3><p>'+a['East Africa'].sites+' East African lakes · 2000–2024 changes in chlorophyll, suspended solids and Secchi depth. '+a.Yangtze.sites.toLocaleString('en-US')+' Yangtze lakes and reservoirs · multi-year chlorophyll averages in 1984–2024. Kept separate from daily observations.</p>';
   }
   if(hosted)text+='<div class="ol-actions"><a class="ol-action" href="/AlgaDoc-coverage.csv" download>Country and lake data</a><a class="ol-action" href="/AlgaDoc-history-age.json" download>Tests with archive gaps</a><a class="ol-action" href="/AlgaDoc-chlorophyll.csv" download>Chlorophyll history</a><a class="ol-action" href="/AlgaDoc-GLCD-comparison.csv" download>MODIS comparison</a><a class="ol-action" href="/AlgaDoc-aqua-trial.json" download>Aqua validation</a>'+
     (book.growth?'<a class="ol-action" href="/AlgaDoc-periods.csv" download>Observation periods (CSV)</a><a class="ol-action" href="/AlgaDoc-growth.json" download>Coverage changes (JSON)</a>':'')+'</div>';
   return info('Data coverage and sources',text);
 }
 function probabilityLabel(p){
   if(!Number.isFinite(p))return '—';
   if(p<.01)return '&lt;1%';
   if(p>.99)return '&gt;99%';
   return pct(p);
 }
 function lakeRows(entries,showId=false){
   const header='<div class="ol-columns"><span>Lake</span><span>14 days</span><span>30 days</span></div>';
   const rows=entries.map(([id,r])=>{
     const name=esc(r[0]||'Lake '+id),region=[esc(r[1]),showId?'#'+id:''].filter(Boolean).join(' · ');
     const chance=(p,lead)=>'<span class="ol-rate" aria-label="'+lead+' days, '+(p==null?'no forecast':probabilityLabel(p))+'">'+probabilityLabel(p)+'</span>';
     return '<button data-lake="'+id+'"><span>'+name+'<small>'+region+'</small></span>'+chance(r[7],14)+chance(r[8],30)+'</button>';
   }).join('');
   return header+(showId?'':header)+rows;
 }
 function selectLake(e){
   const b=e.target.closest('button[data-lake]');
   if(b)loadSite({lakeId:Number(b.dataset.lake)});
 }
 function overview(){
   ++serial;clearTimeout(poll);el('search').value='';el('results').replaceChildren();dialog.scrollTop=0;
   el('home').hidden=true;
   const total=Object.keys(book.catalogue).length;
   const lakes=[1414,9,78,16,1261,792,1698,1361,1591,982,759,1282,1301,117,102,870].filter(i=>book.catalogue[i]).map(i=>[i,book.catalogue[i]]);
   el('view').innerHTML='<div class="ol-heading"><h2 class="ol-title">Chlorophyll outlook</h2>'+issued(book.issued)+'</div>'+
    '<p class="ol-intro">Chance of high chlorophyll in each lake. Select a lake for dates, measurements and local thresholds.</p>'+
    '<div id="ol-list">'+lakeRows(lakes)+'</div><small class="ol-caption">— &nbsp; No forecast for that week</small>'+
    '<p class="ol-links"><a href="AlgaDoc-bloom.html">Bloom forecast by location ↗</a></p><div id="ol-river"></div>'+
    inventory(total)+taxonReference.panel()+(hosted?'<div class="ol-actions"><a href="/AlgaDoc-outlook.csv" download class="ol-action">Download forecasts (CSV)</a></div>':'');
   taxonReference.connect(null);
   window.AlgaDocIntake?.mount(el('river'),{type:'river',name:'Independent assessment'});
   for(const panel of el('river').children){
     if(location.hash==='#outlook/'+panel.dataset.tool){
       panel.open=true;
       requestAnimationFrame(()=>panel.isConnected&&panel.scrollIntoView({block:'start'}));
     }
   }
   el('list').onclick=selectLake;
 }
 const reason={sparse_season:'Fewer than 12 days of data for this season.',no_history:'Insufficient historical data for a chlorophyll-a forecast.',insufficient_reference:'Too little local data to set a chlorophyll-a threshold.'};
 function card(w,showThreshold,level,live){
   const range=dates.formatRange(day(w.start),day(w.end));
   const verdict=live&&w.status==='ok'?'<span class="ol-verdict">'+AlgaDocAlgae.classify(w.probability).text+'</span>':'';
   return '<article data-horizon="'+w.lead+'"><h3>In '+w.lead+' days</h3><time>'+range+'</time>'+
    (w.status==='ok'?'<div class="ol-outcome"><span class="ol-num">'+probabilityLabel(w.probability)+'</span>'+verdict+'</div><div class="ol-track"><i style="width:'+pct(w.probability,2)+'"></i></div>'+
      (w.probability===0&&w.mode==='season'?'<small>No exceedance in the seasonal sample. Risk remains possible.</small>':'')+
      (w.probability===1&&w.mode==='season'?'<small>Every seasonal sample exceeded the threshold. The outcome is still uncertain.</small>':'')+
      (w.enso?.applied?'<small class="ol-key">Includes NOAA RONI</small>':'')+
      (level?.applied?'<small class="ol-key">Includes water level'+(level.provisional?' · preliminary':'')+'</small>':'')+
      (showThreshold?'<small>'+esc(w.product||'Lakes_cci')+' · above '+fmt(w.p80,2)+' mg/m³</small>':'')+
      (w.observed?'<small class="ol-key">Observed '+fmt(w.observed.median,2)+' mg/m³ · '+w.observed.days+' days · '+(w.observed.exceeded?'above':'at or below')+' threshold</small>':''):
      '<span class="ol-num">—</span><small>'+esc(reason[w.status]||'No forecast available.')+'</small>')+'</article>';
 }
 function method(w){
   const v=w.local_test,exp=w.weather_experiment;
   return '<h3>'+w.lead+' days</h3><p>'+esc(w.method||sensors[w.mode]||'Seasonal')+(w.input_date?' · '+w.input_date:'')+
    ' · '+esc(w.product||'Lakes_cci')+' · threshold '+fmt(w.p80,2)+' mg/m³</p>'+
    (w.ref_days?'<p>Seasonal estimate '+pct(w.rolling_baseline)+' · original '+pct(w.season_baseline)+' · '+w.ref_days+' reference days</p>':'')+
    (v?'<p class="'+(v.skill<0?'ol-warn':'')+'">Local test · '+pct(Math.abs(v.skill),1)+(v.skill<0?' more':' less')+' Brier error than updated seasonality ('+v.n+' weeks)</p>':'')+
    (exp?'<small>Experimental estimate with ERA5 weather data · '+pct(exp.probability)+'</small>':'');
 }
 function propertyTable(windows){
   const rows=[];
   for(const w of windows)for(const [k,s]of Object.entries(w.water_forecasts||{})){
     const test=s.geographic_test||s.test;
     rows.push('<h3>'+esc(k[0].toUpperCase()+k.slice(1))+' · '+w.lead+' days · '+fmt(s.value,2)+' '+esc(s.unit)+'</h3><p>Estimated 80% range '+s.interval80.map(n=>fmt(n,2)).join(' to ')+' '+esc(s.unit)+' · '+esc(sensors[s.source]||s.source)+' through '+esc(s.input_date)+'.</p><small>Mean absolute error '+fmt(test.mae,2)+' '+esc(s.unit)+' on '+test.n.toLocaleString('en-US')+' weeks at '+test.lakes+' lakes. Observed interval coverage '+pct(test.coverage80,1)+'.</small>');
   }
   const references=windows.filter(w=>w.temperature_reference).map(w=>{
     const s=w.temperature_reference;
     return '<h3>'+w.lead+' days · '+fmt(s.value,2)+' °C</h3><small>Seasonal mean absolute error '+fmt(s.seasonal_mae,2)+' °C · with weather '+fmt(s.weather_mae,2)+' °C. Tested on '+s.n.toLocaleString('en-US')+' weeks across '+s.lakes+' lakes.</small>';
   });
   const baseline=references.length?info('Seasonal water temperature · Lakes_cci',
     '<p>Historical reference for the target week. The weather adjustment did not pass all checks for this season and observation gap. These values are separate from current measurements and Aqua forecasts.</p>'+references.join('')):'';
   return baseline+(rows.length?info('Forecast water conditions','<p>Weekly lake-wide medians on the historical Lakes_cci scale. Only forecasts that outperformed a seasonal estimate are shown.</p>'+rows.join('')):'');
 }
 function aquaTable(items){
   if(!items?.length)return '';
   const rows=items.map(t=>[
     esc(t.lead)+' days<small>'+dates.formatRange(day(t.start),day(t.end))+'</small>',
     fmt(t.value)+' '+esc(t.unit),t.interval80.map(n=>fmt(n)).join(' to ')+' '+esc(t.unit)
   ]);
   const unchecked=items.filter(t=>t.season_checked===false);
   const months=[...new Set(unchecked.map(t=>day(date(t.start,3)).toLocaleString('en-GB',{month:'long',timeZone:'UTC'})))];
   return info('Daytime surface temperature · Aqua',
     '<p>Eight-day estimates for pixels inside the lake. The midpoint of each period falls in the forecast week.</p>'+
     table(['Period','Estimate','80% range'],rows)+
     (months.length?'<small class="ol-warn">No independent validation for '+months.join(' or ')+'.</small>':'')+
     '<small>'+[...new Set(items.map(t=>esc(t.source)+' · '+fmt(t.input_mean)+' '+esc(t.unit)+' on '+esc(t.input_date)))].join('<br>')+'</small>');
 }
 function intakeForecast(windows,lake){
   if(typeof streams==='undefined'||typeof intakeWind==='undefined')return '';
   const marks=streams.state.marks.filter(m=>m.kind==='point'&&Number(m.site?.lakeId)===Number(lake)&&m.points?.[0]);
   let body='';
   for(const m of marks){
     if(m.station?.role!=='intake'||!m.station.source_id)continue;
     const ref=marks.find(p=>p.id===m.station.source_id);
     if(!ref)continue;
     const estimates=windows.map(w=>intakeWind.outlook(ref.points[0],m.points[0],w.ensemble?.weekly_wind_index?.east_north_ms));
     if(!estimates.some(Boolean))continue;
     body+='<h3>'+esc(ref.name)+' → '+esc(m.name)+'</h3>'+table(['Wind alignment','14 days','30 days'],[
       ['Members toward intake',...estimates.map(a=>a?pct(a.toward_fraction)+' of '+a.n:'—')],
       ['Component · m/s',...estimates.map(a=>a?fmt(a.p10_p50_p90[1],2)+'<small>'+fmt(a.p10_p50_p90[0],2)+' – '+fmt(a.p10_p50_p90[2],2)+'</small>':'—')]
     ]);
   }
   if(!body)return '<p>To see wind alignment, save two points on this lake. Mark one as an intake and choose the other as its wind reference.</p>';
   return body+'<p>Positive values point toward the intake. This index combines daily mean speed with dominant wind direction at the lake weather grid. The ensemble fraction does not estimate the probability of algae reaching the intake.</p>';
 }
 function wx(windows,source){
   const fields=[['Air temperature · °C','temperature_2m_mean'],['Pressure · hPa','pressure_msl_mean'],['Wind · m/s','wind_speed_10m_mean'],['Rain · mm/week','precipitation_sum'],['Sun · MJ/m²/week','shortwave_radiation_sum']];
   if(!windows.some(w=>w.ensemble))return '<p>No weather forecast for these weeks.</p>';
   const rows=fields.map(([label,key])=>[label,...windows.map(w=>{
     const o=w.ensemble?.[key];if(!o)return '—';
     const [a,b,c]=o.p10_p50_p90;return fmt(b)+'<small>'+fmt(a)+' – '+fmt(c)+'</small>';
   })]);
   rows.push(['Wind from',...windows.map(w=>{const v=w.ensemble?.wind_direction_10m_dominant;return !v?'—':v.from_deg===null?'Variable':fmt(v.from_deg,0)+'°';})]);
   const count=windows[0].ensemble?.temperature_2m_mean?.n;
   return '<p>ECMWF EC46 via Open-Meteo · '+(count?count+' members':'ensemble')+' · weekly median and 10th–90th percentiles. Grid '+(source.weather_grid||[]).map(x=>fmt(x,2)).join(', ')+'.</p>'+
   table(['Atmosphere','14 days','30 days'],rows)+'<p>Forecast context only. The separate ERA5 experiment uses observations through '+esc(source.era5?.end||'the last available week')+'. Wind does not measure the water current.</p>'+intakeForecast(windows,source.lake_id);
 }
 function opticalHistory(lake){
   const items=lake?.days||[];
   if(!items.length)return '';
   const rows=[...items].reverse().map(r=>[
     esc(r.date)+'<small>'+pct(r.coverage,1)+'</small>',fmt(r.change_per_day,4),fmt(r.season_delta_median,3),fmt(r.sd,3),
     pct(r.recent_fraction,1)+(r.recent_fraction!=null?'<small>'+pct(r.support.recent[1],1)+' paired</small>':'')
   ]);
   return info('Sentinel-2 history · '+items.length+' dates',
     '<p>Lake-wide sample grid · '+lake.cells.toLocaleString('en-US')+' interior cells. Coverage is shown under each date. The affected share uses paired area only.</p>'+
     '<div class="ol-series-table">'+table(['Date','Δ/day','Season Δ','SD','Share'],rows)+'</div>'+
     '<p>Δ/day uses the previous scene within 45 days. Season Δ compares the same cells with at least two prior seasons within 30 days of the anniversary. SD measures spatial variation. Share uses an NDCI rise of at least 0.05 against at least two earlier dates within 45 days. Gaps mean insufficient observations.</p>'+
     (hosted?'<a class="ol-action" href="/AlgaDoc-optical.csv" download>Download optical history</a>':''));
 }
 function ndciReview(r){
   const review=r.ndci_review;
   if(!review||review.issued!==r.issued)return '';
   const series=review.stations.map(({site,comparison},i)=>({site,c:comparison,i}));
   if(review.lake)series.push({c:review.lake});
   if(!series.length)return '';
   const title='Sentinel-2 · NDCI change';
   const ok=series.some(({c})=>c.status==='ok');
   const now=new Date().toISOString().slice(0,10);
   const current=!r.replay&&now===r.issued;
   const value=v=>fmt(v,6).replace(/0+$/,'').replace(/\.$/,'').replace('-','−');
   const fields=(label,v)=>'<div><dt>'+label+'</dt><dd>'+v+'</dd></div>';
   const gap=c=>c.status==='stale'?'Last image on '+esc(c.day)+' is over '+review.max_age_days+' days old.':
     c.status==='insufficient_history'?'Image on '+esc(c.day)+' · '+c.prior_days+' of '+review.min_days+' earlier days required in the previous '+review.window_days+' days.':
     'No usable image with confirmed availability by this date.';
   const historyLink=(site,i)=>site&&!r.replay&&window.satelliteHistory?'<button type="button" class="ol-action" data-station="'+i+'">Point history</button>':'';
   if(!ok){
     const gaps=series.map(({site,c,i})=>'<p><b>'+esc(site?.name||'Lake area')+'</b> · '+gap(c)+' '+historyLink(site,i)+'</p>').join('');
     return info(title+' · insufficient data',gaps,!!review.stations.length);
   }
   const method=[];
   const rows=series.map(({site,c,i})=>{
     const name=site?esc(site.name)+' · 100 × 100 m':'Observed lake area';
     if(c.status!=='ok')return '<p class="ol-ndci-gap">'+name+' · '+gap(c)+' '+historyLink(site,i)+'</p>';
     const stamp=dates.format(day(c.day));
     const scope=site?fmt(site.lat,5)+'°, '+fmt(site.lon,5)+'°':pct(c.coverage,1)+' coverage';
     const seen=site?'All readings received by '+esc(c.available_at.slice(0,10))+' UTC.':
       'Minimum area coverage '+pct(c.min_coverage,1)+'. Archive available by '+esc(c.held_by_date)+' UTC. Sampled locations can vary between dates.';
     method.push('<p><b>'+name+'</b> · '+seen+' Earlier days · '+c.prior_dates.map(esc).join(', ')+'.</p>');
     const link=historyLink(site,i);
     return '<section class="ol-ndci"><div><h3>'+name+'</h3><small>'+stamp+' · '+scope+'</small></div>'+
       '<dl>'+fields('Latest NDCI',value(c.ndci))+fields('Median · '+c.prior_days+' days',value(c.prior_median))+
       fields('Change','<span class="'+(c.flag?'ol-warn':'')+'">'+(c.delta>0?'+':'')+value(c.delta)+'</span>')+'</dl>'+
       (c.flag||link?'<div class="ol-ndci-action">'+(c.flag?'<span class="ol-warn">'+
         (current?(site?'Review this point':'Check image coverage'):'At issue')+' · rise ≥ +'+review.threshold+'</span>':'')+link+'</div>':'')+'</section>';
   }).join('');
   const explanation='<p>'+esc(review.source)+' · Each date counts once. The reference is the median of at least '+review.min_days+
     ' earlier days in the '+review.window_days+' days before the latest image. Images older than '+review.max_age_days+' days are excluded from current comparisons.</p>'+
     (review.stations.length?'<p>Point readings need at least 20 of 25 valid pixels and a receipt by 00:00 UTC on the issue date.</p>':'')+
     (review.lake?'<p>Lake values are daily medians over at least 20 cells and 10% of the lake. A dated archive confirms availability by that day only. Historical checks exclude archives received later.</p>':'');
   return info(title,rows+'<small>Optical changes do not identify a bloom or a species. These comparisons leave the forecast and alerts unchanged.</small>'+
     info('Comparison dates and coverage',explanation+method.join('')),true);
 }
 function stationChecks(v){
   return (v.ndci_review?.stations||[]).map(s=>{
     const a=s.validation;
     if(!a)return '';
     const observed=a.strict.map(t=>'+'+t.lead+' days · '+t.n_test+' test weeks').join(' / ');
     const metrics=rows=>table(['Lead','Weeks','MAE','Season MAE'],rows.map(t=>['+'+t.lead,t.n_test,fmt(t.mae,5),fmt(t.baseline_mae,5)]));
     return '<h3>'+esc(s.site.name)+' · NDCI history</h3><p>Confirmed receipt times through '+esc(s.validated_on)+' · '+observed+'.</p>'+
       (s.weekly.length?metrics(s.weekly)+s.weekly.filter(t=>Number.isFinite(t.ndci)).map(t=>'<p>+'+t.lead+' days · estimated NDCI '+fmt(t.ndci,5)+'</p>').join(''):
          '<small>Insufficient data for a verified station forecast.</small>')+
       (s.simulated_weekly.length?info('Simulation only · assumed '+a.simulated_delay_hours+' h delay',
         '<p>These historical errors assume the images arrived '+a.simulated_delay_hours+' hours after capture. Actual delivery at that time is unverified.</p>'+metrics(s.simulated_weekly)):'');
   }).join('');
 }
 function optical(s){
   const r=s?.recent,t=s?.thermal?.[0],a=s?.optical?.[0];
   let content='';
   if(r)content='<div class="ol-map"><canvas id="ol-map" aria-label="Lake grid. Amber indicates an NDCI increase of 0.05 or more."></canvas><div><div class="ol-label">Sentinel-2 · '+a.date+'</div><span class="ol-num">'+pct(r.fraction,1)+'</span><h3>of comparable water area</h3>'+
   '<p><span style="color:#f3c382">Amber</span> · NDCI rise ≥ 0.05 against the median of at least two earlier days within 45 days. Blue · other compared water. Grey · missing.</p>'+
   '<small>Coverage '+pct(r.coverage,1)+' · about '+fmt(r.anomaly_km2)+' km² flagged · full-lake bounds '+r.whole_lake_bounds.map(v=>pct(v,1)).join(' – ')+' accounting for gaps only.</small>'+
   '<small>Threshold 0.03 → '+pct(r.sensitivity['0.03'],1)+' · 0.10 → '+pct(r.sensitivity['0.1'],1)+'. Optical change alone cannot establish a bloom.</small></div></div>';
   if(a)content+='<p>Median NDCI '+fmt(a.p10_p50_p90[1],3)+' on '+a.date+' · spatial SD '+fmt(a.sd,3)+'. '+(s.change_days?'Paired daily change '+fmt(s.change_per_day,5)+' across '+s.change_days+' days. ':'')+'Red–green index '+fmt(a.aux_median,3)+' (relative colour).</p>'+
   (s.season?'<p>Median difference from prior seasons '+fmt(s.season.delta_median,3)+' · matched area '+pct(s.season.coverage,1)+'.</p>':'');
   if(t)content+='<p>Landsat · '+t.date+' · surface temperature '+fmt(t.p10_p50_p90[1])+' °C · '+pct(t.coverage,1)+' coverage · median retrieval uncertainty '+fmt(t.aux_median)+' K.</p>';
   return content||'<p>No processed lake-wide scene is available. Clouds, ice and limited coverage can prevent a comparison.</p>';
 }
 function measurements(v){
   const e=v.evidence||{},l=v.latest_water,g=e.gauge,f=e.field,c=e.flow;
   let body=l?'<p>Last qualifying Lakes_cci observation · '+l.date+' · '+l.days_old+' days before issue</p>'+table(['Lake mean','Value','Coverage'],[['Chlorophyll-a',fmt(l.chl,2)+' mg/m³',fmt(l.coverage[0],0)+'%'],['Surface temperature',fmt(l.temp)+' °C',fmt(l.coverage[1],0)+'%'],['Turbidity',fmt(l.turbidity)+' NTU',fmt(l.coverage[2],0)+'%']]):'';
   if(v.glcd_outlook){
      const z=v.glcd_outlook;
      body+='<p><a href="https://doi.org/'+esc(z.source_doi||'10.5281/zenodo.22912781')+'" target="_blank" rel="noopener noreferrer">GLCD250-MOD</a> · '+z.days.toLocaleString('en-US')+' qualifying dates · '+z.first+' to '+z.end+'. A separate satellite retrieval with its own threshold.</p>';
   }
   if(v.power_history){
      const z=v.power_history,q=z.latest_seven||{};
      body+='<p>NASA POWER · '+z.complete_days+' complete days since 2023 for six meteorological variables. Seven days ending '+esc(z.through.T2M)+' · air '+fmt(q.T2M)+' °C · surface pressure '+fmt(q.PS)+' kPa · wind '+fmt(q.WS10M)+' m/s · precipitation '+fmt(q.PRECTOTCORR)+' mm. Solar data through '+esc(z.through.ALLSKY_SFC_SW_DWN||'unavailable')+'.</p>';
   }
   const field=v.field_archive||{};
   if(v.field_campaigns){
     const a=v.field_campaigns;
     body+='<p>Lake Victoria · LAVIGAS · '+a.temperature.toLocaleString('en-US')+' temperature readings over '+a.days+' days from '+a.first+' to '+a.last+'. '+a.surface+' surface samples retain their survey period. Individual collection dates were ambiguous.</p>';
   }
   const surveys=v.surveys||{};
   for(const key of ['temperature','secchi']){
     const a=surveys[key];
     if(a)body+='<p>'+esc(a.latest[1])+' · '+a.n+' '+key+' readings from '+a.start+' to '+a.end+'. Last value '+fmt(a.latest[2],2)+' '+esc(a.latest[3])+(key==='temperature'?' · '+depthAt(a.latest[4],a.latest[5]):'')+'.</p>';
   }
   if(surveys.stratification){
     const a=surveys.stratification;
     body+='<p>Temperature difference at 1 and 20 m · '+a.n+' profiles · '+fmt(a.latest[1],2)+' °C on '+a.latest[0]+'.</p>';
   }
   const gems=Object.entries(v.gems||{}).filter(([k,v])=>v.latest);
   if(gems.length){
     body+='<p>UNEP GEMS/Water · station samples in source units. The latest sample can come from a different depth for each parameter.</p>'+
        table(['Parameter','Samples','Last date','Reading'],gems.map(([k,a])=>[metric(k),a.n,esc(a.end),esc(a.latest[3])+' '+esc(a.unit)+((k==='temperature'||k==='TEMP')?'<small>'+depthAt(a.latest[2],'m')+'</small>':'')]));
     for(const [sensor,site,a]of v.gems.calibration||[]){
       if(!a.test)continue;
       body+='<p>'+esc(site)+' × '+esc(sensor.toUpperCase())+' · '+a.test+' later dates · absolute error before / after local adjustment '+fmt(a.raw_mae,2)+' / '+fmt(a.adjusted_mae,2)+' mg/m³. '+(a.passed?'Passed for this historical station and product only.':'Correction withheld.')+'</p>';
     }
   }
   if(v.regional_flow){
     const r=v.regional_flow;
     body+='<p>Measured currents · '+r.adcp_profiles.toLocaleString('en-US')+' velocity profiles at '+r.bins+' levels · '+r.velocity_range.join(' – ')+'.</p><p>'+r.thermistor_profiles.toLocaleString('en-US')+' temperature profiles · '+r.levels+' levels · '+r.thermal_range.join(' – ')+'. The difference between 1 and 21 m indicates stratification. It does not measure mixing velocity.</p>';
   }
   if(field.GLORIA){
     const units={chl:'Chlorophyll-a · mg/m³',turbidity:'Turbidity · NTU',tss:'Suspended solids · g/m³',secchi:'Secchi · m'};
     body+='<p>GLORIA · lake field archive</p>'+table(['Parameter','Samples','Last date','Value'],Object.entries(field.GLORIA).map(([k,v])=>[units[k],v.n,v.end,fmt(v.latest,2)]));
   }
   if(field.calibration)for(const [source,a]of Object.entries(field.calibration)){
     body+='<p>'+esc(source)+' · '+a.n+' coincident dates'+(a.test?' · held out '+a.test+' · error before / after local adjustment '+fmt(a.raw_mae,2)+' / '+fmt(a.adjusted_mae,2)+' mg/m³. '+(a.passed?'Passed the retrospective check for this source.':'Correction withheld.'):' · insufficient dates for a local adjustment.')+'</p>';
   }
   if(field.nla)body+='<p>US EPA · '+field.nla.length+' in-lake visits retained. Measurements and quality flags belong to their original sampling dates.</p>';
   if(field.altimetry){
      const alt=field.altimetry;
      body+='<p>ICESat-2 · '+alt.length+' matched locations inside the lake. Elevation changes are relative to the first dated value, using a WGS84 reference.</p>'+table(['Location','Overpasses','Last date','Change · m'],alt.slice(0,6).map(a=>[esc(a[1]||a[0]),a[2],a[4],fmt(a[6],2)]));
   }
   body+=stationChecks(v);
   if(g)body+='<p>Water Authority · '+g.date+' · level '+fmt(g.level,3)+' m. '+Object.entries(g.changes).map(([n,x])=>n+' days '+(x>0?'+':'')+fmt(x,2)+' m').join(' · ')+'</p>';
   if(f)body+='<p>'+esc(e.station)+' · '+f.secchi+' Secchi records. Satellite versus field chlorophyll · '+f.comparison.n+' matched dates, Spearman ρ '+fmt(f.comparison.spearman,2)+', mean absolute difference '+fmt(f.comparison.mae,2)+' mg/m³. Locations and depths differ.</p>';
   if(c)body+='<p>'+esc(c.source)+' · '+esc(c.type)+' · archive ending '+esc(c.end.slice(0,10))+'.</p>';
   if(e.icesat2_count)body+='<p>ICESat-2 · '+e.icesat2_count+' archive points inside this polygon. Heights use WGS84. See JSON for dated values.</p>';
   if(e.nla_count)body+='<p>EPA NLA · '+e.nla_count+' historical visits inside the lake. Laboratory flags are preserved in JSON.</p>';
   return body+'<p>Intake flow, filter pressure drop and current toxin levels require local measurements.</p>';
 }
 const contextName=k=>({pH:'pH',conductivity:'Conductivity',nitrite_plus_nitrate:'Nitrite + nitrate',
   oxygen_saturation:'Oxygen saturation',phosphate_unspecified:'Phosphate (unspecified)',ammonia_unspecified:'Ammonia (unspecified)',
   irrigation_withdrawal:'Irrigation canal volume'}[k]||k.replaceAll('_',' ').replace(/^./,s=>s.toUpperCase()));
 const sourceURL=(url,name)=>/^https:\/\//.test(url)?'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(name)+' ↗</a>':esc(name);
 const contextOrder=rows=>Object.keys(rows).sort((a,b)=>{
   const priority=['total_phosphorus','total_nitrogen','nitrate','ammonium','dissolved_oxygen','pH','conductivity'];
   const rank=v=>priority.indexOf(v)<0?100:priority.indexOf(v);
   return rank(a)-rank(b)||a.localeCompare(b);
 });
 function waterContext(r){
   if(r.replay||r.summaryOnly)return '';
   const c=r.chemistry,x=r.water_exchange,flow=x?.records||[];
   if(!c&&!x)return '';
   let body='';
   if(c){
     body+='<p><b>'+count(c.n)+' results</b> from '+count(c.stations)+' stations · '+esc(c.start)+' to '+esc(c.end)+'. '+
       count(c.bounds)+' are below a reported limit. These are historical station records. Conditions at an intake may differ.</p>'+
       '<div class="ol-series-table">'+table(['Parameter','Results','Below limit','Latest sample'],contextOrder(c.analytes).map(k=>{
         const v=c.analytes[k];
         return [esc(contextName(k)),count(v.n),count(v.bounds),esc(v.end)];
       }))+'</div><small>'+Object.entries(c.sources).map(([k,v])=>sourceURL(v.url,k.replaceAll('_',' '))+' · '+esc(v.license)).join('<br>')+'</small>';
   }else body+='<p>No linked station chemistry in this release.</p>';
   if(flow.length){
     body+='<p><b>Water movement</b> · Latest dated records</p>'+table(['Series','Date','Value','Method'],flow.map(f=>[
       esc(contextName(f.kind)),esc(f.latest[0]),measurement(f.latest[1])+' '+(f.unit==='m3'?'m³':'m³/s'),esc(contextName(f.method))]))+
       '<p>'+flow.map(f=>sourceURL(f.url,f.source)+' · '+esc(contextName(f.scope))+' · '+esc(f.quality)).join('<br>')+'</p>';
     if(flow.some(q=>q.scope==='one_irrigation_canal'))body+='<p>One irrigation canal only. Total withdrawals are unknown.</p>';
   }else body+='<p>Daily inflows and withdrawals are unknown here.</p>';
   if(x){
     body+='<p><b>Long-term model · '+esc(x.period)+'</b><br>'+
       (x.status==='estimated'?'Estimated average discharge '+measurement(x.discharge_m3s)+' m³/s. Estimated residence time '+(x.residence_days===0.1?'at the model floor of 0.1':measurement(x.residence_days))+' days.':
        x.status==='zero_model_discharge'?'The model reports zero discharge. Residence time is undefined.':'Discharge and residence time are unavailable.')+
       ' These historical estimates cannot describe today’s flow. '+sourceURL('https://doi.org/10.1038/ncomms13603','HydroLAKES · WaterGAP')+' · CC BY 4.0</p>';
   }
   body+='<p>These data provide context for a local check. They do not change the chlorophyll probability.</p>';
   if(server&&(c||flow.length))body+=button('water-records','Inspect results and depths')+'<div id="ol-water-list"></div>';
   return info('Nutrients and water exchange',body,!!c&&!r.windows.some(w=>w.status==='ok'));
 }
 async function waterRecords(r,g){
   const root=el('water-list');
   if(!root||root.dataset.active)return;
   root.dataset.active='true';
   root.textContent='Loading dated records…';
   try{
     const response=await fetch(endpoint+'?lake_id='+r.lake_id+'&series=1');
     if(!response.ok)throw Error();
     const payload=await response.json();
     if(!root.isConnected||serial!==g||!dialog.open)return;
     if(String(payload.lake_id)!==String(r.lake_id))throw Error();
     const {columns,observations,flows}=payload.water_context;
     const rows=observations.map(v=>Object.fromEntries(columns.map((k,i)=>[k,v[i]]))).reverse();
     if(rows.length!==(r.chemistry?.n||0))throw Error();
     const keys=contextOrder(r.chemistry?.analytes||{});
     const options=[...keys.map(k=>contextName(k)),...flows.map(f=>contextName(f.kind)+' · '+contextName(f.scope))];
     if(!options.length)throw Error();
     root.innerHTML='<label>Measurement<select id="ol-water-key">'+options.map((k,i)=>'<option value="'+i+'">'+esc(k)+'</option>').join('')+'</select></label>'+
       '<div id="ol-water-body" aria-live="polite"></div>';
     const key=el('water-key');
     let page=0;
     function drawRecords(){
       const index=key.selectedIndex;
       const series=flows[index-keys.length];
       const list=series?[...series.series].reverse():rows.filter(q=>q.analyte===keys[index]);
       const slice=list.slice(page*10,page*10+10);
       const p=el('water-body');
       const grid=series?table(['Date','Value'],slice.map(([d,x])=>[esc(d),measurement(x)+' '+(series.unit==='m3'?'m³':'m³/s')])):
         table(['Sample','Result','Station & depth','Source & method'],slice.map(v=>[
           stamp(v.date)+(v.sample_time?'<small>'+esc(v.sample_time)+' · '+esc(v.time_basis.replaceAll('_',' '))+'</small>':''),
           (v.qualifier==='lt'?'&lt;':'')+esc(v.value||v.reported_bound)+' '+esc(v.unit),
           esc(v.station)+'<small>'+depthAt(v.depth_top_m,'m',v.depth_bottom_m)+' · '+esc(v.sample_kind.replaceAll('_',' '))+'</small>',
           sourceURL(r.chemistry.sources[v.source].url,v.source.replaceAll('_',' '))+'<small>'+
           [v.method,v.filtration==='unknown'?'Filtration unknown':v.filtration,v.pretreatment,v.ec_temperature_c?v.ec_temperature_c+' °C':'',v.flag].filter(Boolean).map(esc).join(' · ')+'</small>'
         ]));
       p.innerHTML='<p>'+count(page*10+1)+'–'+count(page*10+slice.length)+' of '+count(list.length)+'</p><div class="ol-series-table">'+grid+'</div>'+
         (page?button('water-newer','Newer'):'')+((page+1)*10<list.length?button('water-older','Older'):'')+
         (series?'':'<p>“&lt;” marks a limit. Compare the same station, depth, units and method. Exact intake coordinates are unknown.</p>');
       if(el('water-newer'))el('water-newer').onclick=()=>{page--;drawRecords()};
       if(el('water-older'))el('water-older').onclick=()=>{page++;drawRecords()};
     }
     key.onchange=()=>{page=0;drawRecords()};
     drawRecords();el('water-records').hidden=true;
   }catch{
     root.textContent='Could not load this series. Select Inspect to try again.';
     delete root.dataset.active;
   }
 }
 function recentChlorophyll(r){
   const row=r.water_since_2023?.olci?.latest;
   if(!row||!row[2]||r.replay||row[0]<date(r.issued,-30))return '';
   const [d,n,total,chl]=row,c=r.olci_comparison,s=c?.screened;
   const used=r.windows.filter(w=>w.mode==='olci');
   const available=r.windows.some(w=>w.status==='ok');
   const check={low_coverage:'Too few valid cells for the model.',within_processing_delay:'Inside the three-day processing window.',optical_range:'Outside the model’s chlorophyll range.'};
   const use=!available?'The archive is too short or sparse for this forecast.':used.length?
     'Forecast input · '+used.map(w=>'+'+w.lead+' days uses '+dates.format(day(w.input_date))).join(' · ')+'.':
     'The forecast does not use Sentinel-3 chlorophyll.';
   const summary='<p class="ol-note"><b>Sentinel-3 · '+dates.format(day(d))+'</b> · chlorophyll-a '+fmt(chl,2)+' mg/m³ across '+n+' of '+total+' interior cells. '+
     (check[c?.latest_check]?check[c.latest_check]+' ':'')+use+'</p>';
   if(!s)return summary;
   const delta=v=>(v>0?'+':'')+fmt(v,3);
   const sample=(label,v)=>[label+'<small>'+dates.format(day(v.date))+'</small>',fmt(v.mean,2),fmt(v.sd,2),v.valid+' / '+v.total];
   const samples=[sample('Screened',s)];
   if(c.previous)samples.push(sample('Earlier',c.previous));
   const days=c.reference.reduce((sum,a)=>sum+a.dates.length,0);
   const rate=c.previous?delta(c.change_per_day)+' mg/m³ per day over '+c.elapsed_days+(c.elapsed_days===1?' day.':' days.'):
     'No earlier qualifying observation in the previous 14 days.';
   const seasonal=c.reference_median==null?'Seasonal comparison unavailable. It requires four dates across at least two prior seasons.':
     'Difference from the seasonal median of '+fmt(c.reference_median,2)+' mg/m³ · '+delta(c.difference)+' mg/m³. Each season carries equal weight.';
   const detail=table(['Observation','Mean','Spatial SD','Cells'],samples)+
     '<p>Chlorophyll a in mg/m³. '+rate+' '+seasonal+'</p>'+
     '<small>Earlier seasons · '+days+' qualifying dates within 30 days of each of the last three anniversaries.'+
     (days?' '+c.reference.map(a=>a.center.slice(0,4)+' · '+a.dates.length).join(' / ')+'.':'')+'</small>'+
     '<p>We use scenes at least three days old with at least three valid cells and 25% coverage. The sampled cells can change between dates. A difference in means can reflect cloud cover or location.</p>'+
     '<small>These comparisons use Sentinel-3 OLCI on its own scale. They do not adjust the weekly probability or identify a bloom at the intake.</small>';
   return summary+info('Compare Sentinel-3 readings',detail);
 }
 function glcdHistory(r){
   const glcd=r.glcd_outlook,windows=glcd?.windows?.filter(w=>w.archive_update);
   if(!windows?.length)return '';
   const rows=windows.map(w=>{
     const a=w.archive_update;
     return ['+'+w.lead+' days<small>'+(w.primary?'Primary':'Additional')+'</small>',
       pct(a.season_before_2023,1),pct(a.season,1),count(a.since_2023_days)+(a.latest?'<small>'+esc(a.latest)+'</small>':'')];
   });
   const title=windows.some(w=>!w.primary)?'Second chlorophyll estimate · MODIS':'MODIS seasonal history';
   return info(title,
     '<p>GLCD250-MOD · weekly chlorophyll above '+fmt(windows[0].p80,2)+' mg/m³. The columns compare the same seasonal calculation with and without observations from 2023 and 2024.</p>'+
     table(['Lead','To 2022','To 2024','Added days'],rows)+
     '<p>Added days fall within 28 calendar days of the target week’s midpoint in earlier years. The date is the last of these observations. Estimates use the local GLCD threshold. Keep the two satellite products separate.</p>',
     windows.some(w=>!w.primary));
 }
 function archiveAge(days){
   const audits=days.filter(w=>w.history_check);
   if(!audits.length)return '';
   const grouped=new Map(audits.map(w=>[w.history_check.product,w.history_check]));
   return '<p class="ol-note">'+[...grouped.values()].map(a=>esc(a.product)+' chlorophyll archive ends '+esc(a.last_archive_day)+' ('+count(a.age_days)+' days ago).').join(' ')+
     ' Current accuracy is unknown. Historical AUC with a similar gap · '+audits.map(w=>'+'+w.lead+' days '+fmt(w.history_check.auc_gap,3)).join(' · ')+'.</p>';
 }
 const levelFor=(r,w)=>r.replay?null:r.level_forecast?.windows?.find(a=>a.lead===w.lead);
 function checks(v){
   const days=v.windows.filter(w=>w.validation&&!w.enso?.applied&&!levelFor(v,w)?.applied);
   const climate=(v.windows.some(w=>w.enso?.applied)?'<p>See El Niño &amp; La Niña for the local tests of the RONI adjustment.</p>':'')+
     (v.windows.some(w=>levelFor(v,w)?.applied)?'<p>See Water level and chlorophyll for the tests of the level adjustment.</p>':'');
   if(!days.length)return climate||'<p>Model tests are unavailable for these weeks.</p>';
   const history=days.filter(w=>w.history_check);
   const stress=history.length?'<p>Historical seasonal estimates. AUC measures how well forecasts rank weeks. Lower Brier scores mean smaller probability errors. Each comparison uses the same weeks, with at least two target days. Current forecast accuracy is unknown.</p>'+
    history.map(w=>{
      const a=w.history_check;
      return '<h3>'+esc(a.product)+' · +'+w.lead+' days</h3><p>'+esc(a.period)+' · '+count(a.weeks)+' weeks at '+count(a.lakes)+' lakes. The archive was cut off before each historical issue.</p>'+
        table(['Gap','AUC','Brier'],[['60 days',fmt(a.auc_60,3),fmt(a.brier_60,4)],[count(a.history_gap_days)+' days',fmt(a.auc_gap,3),fmt(a.brier_gap,4)]]);
    }).join(''):'';
   if(history.length===days.length)return climate+stress;
   const rows=days.filter(w=>!w.history_check).map(w=>{const z=w.benchmark||w.validation;return ['+'+w.lead,z.lakes,z.n,fmt(z.auc,3),fmt(z.brier,3),fmt(z.season_brier,3)]});
   const notes=[];
   if(days.some(w=>!w.product&&!w.sensor_test))notes.push('Lakes_cci · fit 2017–2019, calibration 2020, spatial holdout in 2021–2022.');
   if(days.some(w=>w.sensor_test))notes.push('Cross-sensor model · fit through 2020, development 2021 and temporal test 2022. Some regions were also held out.');
   if(days.some(w=>w.product==='GLCD250-MOD'))notes.push('GLCD250-MOD · separate threshold and spatial holdout in 2023–2024.');
   if(days.some(w=>w.mode==='atmosphere'))notes.push('Weather update · recent departures from the same season in earlier years. Small historical gains can vary by region.');
   return climate+stress+'<p>'+notes.join(' ')+' Historical tests assume processing delays. Only observable weeks can be checked.</p>'+
     table(['Lead','Lakes','Weeks','AUC','Brier','Season'],rows)+'<p>Lower Brier is better. The last column uses updated seasonal frequencies. These are group results. Validation refers to the product, years and group listed here. Weekly satellite values cannot confirm toxicity.</p>'+
     (days[0].weather_experiment?'<p>The experimental ERA5 model was assessed separately on '+days[0].weather_experiment.validation.lakes+' held-out lakes at D + 14. It uses historic air temperature, pressure, rain, radiation, wind speed and direction. Forecasts from EC46 are shown separately.</p>':'');
 }
 function paint(s){
   if(!el('map'))return;
   const canvas=el('map'),[h,w]=s.grid;
   canvas.width=w;canvas.height=h;
   const ctx=canvas.getContext('2d');
   [...s.recent.map].forEach((cell,i)=>{if(cell==='0')return;ctx.fillStyle=['','#5c7077','#3383a2','#f3c382'][Number(cell)];ctx.fillRect(i%w,Math.floor(i/w),1,1);});
 }
 function fieldContext(r){
   if(r.replay)return '';
   const observed=r.taxon_summary,link=r.water_supply_link;
   let html='';
   if(observed){
     const o=observed;
     const datesText=o.first===o.last?esc(o.first):esc(o.first)+' – '+esc(o.last);
     html+=info('Algae recorded here','<p><b>'+count(o.taxa)+(o.taxa===1?' taxon':' taxa')+'</b> · '+count(o.records)+(o.records===1?' record':' records')+
       ' across '+count(o.lake_days)+(o.lake_days===1?' date':' dates')+' · '+datesText+'</p>'+
       '<p>These records describe past samples. Current presence and toxin levels are unknown.</p>'+button('records','View dated records'),true);
   }
   if(link){
     html+=info('Water supply connection','<p>'+esc(link.system)+' lists this lake as its water source. The map marker identifies the lake. The intake location is unknown.</p>'+
       '<p>Plant pressure readings are kept separate. There are no paired lake samples and filter measurements here.</p>'+
       '<a class="ol-action" target="_blank" rel="noopener noreferrer" href="'+esc(link.inventory)+'">Oregon water system inventory</a>',true);
   }
   return html;
 }
 // Keep climate experiments local to this view. Only the API can change a forecast.
 const ensoPanel=(()=>{
   const months=new Intl.DateTimeFormat('en-GB',{month:'short',year:'numeric',timeZone:'UTC'});
   function season(month){
     if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(month))return 'Period unavailable';
     const [year,m]=month.split('-').map(Number);
     return months.formatRange(new Date(Date.UTC(year,m-2,1)),new Date(Date.UTC(year,m,1)));
   }
   const signed=v=>Number.isFinite(v)?(v>0?'+':'')+fmt(v):'—';
   const temp=v=>Number.isFinite(v)?signed(v)+' °C':'Unavailable';
   const reasons={
     no_forecast:'No chlorophyll forecast',no_index:'Index unavailable',no_history:'Too little local history',
     outside_range:'Outside local training range',experimental:'Experimental only',applied:'In forecast',replay:'Historical replay'
   };
   const choices={observed:'Observed',neutral:'Neutral',warm:'Strong warm',cold:'Cold'};
   function estimate(w,choice){
     const e=w.enso;
     if(!Number.isFinite(e?.baseline))return null;
     return choice==='observed'?e.candidate:e.scenarios?.[choice];
   }
   function compare(windows,choice){
     if(!windows.some(w=>w.enso?.support)){
       return '<p>'+windows.map(w=>'+'+w.lead+' days · '+(reasons[w.enso?.status]||'No local estimate')).join('<br>')+'</p>';
     }
     const values=windows.map(w=>estimate(w,choice));
     const delta=values.map((v,i)=>{
       if(!Number.isFinite(v))return '—';
       const d=100*(v-windows[i].enso.baseline);
       return d!==0&&Math.abs(d)<.05?(d>0?'+':'−')+'&lt;0.1':signed(d);
     });
     const observed=choice==='observed';
     const usage=windows.map((w,i)=>observed?reasons[w.enso?.status]||'Unavailable':
       Number.isFinite(values[i])?'Scenario only':w.enso?.support?'Outside range':reasons[w.enso?.status]||'Unavailable');
     return table(['High chlorophyll',...windows.map(w=>'+'+w.lead+' days')],[
       ['Without ENSO',...windows.map(w=>pct(w.enso?.baseline,1))],
       [observed?'With observed RONI':choices[choice]+' scenario',...values.map(v=>'<b>'+pct(v,1)+'</b>')],
       ['Change (percentage points)',...delta],
       ['Use',...usage]
     ])+'<small>Only values within the local training range are shown. Switching scenarios leaves the issued forecast unchanged.</small>';
   }
   function localWeather(r,choice){
     const x=r.enso.value;
     const band=choice!=='observed'?choice:!Number.isFinite(x)?null:x>=.5?'warm':x<=-.5?'cold':'neutral';
     const weather=r.windows.map(w=>w.enso?.weather);
     if(!band||!weather.some(a=>a?.bands))return '';
     const rows=weather.map(a=>a?.bands?.[band]);
     const headers=weather.map((a,i)=>'+'+r.windows[i].lead+(a?.target_month?' · '+new Date(Date.UTC(2000,a.target_month-1,1)).toLocaleString('en-GB',{month:'short',timeZone:'UTC'}):''));
     return '<h3>Local weather history · '+band+' years</h3>'+
       table(['NASA POWER',...headers],[
         ['Mean air (°C)',...rows.map(a=>fmt(a?.air_c))],
         ['Rain per 7 days (mm)',...rows.map(a=>fmt(a?.rain_mm))],
         ['Years',...rows.map(a=>a?count(a.years):'—')]
       ])+'<small>Historical monthly averages for the month containing each target week’s midpoint. Rain is scaled to seven days. These are local grid estimates, separate from the weather forecast.</small>';
   }
   function results(r,choice){
     return compare(r.windows,choice)+localWeather(r,choice);
   }
   function evidence(windows){
     const rows=windows.filter(w=>w.enso?.support).map(w=>{
       const {support:s,screen,validation:v}=w.enso;
       const error=(name,test)=>test&&Number.isFinite(test.brier)&&Number.isFinite(test.baseline_brier)?
         '<br>'+name+' · '+count(test.weeks)+' weeks · '+fmt(test.baseline_brier,4)+' → '+fmt(test.brier,4):'';
       return '<p><b>+'+w.lead+' days · '+esc(w.product||'Lakes_cci')+'</b> · '+count(s.weeks)+' training weeks over '+count(s.years)+
         ' years. RONI range '+signed(s.min)+' to '+temp(s.max)+'.'+error('Screening 2017–20',screen)+
         (error(w.product==='GLCD250-MOD'?'Test 2021–24':'Test 2021–22',v)||'<br>Insufficient local test data.')+'</p>';
     });
     const tests=rows.length?'<p><b>Seasonal model test</b> · Brier error without → with RONI. Lower is better. These tests do not validate adjustments to forecasts using recent water or weather observations.</p>'+rows.join(''):'';
     const weather=windows.map(w=>w.enso?.weather);
     const history=weather.some(Boolean)?
       table(['NASA POWER',...windows.map(w=>'+'+w.lead+' days')],[
         ['Period',...weather.map(a=>a?esc(a.start_year)+'–'+esc(a.end_year):'—')],
         ['Warm / neutral years',...weather.map(a=>a?count(a.warm_years)+' / '+count(a.neutral_years):'—')],
         ['Air temperature (°C)',...weather.map(a=>signed(a?.air_delta_c))],
         ['Rain per 7 days (mm)',...weather.map(a=>signed(a?.rain_delta_mm))]
       ])+'<small>Warm minus neutral years in the local grid cell. Warm and cold bands start at +0.5 and −0.5 °C. Values between them are neutral. A dash marks insufficient data. These differences cannot establish cause or measure runoff.</small>':
       '<small>No local weather comparison available from NASA POWER.</small>';
     return info('Local history and model checks',tests+history);
   }
   function render(r,context){
     if(!r.enso||r.replay)return '';
     const {enso:x,windows}=r;
     const applied=windows.filter(w=>w.enso?.applied);
     const available=choice=>windows.some(w=>Number.isFinite(estimate(w,choice))||w.enso?.weather?.bands?.[choice]);
     const controls=Object.keys(choices).some(available);
     const status=applied.length?'In forecast · '+applied.map(w=>'+'+w.lead).join(' and ')+' days':
       windows.some(w=>w.enso?.support)?'Experimental only':controls?'Weather history':'No adjustment';
     const values={observed:x.value,neutral:0,warm:2,cold:-1};
     const latest=x.latest;
     const buttons=Object.keys(choices).map(k=>'<button type="button" data-enso="'+k+'" aria-pressed="'+(k==='observed')+'"'+
       (k!=='observed'&&!available(k)?' disabled':'')+'>'+choices[k]+'<span>'+temp(values[k])+'</span></button>');
     return '<details id="ol-enso" data-context="'+esc(context)+'"><summary><span>El Niño &amp; La Niña</span>'+
       '<span class="ol-enso-summary">RONI '+temp(x.value)+' · '+status+'</span></summary>'+
       '<p><b>'+season(x.month)+' · '+temp(x.value)+'</b> · The three-month Pacific index is centred five months before issue to allow for NOAA revisions.'+
       (latest?.month>x.month&&Number.isFinite(latest.value)?' The newer '+season(latest.month)+' estimate of '+temp(latest.value)+' is provisional and excluded.':'')+'</p>'+
       (!applied.length&&book.counts?.enso_groups_worse===4&&windows.some(w=>w.enso?.status==='experimental')?
         '<p><b>Experimental only.</b> In this release, adding RONI increased the average error across test lakes for both satellite products at both horizons.</p>':'')+
       (controls?'<div class="ol-enso-options" role="group" aria-label="Compare RONI scenarios">'+buttons.join('')+'</div>':'')+
       '<div id="ol-enso-results" aria-live="polite" aria-atomic="true">'+results(r,'observed')+'</div>'+
       '<small>'+sourceURL(x.source,'NOAA CPC · Relative Oceanic Niño Index')+(x.retrieved?' · Retrieved '+esc(x.retrieved):'')+
         (windows.some(w=>w.enso?.weather)?' · '+sourceURL('https://power.larc.nasa.gov/docs/services/api/temporal/monthly/','NASA POWER · Monthly weather'):'')+'</small>'+
       evidence(windows)+'</details>';
   }
   function connect(r,prev){
     const panel=el('enso');
     if(!panel)return;
     const options=[...panel.querySelectorAll('[data-enso]')];
     const select=button=>{
       for(const item of options)item.setAttribute('aria-pressed',String(button===item));
       el('enso-results').innerHTML=results(r,button.dataset.enso);
     };
     for(const item of options)item.onclick=()=>select(item);
     if(prev?.dataset.context!==panel.dataset.context)return;
     panel.open=prev.open;
     panel.querySelector('details').open=prev.querySelector('details').open;
     const prior=prev.querySelector('[aria-pressed=true]')?.dataset.enso;
     const chosen=options.find(item=>item.dataset.enso===prior&&!item.disabled);
     if(chosen)select(chosen);
   }
   return {render,connect};
 })();
 function levelForecast(r,context){
   const data=r.level_forecast;
   if(!data||r.replay)return '';
   const labels={no_forecast:'No chlorophyll forecast',insufficient_history:'Too little history',
     stale:'Level reading too old',out_of_range:'Outside training range',unsupported_mode:'Forecast method untested',
     missing_window:'Incomplete level record',experimental:'Experimental only',no_change:'No change'};
   const windows=[14,30].map(lead=>data.windows?.find(w=>w.lead===lead)||{lead,status:'missing_window'});
   const used=windows.filter(w=>w.applied);
   const status=used.length?'In forecast · '+used.map(w=>'+'+w.lead).join(' and ')+' days':
     windows.some(w=>w.status==='experimental')?'Experimental only':'No adjustment';
   const source=sourceURL(data.url,data.source||'Water level observations');
   const value=data.latest_m??data.last_m;
   const readings=n=>count(n)+(n===1?' reading':' readings');
   const latest=[Number.isFinite(value)?'Latest level <b>'+fmt(value,3)+' m</b>':'Level unavailable',
     esc(data.last),data.provisional?'Preliminary':'',esc(data.datum),Number.isFinite(data.n)?readings(data.n):''].filter(Boolean).join(' · ');
   // A single gauge or satellite track usually supplies both horizons.
   const samples=windows.map(w=>{
     if(!Number.isFinite(w.level_m))return '';
     const width=w.window_days||data.window_days;
     const mean=(width?count(width)+'-day mean':'Mean level')+' <b>'+fmt(w.level_m,3)+' m</b>';
     const delta=Number.isFinite(w.change_m)?' · '+(w.change_m>0?'+':'')+fmt(w.change_m,3)+' m vs. the window '+count(w.shift_days??28)+' days earlier':'';
     return mean+(w.through?' through '+stamp(w.through):'')+delta+
       (w.counts?' ('+readings(w.counts[0])+' vs. '+count(w.counts[1])+')':'');
   });
   const sampleText=samples[0]===samples[1]?samples[0]:samples.map((s,i)=>s?'+'+windows[i].lead+' days · '+s:'').filter(Boolean).join('<br>');
   const rows=[];
   const add=(label,fn)=>rows.push([label,...windows.map(fn)]);
   add('Without level',w=>pct(w.baseline,1));
   add('With level',w=>pct(w.candidate,1));
   add('Use',w=>(w.applied?'<b>In forecast</b>':labels[w.status]||'Unavailable')+
     (w.provisional?'<small class="ol-warn">Preliminary readings</small>':'')+
     (w.status==='experimental'&&w.complete===false?'<small>Sparse readings</small>':''));
   const sample=windows.find(w=>w.window_end);
   const tests=windows.filter(w=>w.validation).map(w=>{
     const v=w.validation;
     const years=Object.keys(v.years||{}).sort();
     return '<p>+'+w.lead+' days'+(years.length?' · '+esc(years.join(', ')):'')+' · '+count(v.weeks)+' weeks · '+count(v.events)+' exceedances. Brier error '+
       fmt(v.baseline_brier,4)+' → '+fmt(v.brier,4)+'.'+
       (Number.isFinite(v.auc)&&Number.isFinite(v.baseline_auc)?' AUC '+fmt(v.baseline_auc,3)+' → '+fmt(v.auc,3)+'.':'')+
       (v.passed===false?' The level adjustment did not pass all checks.':'')+'</p>';
   });
   return '<details id="ol-level" data-context="'+esc(context)+'"><summary><span>Water level and chlorophyll</span>'+
     '<span class="ol-level-summary">'+status+'</span></summary>'+
     '<p>'+latest+' · '+source+'</p>'+(sampleText?'<p>'+sampleText+'</p>':'')+
     (sample?'<small>Only readings through '+esc(sample.window_end)+' are eligible ('+count(sample.lag_days)+' days before issue).</small>':'')+
     table(['High chlorophyll','+14 days','+30 days'],rows)+
     (windows.some(w=>w.status==='experimental')?'<small>Experimental estimates leave the issued probability unchanged.</small>':'')+
     (r.windows.some(w=>w.enso?.support)&&windows.some(w=>Number.isFinite(w.candidate))?'<small>ENSO scenarios start from the issued forecast. Keep the two comparisons separate.</small>':'')+
     (tests.length?info('Historical checks without and with water level',
       '<p>Lower Brier error means better probability estimates. Higher AUC means better ranking. Performance can change over time.</p>'+tests.join('')):'')+
     (data.limitations?'<small>'+esc(data.limitations)+'</small>':'')+
     '</details>';
 }
 async function showAlgae(target,model){
   const v=await AlgaDocAlgae.enrich(model);
   if(!target.isConnected)return;
   const section=target.parentElement;
   for(const w of v.windows){
     const result=section.querySelector('[data-horizon="'+w.lead+'"] .ol-verdict');
     if(result&&w.check)result.insertAdjacentHTML('afterend','<span class="ol-accuracy">Past accuracy '+pct(w.check.accuracy)+'</span>');
   }
   target.innerHTML=AlgaDocAlgae.conditional(v)||AlgaDocAlgae.stationTable(v.local,true);
   if(v.local)AlgaDocAlgae.load('taxa').then(taxa=>AlgaDocAlgae.addProfiles(target,taxa)).catch(()=>{});
   const explain=section.querySelector('#ol-confidence');
   if(explain&&(v.local||v.candidates.length||v.windows.some(w=>w.check)))explain.innerHTML=info('Bloom signal and species estimates',AlgaDocAlgae.confidence(v,true)+(v.local?AlgaDocAlgae.stationMethods(v.local,false):''));
 }
 function draw(r){
   const previousIntake=el('intake');
   const activeIntake=previousIntake?.contains(document.activeElement)?document.activeElement:null;
   // A user may start reading the cached taxon list before the full API card arrives.
   const prior=document.getElementById('taxon-ref'),climate=el('enso'),previousLevel=el('level');
   const solutions=r.replay?null:window.AlgaDocSolutionView;
   const previousSolutions=el('solutions');
   const activeSolution=previousSolutions?.contains(document.activeElement)?document.activeElement:null;
   const activeClimate=climate?.contains(document.activeElement)?document.activeElement:null;
   const context=[r.lake_id,r.issued,!!r.replay].join('/');
   const keep=prior?.open&&prior.dataset.context===context;
   const anchor=keep?prior.getBoundingClientRect().top:0;
   const focus=keep&&prior.contains(document.activeElement)?document.activeElement:null;
   const row=book.catalogue[r.lake_id],name=row?.[0]||selection.name||'Lake '+r.lake_id;
   const forecasts=r.windows.filter(w=>w.status==='ok');
   const products=new Set(forecasts.map(w=>w.product||'Lakes_cci'));
   const sameGap=!forecasts.length&&r.windows.every(w=>w.status===r.windows[0].status);
   const seasonal=forecasts.length&&forecasts.every(w=>w.mode==='season'&&!levelFor(r,w)?.applied);
   const headline=products.size>1?'Chance of high chlorophyll-a. Each satellite product has a different local threshold.':
     forecasts.length?'Chance of weekly chlorophyll-a above <b>'+fmt(forecasts[0].p80,2)+' mg/m³</b>.'+(seasonal?' Based on seasonal records.':''):
     sameGap?esc(reason[r.windows[0].status]||'No chlorophyll forecast for these weeks.'):'No chlorophyll forecast for these weeks.';
   const scope='<p>HydroLAKES ID '+r.lake_id+(row?.[4]?' · '+count(row[5])+' of '+count(row[4])+' days met the data requirements':'')+'</p>';
   const sources='<small>Shahvaran et al. / ESA Lakes_cci v2.1 · HydroLAKES · Copernicus Sentinel-2 · USGS Landsat · ECMWF via Open-Meteo</small>';
   const definition='<p>Each week uses the median of available daily satellite estimates. The threshold is the 80th percentile of this lake’s daily chlorophyll-a in 2002–2016.</p>';
   const prev=el('view').dataset.context===context?new Set([...el('view').querySelectorAll('details.ol-group[open]')].map(e=>e.id)):new Set();
   el('view').dataset.context=context;
   const group=(id,label,body)=>body?'<details class="ol-group" id="ol-'+id+'"'+(prev.has('ol-'+id)?' open':'')+'><summary>'+label+'</summary>'+body+'</details>':'';
   const model=!r.replay&&typeof AlgaDocAlgae!=='undefined'?AlgaDocAlgae.fromOutlook(r.lake_id,book,r):null;
   const stationLink=Number(r.lake_id)===1414&&!r.replay?'<a href="AlgaDoc-bloom.html?site=kinneret">Species and sample history ↗</a>':'';
   const chl=r.olci_comparison?.screened;
   const last=!r.replay&&Number.isFinite(chl?.mean)&&chl.date>=date(r.issued,-30)&&chl.date<=r.issued?
     '<span>Sentinel-3 · '+dates.format(day(chl.date))+' &nbsp; <b>'+fmt(chl.mean,2)+' mg/m³</b></span>':'';
   const replay=server?'<div class="ol-replay"><label>Historical issue date <input aria-label="Replay issue date" id="ol-date" type="date" min="2021-01-01" max="2022-11-25" value="'+(r.replay?r.issued:'2022-06-05')+'"></label>'+button('replay','Replay')+'</div>':'';
   el('view').innerHTML='<div class="ol-heading"><div><h2>'+esc(name)+'</h2>'+
    (row?.[1]?'<div class="ol-country">'+esc(row[1])+'</div>':'')+'</div>'+issued(r.issued,r.replay)+'</div>'+
    '<p class="ol-intro">'+(model?.hasForecast?'<b>Bloom signal</b> · ':'')+headline+'</p>'+(sameGap?'':'<div class="ol-pair">'+r.windows.map(w=>card(w,products.size>1,levelFor(r,w),model?.windows.some(t=>t.lead===w.lead&&t.probability!=null))).join('')+'</div>')+
    (model?'<div id="ol-algae"></div>':'')+
    (last||stationLink?'<div class="ol-snapshot">'+last+stationLink+'</div>':'')+
    archiveAge(forecasts)+(forecasts.length?'<p class="ol-note">A lake-wide estimate cannot confirm a bloom, identify toxins or predict filter blockage at an intake.</p>':'')+
    fieldContext(r)+(solutions?.shell()||'')+
    (r.replay?'':'<div id="ol-intake"></div>')+taxonReference.panel()+
    group('observations','Water measurements and history',
      recentChlorophyll(r)+(r.replay?'':waterTimeline(r))+hydrology(r)+temperatureLayers(r.temperature_layers)+waterContext(r))+
    group('imagery','Satellite imagery and trends',ndciReview(r)+
      (r.replay||r.summaryOnly?'':info('Satellite change and temperature',optical(r.spatial)+(server&&!hosted?button('scan','Refresh imagery')+'<p id="ol-progress" role="status"></p>':''),!!r.spatial?.recent))+
      opticalHistory(r.optical_history)+glcdHistory(r)+aquaTable(r.aqua_outlook))+
    group('climate','Weather, climate and water level',
      (r.replay||r.summaryOnly?'':info('Weather forecast',wx(r.windows,r)))+ensoPanel.render(r,context)+levelForecast(r,context)+propertyTable(r.windows))+
    group('methods','Sources and forecast accuracy',scope+measurements(r)+sources+'<div id="ol-confidence"></div>'+
      (forecasts.length?info('Forecast method and accuracy',definition+forecasts.map(method).join('')+checks(r)):''))+
    (replay?group('archive','Historical replay',replay):'')+
    (r.replay?'':'<div class="ol-links"><a id="ol-plan" href="AlgaDoc-operator.html?lake='+encodeURIComponent(r.lake_id)+'">Reservoir sampling plan ↗</a>'+
      (stationLink?'':'<a href="AlgaDoc-bloom.html?upload=1">Test a station record ↗</a>')+'</div>')+
    '<div class="ol-actions">'+button('save','Download JSON')+(server?button('refresh',r.replay?'Latest forecast':'Refresh forecast'):'')+'</div>'+
    '<p id="ol-note" role="status">'+(r.unavailable?.length?'Unavailable · '+r.unavailable.map(k=>esc(({ec46:'ECMWF forecast',era5:'ERA5 weather',gauge:'Water level'})[k]||k)).join(', '):'')+'</p>';
   if(model)showAlgae(el('algae'),model).catch(()=>{/* Primary satellite estimates remain available. */});
   const assessment=solutions?.connect(el('solutions'),r,previousSolutions);
   if(el('intake')&&window.AlgaDocIntake){
     const reuse=previousIntake?.dataset.context===context;
     if(reuse)el('intake').replaceWith(previousIntake);
     el('intake').dataset.context=context;
     window.AlgaDocIntake.mount(el('intake'),{type:'lake',id:r.lake_id,name},r);
     if(reuse)activeIntake?.focus({preventScroll:true});
     else for(const panel of el('intake').children){
       if(location.hash==='#outlook/'+r.lake_id+'/'+panel.dataset.tool){
         panel.open=true;
         requestAnimationFrame(()=>panel.isConnected&&panel.scrollIntoView({block:'start'}));
       }
     }
   }
   if(assessment&&activeSolution&&previousSolutions.dataset.solutionLake===String(r.lake_id)){
     const focusable='summary,button,input,select';
     const n=[...previousSolutions.querySelectorAll(focusable)].indexOf(activeSolution);
     if(n>=0)el('solutions').querySelectorAll(focusable)[n]?.focus({preventScroll:true});
   }
   ensoPanel.connect(r,climate);
   if(el('level')&&previousLevel?.dataset.context===context){
     el('level').open=previousLevel.open;
     const test=el('level').querySelector('details');
     if(test)test.open=!!previousLevel.querySelector('details')?.open;
   }
   const linkedPanel=location.hash==='#outlook/'+r.lake_id+'/level'&&!previousLevel?el('level'):
     location.hash==='#outlook/'+r.lake_id+'/enso'&&!climate?el('enso'):null;
   if(linkedPanel){
     const panel=linkedPanel;
     el('climate').open=true;
     panel.open=true;
     requestAnimationFrame(()=>{
       if(panel.isConnected&&panel.open)dialog.scrollTop+=panel.getBoundingClientRect().top-dialog.querySelector('.ol-bar').getBoundingClientRect().bottom-12;
     });
   }
   if(activeClimate&&climate.dataset.context===context){
     const focusable='summary,button,a';
     const n=[...climate.querySelectorAll(focusable)].indexOf(activeClimate);
     el('enso')?.querySelectorAll(focusable)[n]?.focus({preventScroll:true});
   }
   paint(r.spatial);
   for(const link of el('view').querySelectorAll('[data-station]')){
     link.onclick=()=>{
       const site=r.ndci_review.stations[Number(link.dataset.station)].site;
       window.satelliteHistory.open({x:site.lon,y:site.lat,name:site.name});
     };
   }
   const taxonPanel=document.getElementById('taxon-ref');
   if(keep){
     taxonPanel.replaceWith(prior);
     if(focus)focus.focus({preventScroll:true});
     dialog.scrollTop+=prior.getBoundingClientRect().top-anchor;
   }else{
     taxonPanel.dataset.context=context;
     taxonReference.connect(r.lake_id);
   }
   if(el('records'))el('records').onclick=()=>{
     const panel=document.getElementById('taxon-ref');
     if(!panel)return;
     panel.open=true;
     panel.scrollIntoView({block:'start'});
     panel.querySelector('summary')?.focus({preventScroll:true});
   };
   if(el('water-records'))el('water-records').onclick=()=>waterRecords(r,serial);
   if(el('series'))el('series').onclick=()=>seriesView(r,serial);
   // Carry only the public weekly estimates on the screen, never intake coordinates or user input.
   // A refreshed card can differ from the last published atlas on the same issue date.
   if(el('plan')&&server&&!r.summaryOnly&&!r.replay){
     const href=el('plan').href;
     el('plan').onclick=e=>{
       const time=Date.now();
       try{
         const windows=r.windows.map(({lead,status,mode,product,input_date,probability,p80})=>
           ({lead,status,mode,product:product||'Lakes_cci',input_date,probability,p80}));
         sessionStorage.setItem('AlgaDoc.weekly',JSON.stringify({time,id:String(r.lake_id),issued:r.issued,windows}));
         e.currentTarget.href=href+'&card='+time;
       }catch{e.currentTarget.href=href+'&card=unavailable'}
     };
   }
   el('save').onclick=async e=>{
     const button=e.currentTarget;
     const intake=el('intake');
     const report=assessment?{...r,solutions:await assessment()}:r;
     const local=await window.AlgaDocIntake?.reports(intake);
     if(!dialog.open)return;
     if(!button.isConnected){
       // A fresh card reused the same sample form while the archive was loading.
       if(intake?.isConnected&&intake===el('intake'))el('save')?.click();
       return;
     }
     const url=URL.createObjectURL(new Blob([JSON.stringify({...report,...local},null,2)],{type:'application/json'}));
     const a=document.createElement('a');a.href=url;a.download='AlgaDoc-'+r.lake_id+'-'+r.issued+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
   };
   if(el('refresh'))el('refresh').onclick=()=>loadSite(selection,'refresh');
   if(el('replay'))el('replay').onclick=()=>{if(el('date').reportValidity()&&el('date').value)loadSite(selection,'date='+el('date').value)};
   if(el('scan'))el('scan').onclick=()=>scan(r,serial,true);
 }
 async function scan(r,g,start){
   if(!dialog.open||serial!==g)return;
   el('scan').disabled=true;
   el('progress').textContent='Checking Landsat and Sentinel-2 scenes. Large lakes may take several minutes.';
   try{
     const res=await fetch(endpoint+(start?'':'?map=1&lake_id='+r.lake_id),start?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lake_id:r.lake_id})}:{});
     const obj=await res.json();
     if(serial!==g||!dialog.open)return;
     if(obj.state==='running'){poll=setTimeout(()=>scan(r,g,false),4000);return;}
     if(obj.state==='ready'){draw({...r,spatial:obj.spatial,ndci_review:obj.ndci_review,evidence:{...r.evidence,...obj.evidence}});return;}
     throw Error(obj.state==='empty'?'No qualifying image in the search window.':'Imagery service busy or unavailable.');
   }catch(e){if(serial===g&&el('progress')){el('progress').textContent=e.message;el('scan').disabled=false;}}
 }
 function saved(i){
   if(book.examples[i])return book.examples[i];
   const row=book.catalogue[i];if(!row)return null;
   const climate=book.enso_windows?.[i],cells=climate?book.enso_cells[climate[0]]:null;
   const localClimate=j=>climate?{...(climate[j+1]||{status:'no_forecast',baseline:null,candidate:null,applied:false,scenarios:{neutral:null,warm:null,cold:null},support:null,validation:null}),weather:cells[cells.length===1?0:j]}:undefined;
   return {lake_id:Number(i),issued:book.issued,scope:'lake',summaryOnly:true,level_forecast:book.level_forecasts?.[i],enso:book.enso,ndci_review:book.ndci_reviews?.[i],taxon_summary:book.taxon_by_lake?.[i],water_supply_link:book.plant_sources?.[i],windows:[14,30].map((lead,j)=>({lead,enso:localClimate(j),status:row[9+j],probability:row[7+j],p80:j?(row[18]??row[6]):row[6],product:row[16+j],start:date(book.issued,lead),end:date(book.issued,lead+6),mode:row[12+j*2]||'season',input_date:row[13+j*2]}))};
 }
 async function requestSite(query){
   const response=await fetch(endpoint+'?'+query);
   if(!response.ok)throw Error('Forecast unavailable');
   return response.json();
 }
 // The API accepts either flag per request. Only merge the same issue and lake.
 async function refreshSite(query,cache){
   const [water,weather]=await Promise.allSettled([
     requestSite(query+'&refresh=1'),
     cache?.windows.some(w=>w.ensemble)?cache:requestSite(query+'&conditions=1')
   ]);
   const fresh=water.value,wx=weather.value;
   if(!fresh&&!wx)throw Error('Forecast unavailable');
   if(!fresh||!wx){
     const partial=fresh||wx;
     return {...partial,unavailable:[...partial.unavailable||[],fresh?'Weather update':'Water update']};
   }
   if(fresh.lake_id!==wx.lake_id||fresh.issued!==wx.issued)return wx.issued>fresh.issued?wx:fresh;
   return {...fresh,evidence:{...fresh.evidence,...wx.evidence},era5:wx.era5,
     weather_status:wx.weather_status,weather_grid:wx.weather_grid,unavailable:wx.unavailable,
     windows:fresh.windows.map(w=>{
       const linked=wx.windows.find(v=>v.lead===w.lead);
       return linked?{...w,ensemble:linked.ensemble,weather_experiment:linked.weather_experiment}:w;
     })};
 }
 async function loadSite(s,extra=''){
   const g=++serial;selection=s;clearTimeout(poll);
   el('results').replaceChildren();el('search').value='';
   el('home').hidden=false;
   const copy=s.lakeId?saved(s.lakeId):null;
   const cached=!!(copy&&book.examples[s.lakeId]&&copy.issued===new Date().toISOString().slice(0,10));
   if(!extra){
     dialog.scrollTop=0;
     if(copy)draw(copy);
     else el('view').textContent=server?'Finding this lake in HydroLAKES…':'No offline forecast for this lake.';
   }
   if(!server)return;
   if(cached&&!extra){autoUpdate(copy,g);return;}
   if(extra&&el('note'))el('note').textContent='Updating observations…';
   if(el('refresh'))el('refresh').disabled=true;
   try{
     const qs=s.lakeId?'lake_id='+s.lakeId:'lat='+s.y+'&lon='+s.x;
     const r=extra==='refresh'?await refreshSite(qs):await requestSite(qs+(extra?'&'+extra:''));
     if(serial!==g||!dialog.open)return;
     selection={...s,lakeId:r.lake_id};
     if(!r.replay&&copy?.issued===r.issued&&copy.evidence)r.evidence={...copy.evidence,...r.evidence};
     draw(r);
     if(!r.replay&&!extra)autoUpdate(r,g);
     if(extra)dialog.scrollTop=0;
   }catch(e){
     if(serial!==g)return;
     if(el('refresh'))el('refresh').disabled=false;
     if(el('note')){
       if(copy?.summaryOnly&&el('live'))el('live').textContent='Could not load measurements.';
       el('note').textContent='Update unavailable. Showing the saved forecast.';
     }
     else el('view').textContent='No forecast for this location. Try a lake name or HydroLAKES ID.';
   }
 }
 function search(){
   const q=el('search').value.trim().toLowerCase();
   el('results').replaceChildren();
   if(!book||!q)return;
   const matches=Object.entries(book.catalogue).filter(([i,r])=>i===q||[r[0],r[1]].join(' ').toLowerCase().includes(q)).sort(([a,x],[b,y])=>Number(b===q)-Number(a===q)+Number(y[7]!=null)*.1-Number(x[7]!=null)*.1).slice(0,32);
   el('results').innerHTML=matches.length?lakeRows(matches,true):'<p>No matching lakes.</p>';
   el('results').scrollTop=0;
 }
 async function autoUpdate(r,g){
   if(!server)return;
   if(!r.archive&&!r.additional_site){if(el('live'))el('live').textContent='No satellite updates for this lake.';return;}
   try{
     const merged=await refreshSite('lake_id='+r.lake_id,r);
     if(g!==serial||!dialog.open||merged.issued!==r.issued)return;
     merged.evidence={...r.evidence,...merged.evidence};
     if(document.getElementById('taxon-ref')?.open||el('water-list')?.dataset.active||el('plot')?.dataset.active||el('graph')||el('param')||!el('live')||el('date')?.matches(':focus')||el('date')?.value!=='2022-06-05'){
        if(el('live'))el('live').textContent='Refresh the forecast to load the latest observations.';
        return;
     }
     const sections=()=>[...el('view').querySelectorAll('details')];
     const opened=new Map(sections().map(n=>[n.querySelector('summary')?.textContent,n.open]));
     const scroll=dialog.scrollTop;
     draw(merged);
     for(const n of sections())n.open=opened.get(n.querySelector('summary')?.textContent)??n.open;
     dialog.scrollTop=scroll;
     if(merged.unavailable?.includes('Water update')&&el('live'))el('live').textContent='Water update unavailable. Showing saved observations.';
   }catch{
     if(g===serial&&el('live'))el('live').textContent='Showing saved observations.';
   }
 }
 function updatePlaceholder(){
   el('search').placeholder=innerWidth<380?'Lake or ID':innerWidth<600?'Lake, country or ID':'Search '+count(Object.keys(book.catalogue).length)+' lakes by name, country or ID';
 }
 async function open(s){
   el('home').hidden=!s;
   el('results').replaceChildren();
   el('search').value='';
   if(!dialog.open)dialog.showModal();
   el('view').textContent='Loading AlgaDoc data…';
   try{
     const key='assets/AlgaDoc-outlook.json';
     book=book||window.atlasFiles?.[key]||await (typeof AlgaDocAlgae==='undefined'?fetch(key).then(r=>r.json()):AlgaDocAlgae.load('outlook'));
     if(!dialog.open)return;
     updatePlaceholder();
     if(s)loadSite(s);else overview();
   }catch{el('view').textContent='The outlook archive could not be opened.';}
 }
 window.addEventListener('resize',()=>{if(dialog.open&&book)updatePlaceholder()});
 el('home').onclick=()=>{if(book)overview()};
 document.getElementById('openForecasts').onclick=()=>open();
 el('close').onclick=()=>dialog.close();
 el('search').oninput=search;
 el('results').onclick=selectLake;
 dialog.addEventListener('pointerdown',e=>{
   if(!e.target.closest('.ol-bar')){el('results').replaceChildren();el('search').value=''}
 });
 dialog.addEventListener('keydown',e=>{
   e.stopPropagation();
   if(!el('results').firstChild)return;
   if(e.key==='Escape'){
     e.preventDefault();el('results').replaceChildren();el('search').value='';el('search').focus();
   }else if(e.target===el('search')&&e.key==='Enter'&&!e.isComposing){
     el('results').querySelector('button')?.click();
   }else if(e.key==='ArrowDown'||e.key==='ArrowUp'){
     const items=[el('search'),...el('results').querySelectorAll('button')],idx=items.indexOf(e.target);
     if(idx>=0){e.preventDefault();items[idx+(e.key==='ArrowDown'?1:-1)]?.focus()}
   }
 });
 dialog.addEventListener('close',()=>{++serial;clearTimeout(poll);if(location.hash.startsWith('#outlook'))history.replaceState(null,'',location.pathname+location.search)});
 document.getElementById('openOutlook').onclick=()=>{if(chosen)open(chosen)};
 const linked=()=>{if(['#outlook','#outlook/transport','#outlook/intake'].includes(location.hash))return open();const m=location.hash.match(/^#outlook\/(\d{1,7})(?:\/(?:enso|solutions|level|intake|transport))?$/);if(m)open({lakeId:Number(m[1])})};
 window.addEventListener('hashchange',linked);linked();
 return {open};
})();
