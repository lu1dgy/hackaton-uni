'use strict';
const lakeOutlook=(()=>{
 const dialog=document.createElement('dialog');
 dialog.id='outlook';
 dialog.setAttribute('aria-label','AlgaDoc lake outlook');
 dialog.innerHTML='<div class="ol-bar"><button id="ol-home" aria-label="Worldwide outlook" autofocus>Lake outlook</button><input id="ol-search" type="search" autocomplete="off" placeholder="Lake, country or ID" aria-label="Search outlook catalogue"><button id="ol-close" aria-label="Close outlook">×</button></div><div class="ol-search" id="ol-results"></div><div id="ol-view" class="ol-content"></div>';
 document.body.appendChild(dialog);
 const el=id=>document.getElementById('ol-'+id), fmt=(n,d=1)=>Number.isFinite(n)?n.toFixed(d):'—', pct=(v,d=0)=>Number.isFinite(v)?fmt(v*100,d)+'%':'—';
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const date=(s,n)=>new Date(Date.parse(s+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
 const short=s=>new Date(s+'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
 const server=location.protocol.startsWith('http'), hosted=window.AlgaDocHosted===true;
 const endpoint='/observations/outlook';
 let book,current,serial=0,selection,poll,query;
 const button=(id,text)=>'<button class="ol-action" id="ol-'+id+'">'+text+'</button>';
 const info=(title,body,open=false)=>'<details'+(open?' open':'')+'><summary>'+title+'</summary>'+body+'</details>';
 const table=(heads,rows)=>'<table><thead><tr>'+heads.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
 const sensors={olci:'Sentinel-3',aqua:'Aqua LST',glcd:'GLCD · MODIS',recent:'Lakes_cci',season:'Rolling seasonal frequency',power:'NASA POWER',atmosphere:'Seasonal + NASA POWER departures'};
 const why={older_than_30_days:'over 30 days old',within_processing_delay:'processing delay',no_observation:'no usable sample',low_coverage:'limited coverage',insufficient_validation:'no consistent gain in validation',insufficient_training:'limited overlap for training',eligible:'eligible',temperature_range:'outside training range',optical_range:'outside training range'};
 const byMonth=(start,end)=>{
   const result=[];let d=new Date(start+'-01T00:00:00Z');
   while(d.toISOString().slice(0,7)<=end&&result.length<240){result.push(d.toISOString().slice(0,7));d.setUTCMonth(d.getUTCMonth()+1)}
   return result;
 };
 function waterTimeline(v){
   const obs=v.water_since_2023||{},fd=v.field_since_2023||{};
   const list=['olci','aqua','glcd'].filter(k=>obs[k]?.latest),months=byMonth('2023-01',v.issued.slice(0,7));
   let body='<p id="ol-live" role="status">'+liveLabel(obs.refresh)+'</p>';
   if(list.length){
     body+=table(['Product','Last date','Value','Valid cells'],list.map(k=>{
       const [d,n,limit,x]=obs[k].latest;
       return [sensors[k],d,fmt(x,k==='aqua'?1:2)+(k==='aqua'?' °C':' mg/m³'),n+(k==='glcd'?'':' / '+limit)];
     }));
     if(obs.olci)body+='<p>Suspended matter '+fmt(obs.olci.latest[6],2)+' g/m³ on '+obs.olci.end+'. Turbidity requires a separate measurement.</p>';
     body+='<small>Chlorophyll-a from Sentinel-3 and GLCD uses different retrieval algorithms. Aqua daytime temperature is an 8-day composite of interior cells, dated at the end of its period.</small>';
     body+='<div class="ol-calendar"><div class="ol-years"><span></span>'+[...new Set(months.map(m=>m.slice(0,4)))].map(y=>'<span style="flex:'+months.filter(m=>m.startsWith(y)).length+'">'+y+'</span>').join('')+'</div>';
     for(const k of list){
       const part=obs[k],missing=new Set(part.missing_months);
       body+='<div class="ol-months"><span>'+sensors[k]+'</span>'+months.map(m=>{
         const present=!missing.has(m)&&m<=part.end.slice(0,7)&&m>=part.start.slice(0,7);
         return '<i class="'+(present?'has':'')+'" title="'+m+' · '+(present?'sampled':'gap')+'"></i>';
       }).join('')+'</div>';
     }
     body+='</div><small>Each green cell marks a month with a retained sample. Grey cells indicate gaps in the collected data. The archive is sampled and incomplete.</small>';
     for(const k of list){
       const s=obs[k],pair=v.source_checks?.[k],check=v.windows.map(w=>w.sensor_checks?.[k]).filter(Boolean);
       body+='<p><b>'+sensors[k]+'</b> · '+s.n+' dates from '+s.start+' to '+s.end+(check.length?' · '+[...new Set(check)].map(code=>why[code]||esc(code)).join(' / '):'')+'.</p>';
       if(pair?.test?.n>=3)body+='<small>CCI overlap since 2020 · '+pair.test.n+' pairs · rank correlation '+fmt(pair.test.rho,2)+' · mean absolute difference '+fmt(pair.test.mae,2)+(k==='aqua'?' °C':' mg/m³')+'.</small>';
     }
   }else body+='<p>No retained post-2022 satellite observations at this lake in this snapshot. No value has been filled from a neighbouring lake.</p>';
   if(Object.keys(fd).length){
     body+='<h3>Field samples · US Water Quality Portal</h3>'+table(['Parameter','Last sample','Reading','Sites'],Object.entries(fd).map(([k,t])=>[k==='secchi'?'Secchi depth':k,esc(t.through),fmt(t.latest?.[2],2)+' '+esc(t.latest?.[3]),t.stations]))+'<small>One dated station reading per parameter. Depths, methods and units vary. These readings do not represent the whole lake.</small>';
   }
   if(v.station_archive){
     const a=v.station_archive;
     body+='<h3>Regional sampling · '+esc(a.country)+'</h3>'+table(['Metric','Samples','Last date','Reading'],Object.entries(a.metrics).map(([k,r])=>[esc(k),r.n,esc(r.end),esc(r.last.value)+' '+esc(r.last.unit)]))+
       Object.values(a.metrics).map(r=>'<small>'+esc(r.last.source)+' · '+esc(r.last.station)+' · '+(r.last.depth_top_m?esc(r.last.depth_top_m)+' m':'depth unknown')+' · '+esc(r.last.license)+'</small>').join('');
   }
   if(v.station_archive?.license_notice)body+=info('LéXPLORE · MIT licence','<small>'+esc(v.station_archive.license_notice)+'</small>');
   if(v.station_archive?.sources)body+='<p>'+v.station_archive.sources.map(([name,url,lic])=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(name)+'</a> · '+esc(lic)).join('<br>')+'</p>';
   if(v.toxin_monitoring){
     const a=v.toxin_monitoring;
     body+='<h3>Laboratory testing history</h3><p>'+a.n+' toxin test results at '+a.stations+' station(s) · '+esc(a.start)+' to '+esc(a.end)+'. '+a.censored+' results had reporting bounds. These counts show sampling effort only. They cannot establish current toxin levels or safe water.</p><small><a href="'+esc(a.source[1])+'" target="_blank" rel="noopener noreferrer">'+esc(a.source[0])+'</a> · '+esc(a.source[2])+'</small>';
   }
   const surveyed=v.station_archive||[...Object.values(v.gems||{}),...Object.values(v.surveys||{})].some(v=>v.end>='2023-01-01');
   if(server&&(list.length||Object.keys(fd).length||surveyed))body+='<div id="ol-plot">'+button('series','Explore dated observations')+'</div>';
   return body;
 }
 function liveLabel(r){
   if(!r)return server?'Checking the latest satellite catalogue…':'Offline snapshot';
   const codes={weather_incomplete:'lagged weather incomplete',updated:'new sample',time_limit:'timed out',up_to_date:'up to date',no_new_scene:'no newer scene',no_scene:'no scene',no_new_composite:'no newer composite',no_usable_pixels:'no usable pixels',source_unavailable:'source unavailable',use_bulk_composites:'requires a multi-tile scan',insufficient_interior:'too few interior cells'};
   return (r.checked_utc?esc(r.checked_utc.slice(0,16).replace('T',' '))+' UTC · ':'')+Object.entries(r.status||{}).map(([k,v])=>esc(sensors[k]||'Check')+' · '+esc(codes[v]||v)).join(' / ');
 }
 async function seriesView(r,g){
   const panel=el('plot');
   if(!panel)return;
   panel.dataset.active='true';
   panel.textContent='Loading dated measurements…';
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
           const key=[k,id,u,depth!=null&&depth!==''?depth+' '+du:'depth unspecified',m,quality,integrated].filter(Boolean).join(' · ');
           if(!stations.has(key))stations.set(key,[]);
           stations.get(key).push([d,x]);
         }
         groups.push(...[...stations.entries()].sort((a,b)=>b[1].length-a[1].length));
       }
     }
     if(!groups.length)throw Error();
     panel.innerHTML='<select id="ol-param" aria-label="Measurement, station and units">'+groups.map(([name,a],i)=>'<option value="'+i+'">'+esc(name)+' · '+a.length+'</option>').join('')+'</select><div id="ol-graph"></div><a class="ol-action" href="'+endpoint+'?lake_id='+r.lake_id+'&amp;series=1" download="AlgaDoc-'+r.lake_id+'-observations.json">Download observations</a>';
     const graph=()=>{
       const [label,a]=groups[Number(el('param').value)],xs=a.map(x=>Date.parse(x[0])),ys=a.map(x=>x[1]);
       const mi=Math.min(...ys),ma=Math.max(...ys),lo=Date.parse('2023-01-01'),hi=Date.parse(r.issued);
       const x=t=>15+640*(t-lo)/Math.max(1,hi-lo),y=t=>112-100*(t-mi)/Math.max(.001,ma-mi);
       el('graph').innerHTML='<p>'+a.length+' dated values · range '+fmt(mi,2)+' – '+fmt(ma,2)+'</p><svg viewBox="0 0 670 146" role="img" aria-label="'+esc(label)+'">'+[2023,2024,2025,2026,2027,2028].filter(year=>year<=Number(r.issued.slice(0,4))).map(year=>'<g transform="translate('+x(Date.parse(year+'-01-01'))+' 0)"><path stroke="#ffffff30" d="M0 5V122"/><text y="141" fill="#bdd4d4" font-size="14">'+year+'</text></g>').join('')+a.map(([d,v],j)=>'<circle cx="'+x(xs[j]).toFixed(2)+'" cy="'+y(v).toFixed(2)+'" r="'+(a.length>250?2.3:4)+'" fill="#94deb8" opacity=".76"><title>'+d+' · '+fmt(v,3)+'</title></circle>').join('')+'</svg><small>Only observed dates are plotted. Each station, unit and method is kept separate.</small>';
     };
     el('param').onchange=graph;graph();
   }catch{panel.textContent='Dated observations could not be retrieved.'}
 }
 function inventory(){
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
     'Gauge and satellite series use different height references. Included as context.',
     'Measured profiles, temperature contrasts and modeled flow remain distinct. Intake exposure requires local observations.',
     'The two satellite products have distinct local thresholds. Station corrections are evaluated on later dates.',
     'Laboratory and surveillance records. Sampling stages differ. No toxin concentration is inferred from satellite images.',
     'Plant measurements and effluent checks lack matching intake and clogging labels. No operational prediction.'
   ];
   let text='<p>All dates combined. Lake counts require a matched HydroLAKES ID. Countries include stations outside the catalogue. The same lake can occur in several rows.</p>';
   for(const m of book.coverage.metrics){
     text+=info(esc(m.label)+' · '+m.lakes.toLocaleString('en-US')+' lakes',
       '<p>'+esc(m.start)+' – '+esc(m.end)+' · '+m.countries+' countries or territories</p><p>'+use[m.metric-1]+'</p><p>'+esc(m.sources.join(' · '))+'</p><small>'+esc(m.country_list.join(', '))+'</small>');
   }
   if(book.regional_archives){
     const a=book.regional_archives;
     text+='<h3>Long-term regional studies</h3><p>'+a['East Africa'].sites+' East African lakes · 2000–2024 changes in chlorophyll, suspended solids and Secchi depth. '+a.Yangtze.sites.toLocaleString('en-US')+' Yangtze lakes and reservoirs · multi-year chlorophyll averages in 1984–2024. Kept separate from daily observations.</p>';
   }
   if(hosted)text+='<div class="ol-actions"><a class="ol-action" href="/AlgaDoc-coverage.csv" download>Country and lake data</a><a class="ol-action" href="/AlgaDoc-benchmarks.json" download>Model tests</a></div>';
   return info('Coverage by metric · '+book.coverage.metrics.length,text);
 }
 function overview(){
   ++serial;clearTimeout(poll);el('search').value='';el('results').replaceChildren();dialog.scrollTop=0;
   const c=book.counts,ids=Object.keys(book.catalogue),total=ids.length,usable=total-c.unavailable;
   el('view').innerHTML='<div class="ol-label">Worldwide · '+book.issued+' UTC</div><h2>14 &amp; 30 day outlook</h2><p>Search for a lake, country or HydroLAKES ID above. The outlook estimates the chance of unusually high satellite chlorophyll-a in each target week.</p>'+
    '<div class="ol-stats">'+[[total,'indexed lakes'],[c.water_le30,'with a recent water observation'],[c.fresh_any,'using a recent input'],[c.season_only,'seasonal only']].map(([v,t])=>'<div><b>'+Number(v||0).toLocaleString('en-US')+'</b><span>'+t+'</span></div>').join('')+'</div>'+
    '<p>'+usable.toLocaleString('en-US')+' lakes support at least one horizon. '+c.both+' support both. At '+c.unavailable.toLocaleString('en-US')+' the local record cannot support a forecast for these weeks. Recent means within 30 days of issue.</p>'+
    '<p>'+c.water_used+' lake outlooks use recent water data. '+(c.fresh_any-c.water_used)+' use recent weather alone to update the probability. Separate water-property forecasts are available for '+c.property_forecasts+' lakes.</p>'+
    inventory()+taxonReference.panel()+'<div class="ol-label">Explore lake records</div><div id="ol-list">'+[1414,9,78,16,1261,792,1698,1361,1591,982,759,1282,1301,117,102,870].filter(i=>book.catalogue[i]).map(i=>{
      const r=book.catalogue[i];return '<button data-lake="'+i+'"><span>'+esc(r[0])+'<small>'+esc(r[1])+'</small></span><span>'+(r[7]===null&&r[8]===null?'Observations':pct(r[7])+' / '+pct(r[8]))+' ↗</span></button>';
    }).join('')+'</div><div class="ol-actions">'+(hosted?'<a href="/AlgaDoc-outlook.csv" download class="ol-action">Download all forecasts</a>':'')+'</div>';
   taxonReference.connect(null);
   el('list').querySelectorAll('button').forEach(b=>b.onclick=()=>loadSite({lakeId:Number(b.dataset.lake)}));
 }

 const reason={sparse_season:'Fewer than 12 reference days for this season.',no_history:'No joint water history for this lake.',insufficient_reference:'Too little reliable history or no distinct local threshold.'};
 function card(w){
   const v=w.local_test,exp=w.weather_experiment;
   return '<article><div class="ol-label">D + '+w.lead+' · '+short(w.start)+' – '+short(w.end)+' '+w.end.slice(0,4)+'</div>'+
    (w.status==='ok'?'<span class="ol-num">'+pct(w.probability)+'</span><div class="ol-track"><i style="width:'+pct(w.probability,2)+'"></i></div>'+
    '<p class="ol-key">'+esc(w.method||sensors[w.mode]||'Seasonal')+(w.input_date?' · '+w.input_date:'')+'</p>'+
    '<small>'+esc(w.product||'Lakes_cci')+' · P80 '+fmt(w.p80,2)+' mg/m³</small>'+
    (w.ref_days?'<p>Updated seasonal baseline '+pct(w.rolling_baseline)+' · original '+pct(w.season_baseline)+' · '+w.ref_days+' reference days</p>':'')+
    (w.observed?'<p class="ol-key">Observed '+fmt(w.observed.median,2)+' mg/m³ · '+w.observed.days+' days · '+(w.observed.exceeded?'above':'at or below')+' P80</p>':'')+
    (v?'<p class="'+(v.skill<0?'ol-warn':'')+'">Local test · '+pct(Math.abs(v.skill),1)+(v.skill<0?' more':' less')+' Brier error than updated seasonality ('+v.n+' weeks)</p>':'')+
    (exp?'<small>With recent ERA5 · '+pct(exp.probability)+' · experimental</small>':''):
    '<h3 style="margin-top:13px">Unavailable</h3><p>'+esc(reason[w.status])+'</p>')+'</article>';
 }
 function propertyTable(windows){
   const rows=[];
   for(const w of windows)for(const [k,s]of Object.entries(w.water_forecasts||{})){
     const test=s.geographic_test||s.test;
     rows.push('<h3>'+esc(k[0].toUpperCase()+k.slice(1))+' · D + '+w.lead+' · '+fmt(s.value,2)+' '+esc(s.unit)+'</h3><p>Estimated 80% range '+s.interval80.map(n=>fmt(n,2)).join(' to ')+' '+esc(s.unit)+' · '+esc(sensors[s.source]||s.source)+' through '+esc(s.input_date)+'.</p><small>Mean absolute error '+fmt(test.mae,2)+' '+esc(s.unit)+' on '+test.n.toLocaleString('en-US')+' weeks at '+test.lakes+' lakes. Observed interval coverage '+pct(test.coverage80,1)+'.</small>');
   }
   return rows.length?info('Forecast water conditions','<p>Weekly lake-wide medians on the historical Lakes_cci scale. Only horizons that improved on their seasonal controls are shown.</p>'+rows.join(''),true):'';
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
     body+='<h3>'+esc(ref.name)+' → '+esc(m.name)+'</h3>'+table(['Wind alignment','D + 14','D + 30'],[
       ['Members toward intake',...estimates.map(a=>a?pct(a.toward_fraction)+' of '+a.n:'—')],
       ['Component · m/s',...estimates.map(a=>a?fmt(a.p10_p50_p90[1],2)+'<small>'+fmt(a.p10_p50_p90[0],2)+' – '+fmt(a.p10_p50_p90[2],2)+'</small>':'—')]
     ]);
   }
   if(!body)return '<p>To see wind alignment, save two points on this lake. Mark one as an intake and choose the other as its wind reference.</p>';
   return body+'<p>Positive values point toward the intake. This index combines daily mean speed with dominant wind direction at the lake weather grid. The ensemble fraction does not estimate the probability of algae reaching the intake.</p>';
 }
 function wx(windows,source){
   const fields=[['Air temperature · °C','temperature_2m_mean'],['Pressure · hPa','pressure_msl_mean'],['Wind · m/s','wind_speed_10m_mean'],['Rain · mm/week','precipitation_sum'],['Sun · MJ/m²/week','shortwave_radiation_sum']];
   if(!windows.some(w=>w.ensemble))return '<p>Ensemble unavailable. A missing weather series does not mean calm conditions.</p>';
   const rows=fields.map(([label,key])=>[label,...windows.map(w=>{
     const o=w.ensemble?.[key];if(!o)return '—';
     const [a,b,c]=o.p10_p50_p90;return fmt(b)+'<small>'+fmt(a)+' – '+fmt(c)+'</small>';
   })]);
   rows.push(['Wind from',...windows.map(w=>{const v=w.ensemble?.wind_direction_10m_dominant;return !v?'—':v.from_deg===null?'Variable':fmt(v.from_deg,0)+'°';})]);
   const count=windows[0].ensemble?.temperature_2m_mean?.n;
   return '<p>ECMWF EC46 via Open-Meteo · '+(count?count+' members':'ensemble')+' · weekly median and 10th–90th percentiles. Grid '+(source.weather_grid||[]).map(x=>fmt(x,2)).join(', ')+'.</p>'+
   table(['Atmosphere','D + 14','D + 30'],rows)+'<p>Forecast context only. The separate ERA5 experiment uses observations through '+esc(source.era5?.end||'the last available week')+'. Wind does not measure the water current.</p>'+intakeForecast(windows,source.lake_id);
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
      body+='<p>GLCD250-MOD · '+z.days.toLocaleString('en-US')+' qualifying dates · '+z.first+' to '+z.end+'. A separate satellite retrieval with its own threshold.</p>';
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
     if(a)body+='<p>'+esc(a.latest[1])+' · '+a.n+' '+key+' readings from '+a.start+' to '+a.end+'. Last value '+fmt(a.latest[2],2)+' '+esc(a.latest[3])+'.</p>';
   }
   if(surveys.stratification){
     const a=surveys.stratification;
     body+='<p>Temperature difference at 1 and 20 m · '+a.n+' profiles · '+fmt(a.latest[1],2)+' °C on '+a.latest[0]+'.</p>';
   }
   const gems=Object.entries(v.gems||{}).filter(([k,v])=>v.latest);
   if(gems.length){
     body+='<p>UNEP GEMS/Water · station samples in source units. The latest sample can come from a different depth for each parameter.</p>'+
        table(['Parameter','Samples','Last date','Reading'],gems.map(([k,a])=>[esc(k),a.n,esc(a.end),esc(a.latest[3])+' '+esc(a.unit)]));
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
   if(v.station_ndci){
      const s=v.station_ndci;
      body+='<p>Station A · 100 × 100 m · last NDCI '+fmt(s.last_ndci,3)+' on '+s.last+'. Separate point experiment, evaluated in 2024–2026.</p>'+table(['NDCI','Estimate','MAE','Season MAE'],s.weekly.map(t=>['D + '+t.lead,fmt(t.ndci,3),fmt(t.mae,3),fmt(t.baseline_mae,3)]));
   }
   if(g)body+='<p>Water Authority · '+g.date+' · level '+fmt(g.level,3)+' m. '+Object.entries(g.changes).map(([n,x])=>n+' days '+(x>0?'+':'')+fmt(x,2)+' m').join(' · ')+'</p>';
   if(f)body+='<p>'+esc(e.station)+' · '+f.secchi+' Secchi records. Satellite versus field chlorophyll · '+f.comparison.n+' matched dates, Spearman ρ '+fmt(f.comparison.spearman,2)+', mean absolute difference '+fmt(f.comparison.mae,2)+' mg/m³. Locations and depths differ.</p>';
   if(c)body+='<p>'+esc(c.source)+' · '+esc(c.type)+' · archive ending '+esc(c.end.slice(0,10))+'.</p>';
   if(e.icesat2_count)body+='<p>ICESat-2 · '+e.icesat2_count+' archive points inside this polygon. Heights use WGS84. See JSON for dated values.</p>';
   if(e.nla_count)body+='<p>EPA NLA · '+e.nla_count+' historical visits inside the lake. Laboratory flags are preserved in JSON.</p>';
   return body+'<p>No verified intake flow, filter pressure drop or current toxin result is assumed. These require local records.</p>';
 }
 function checks(v){
   const days=v.windows.filter(w=>w.validation);
   if(!days.length)return '<p>Open AlgaDoc.command for model diagnostics.</p>';
   const rows=days.map(w=>{const z=w.benchmark||w.validation;return ['D + '+w.lead,z.lakes,z.n,fmt(z.auc,3),fmt(z.brier,3),fmt(z.season_brier,3)]});
   const notes=[];
   if(days.some(w=>!w.product&&!w.sensor_test))notes.push('Lakes_cci · fit 2017–2019, calibration 2020, spatial holdout in 2021–2022.');
   if(days.some(w=>w.sensor_test))notes.push('Cross-sensor model · fit through 2020, development 2021 and temporal test 2022. Some regions were also held out.');
   if(days.some(w=>w.product==='GLCD250-MOD'))notes.push('GLCD250-MOD · separate threshold and spatial holdout in 2023–2024.');
   if(days.some(w=>w.mode==='atmosphere'))notes.push('Weather update · recent departures from the same season in earlier years. Small historical gains can vary by region.');
   return '<p>'+notes.join(' ')+' Historical tests assume processing delays. Only observable weeks can be checked.</p>'+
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
 function draw(r){
   current=r;
   const row=book.catalogue[r.lake_id];
   const name=row?.[0]||selection.name||'Lake '+r.lake_id;
   const okay=r.windows.find(w=>w.status==='ok'),recent=okay?.mode==='recent';
   const blurb=r.windows.some(w=>w.input_date)?'Eligible observations are listed by forecast horizon.':recent?'Recent satellite history included.':'Seasonal estimate. Dated measurements and forecast weather are shown separately.';
   const products=new Set(r.windows.filter(w=>w.status==='ok').map(w=>w.product||'Lakes_cci'));
   const headline=products.size>1?'Each probability uses its own satellite product and local 2002–2016 threshold. The two thresholds below are on different measurement scales.':okay?'Probability that the median of available daily satellite chlorophyll-a estimates in the target week exceeds <b>'+fmt(okay.p80,2)+' mg/m³</b>, the local 80th percentile in 2002–2016.':'No supported chlorophyll estimate for these weeks.';
   el('view').innerHTML='<div class="ol-label">'+(r.replay?'Historical replay':'Issued')+' · '+esc(r.issued)+' UTC · HydroLAKES '+r.lake_id+'</div><h2>'+esc(name)+'</h2>'+
    '<p>'+esc(row?.[1])+(row?.[4]?' · '+row[5].toLocaleString('en-US')+' qualifying days out of '+row[4].toLocaleString('en-US'):'')+'</p>'+
    '<p>'+headline+'</p><div class="ol-pair">'+r.windows.map(card).join('')+'</div>'+
    '<div class="ol-note ol-warn">'+(okay?blurb+' ':'')+'Use for sampling plans only. Lake-wide optical estimates do not predict toxin concentration, filter failure or conditions at an intake.</div>'+
    propertyTable(r.windows)+
    (r.replay?'':info('Water observations since 2023',waterTimeline(r),true)+info('Weather for both weeks',wx(r.windows,r),!!r.windows[0].ensemble)+info('Optical change and temperature',optical(r.spatial)+(server&&!hosted?button('scan','Refresh satellite coverage')+'<p id="ol-progress" role="status"></p>':''),!!r.spatial?.recent))+
    opticalHistory(r.optical_history)+info('Measurements and coverage',measurements(r))+taxonReference.panel()+info('How accurate was the model?',checks(r))+
    '<div class="ol-actions">'+button('save','Download JSON')+(server?button('refresh','Today + weather')+'<input aria-label="Replay issue date" id="ol-date" type="date" min="2021-01-01" max="2022-11-25" value="'+(r.replay?r.issued:'2022-06-05')+'">'+button('replay','Replay'):'')+'</div>'+
    '<p id="ol-note" role="status">'+(server?'':'Open AlgaDoc.command for updates and historical replay. ')+(r.unavailable?.length?'Unavailable · '+r.unavailable.map(esc).join(', '):'')+'</p>'+
    '<small>AlgaDoc · Shahvaran et al. / ESA Lakes_cci v2.1 · HydroLAKES · Copernicus Sentinel-2 · USGS Landsat · ECMWF via Open-Meteo · local sources where listed.</small>';
   paint(r.spatial);
   taxonReference.connect(r.lake_id);
   if(el('series'))el('series').onclick=()=>seriesView(r,serial);
   el('save').onclick=()=>{
     const url=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}));
     const a=document.createElement('a');a.href=url;a.download='AlgaDoc-'+r.lake_id+'-'+r.issued+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
   };
   if(el('refresh'))el('refresh').onclick=()=>loadSite(selection,'conditions=1');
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
     if(obj.state==='ready'){draw({...r,spatial:obj.spatial,evidence:{...r.evidence,...obj.evidence}});return;}
     throw Error(obj.state==='empty'?'No qualifying image in the search window.':'Imagery service busy or unavailable.');
   }catch(e){if(serial===g&&el('progress')){el('progress').textContent=e.message;el('scan').disabled=false;}}
 }
 function saved(i){
   if(book.examples[i])return book.examples[i];
   const row=book.catalogue[i];if(!row)return null;
   return {lake_id:Number(i),issued:book.issued,scope:'lake',windows:[14,30].map((lead,j)=>({lead,status:row[9+j],probability:row[7+j],p80:j?(row[18]??row[6]):row[6],product:row[16+j],start:date(book.issued,lead),end:date(book.issued,lead+6),mode:row[12+j*2]||'season',input_date:row[13+j*2]}))};
 }
 async function loadSite(s,extra=''){
   const g=++serial;selection=s;clearTimeout(poll);
   el('results').replaceChildren();el('search').value='';
   const copy=s.lakeId?saved(s.lakeId):null;
   const cached=!!(copy&&book.examples[s.lakeId]&&copy.issued===new Date().toISOString().slice(0,10));
   if(!extra){
     dialog.scrollTop=0;
     if(copy)draw(copy);
     else el('view').textContent=server?'Finding this lake in HydroLAKES…':'No stored outlook. Use the catalogue search above or open AlgaDoc.command.';
   }
   if(!server)return;
   if(cached&&!extra){autoUpdate(copy,g);return;}
   if(extra&&el('note'))el('note').textContent='Updating dated observations…';
   try{
     const qs=s.lakeId?'lake_id='+s.lakeId:'lat='+s.y+'&lon='+s.x;
     const res=await fetch(endpoint+'?'+qs+(extra?'&'+extra:''));
     const r=await res.json();if(serial!==g||!dialog.open)return;
     if(!res.ok)throw Error(r.error||'No local forecast.');
     selection={...s,lakeId:r.lake_id};
     if(!r.replay&&copy?.issued===r.issued&&copy.evidence)r.evidence={...copy.evidence,...r.evidence};
     draw(r);
     if(!r.replay&&extra!=='conditions=1')autoUpdate(r,g);
     if(extra)dialog.scrollTop=0;
   }catch(e){
     if(serial!==g)return;
     if(el('note'))el('note').textContent='Update unavailable. The displayed issue date has not changed.';
     else el('view').textContent='No verified outlook at this location. Search by lake or HydroLAKES ID.';
   }
 }
 function search(){
   const q=el('search').value.trim().toLowerCase();
   el('results').replaceChildren();
   if(!book||!q)return;
   const matches=Object.entries(book.catalogue).filter(([i,r])=>i===q||[r[0],r[1]].join(' ').toLowerCase().includes(q)).sort(([a,x],[b,y])=>Number(b===q)-Number(a===q)+Number(y[7]!=null)*.1-Number(x[7]!=null)*.1).slice(0,32);
   if(!matches.length)el('results').textContent='No match in the stored water archive.';
   for(const [i,r] of matches){
     const b=document.createElement('button');
     b.innerHTML='<span>'+esc(r[0]||'Lake '+i)+' · '+esc(r[1])+'</span><span>#'+i+' · '+(r[7]==null&&r[8]==null?'archive only':pct(r[7])+' / '+pct(r[8]))+'</span>';
     b.onclick=()=>loadSite({name:r[0],lakeId:Number(i),x:r[3],y:r[2]});el('results').appendChild(b);
   }
 }
 async function autoUpdate(r,g){
   if(!server)return;
   if(!r.archive&&!r.additional_site){if(el('live'))el('live').textContent='No monitoring points registered for this polygon.';return;}
   const id=r.lake_id;
   const query=async flag=>{
     const response=await fetch(endpoint+'?lake_id='+id+'&'+flag+'=1');
     if(!response.ok)throw Error();
     return response.json();
   };
   const update=async()=>{
     const [water,weather]=await Promise.allSettled([query('refresh'),r.windows.some(w=>w.ensemble)?Promise.resolve(r):query('conditions')]);
     if(g!==serial||!dialog.open)return;
     if(water.status==='rejected'&&el('live'))el('live').textContent='Refresh unavailable. Showing the dated archive.';
     const fresh=water.value||r,wx=weather.value||r;
     if(fresh.issued!==r.issued||wx.issued!==r.issued)return;
     const merged={...r,...fresh,evidence:{...r.evidence,...fresh.evidence,...wx.evidence},era5:wx.era5,weather_status:wx.weather_status,weather_grid:wx.weather_grid,
        windows:fresh.windows.map((w,j)=>({...w,ensemble:wx.windows[j].ensemble,weather_experiment:wx.windows[j].weather_experiment}))};
     if(document.getElementById('taxon-ref')?.open||el('plot')?.dataset.active||el('graph')||el('param')||!el('live')||el('date')?.matches(':focus')||el('date')?.value!=='2022-06-05'){
        if(el('live'))el('live').textContent='The open series has been kept in place. Select Today + weather to reload the latest issue.';
        return;
     }
     const opened=[...el('view').querySelectorAll('details')].map(n=>n.open),scroll=dialog.scrollTop;
     draw(merged);
     el('view').querySelectorAll('details').forEach((n,i)=>n.open=opened[i]??n.open);
     dialog.scrollTop=scroll;
     if(water.status==='rejected')el('live').textContent='Refresh unavailable. Showing the dated archive.';
   };
   update().catch(()=>{if(g===serial&&el('live'))el('live').textContent='Dated archive only.'});
 }
 async function open(s){
   if(!dialog.open)dialog.showModal();
   el('view').textContent='Loading AlgaDoc data…';
   try{
     const key='assets/AlgaDoc-outlook.json';
     book=book||window.atlasFiles?.[key]||await (await fetch(key)).json();
     if(!dialog.open)return;
     el('search').placeholder=innerWidth<600?'Lake or ID':'Search '+Object.keys(book.catalogue).length.toLocaleString('en-US')+' lakes or IDs';
     if(s)loadSite(s);else overview();
   }catch{el('view').textContent='The outlook archive could not be opened.';}
 }
 el('home').onclick=overview;
 document.getElementById('openForecasts').onclick=()=>open();
 el('close').onclick=()=>dialog.close();
 el('search').oninput=search;
 dialog.addEventListener('keydown',e=>e.stopPropagation());
 dialog.addEventListener('close',()=>{++serial;clearTimeout(poll);if(location.hash.startsWith('#outlook'))history.replaceState(null,'',location.pathname+location.search)});
 document.getElementById('openOutlook').onclick=()=>{if(chosen)open(chosen)};
 const linked=()=>{if(location.hash==='#outlook')return open();const m=location.hash.match(/^#outlook\/(\d{1,7})$/);if(m)open({lakeId:Number(m[1])})};
 window.addEventListener('hashchange',linked);linked();
 return {open};
})();
