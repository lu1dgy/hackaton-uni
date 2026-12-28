// Shared lake signal. Point monitoring, whole-lake chlorophyll and past taxon counts are separate measurements.
'use strict';
const AlgaDocAlgae=(()=>{
 const cache=new Map();
 const day=86400000;
 const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
 const today=()=>new Date().toISOString().slice(0,10);
 const add=(d,n)=>new Date(Date.parse(d)+n*day).toISOString().slice(0,10);
 const when=(d,year=false)=>new Date(d+'T00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',year:year?'numeric':undefined,timeZone:'UTC'});
 const month=d=>new Date(d+'T00:00Z').toLocaleDateString('en-GB',{month:'long',timeZone:'UTC'});
 const percent=n=>!Number.isFinite(n)?'—':n<.01?'&lt;1%':n>.99?'&gt;99%':Math.round(n*100)+'%';
 const amount=v=>Number.isFinite(v)?Number(v.toPrecision(3)).toLocaleString('en-GB',{maximumFractionDigits:4}):'—';
 function load(key){
   const path='assets/AlgaDoc-'+key+'.json';
   if(window.atlasFiles?.[path])return Promise.resolve(window.atlasFiles[path]);
   if(!cache.has(key))cache.set(key,fetch(path).then(r=>{
     if(!r.ok)throw Error('No local observations');return r.json()
   }).catch(e=>{cache.delete(key);throw e}));
   return cache.get(key);
 }
 // Match the forecast week, satellite product and sampling station before comparing taxa.
 // These are conditional, seasonal estimates of participation, not biomass percentages.
 const rules={radius:45,share:.10,weeks:10,seasons:5,positiveSeasons:2,minimumChecks:30};
 const mean=a=>a.reduce((x,y)=>x+y,0)/a.length;
 const utc=d=>Date.parse(d+'T00:00Z')/day;
 const iso=t=>new Date(t*day).toISOString().slice(0,10);
 function classify(p){
   if(!Number.isFinite(p)||p<0||p>1)return {text:'No estimate',tone:'missing'};
   if(Math.round(p*100)===50)return {text:'Even odds',tone:'close'};
   if(p<.4)return {text:'Unlikely',tone:'low'};
   if(p<.5)return {text:'Leans no',tone:'close'};
   if(p<.6)return {text:'Leans yes',tone:'close'};
   return {text:'Likely',tone:'high'};
 }
 function performance(p,bin){
   if(!Number.isFinite(p)||!bin||!Number.isFinite(bin.low)||!Number.isFinite(bin.high)||bin.n<rules.minimumChecks||!Number.isInteger(bin.n)||
      !Number.isFinite(bin.rate)||bin.rate<0||bin.rate>1||bin.low<0||bin.high>100||
      !(bin.low<=100*p&&(100*p<bin.high||p===1&&bin.high===100))||
      (bin.low<50&&bin.high>50)||Math.round(100*p)===50)return null;
   const above=p>=.5;
   return {...bin,above,accuracy:above?bin.rate:1-bin.rate};
 }
 function calibration(w,evidence){
   if(!Number.isFinite(w.probability)||w.adjusted)return null;
   const test=evidence?.checks?.[w.source]?.[w.mode]?.[w.lead];
   const band=test?.bins?.find(([lower])=>w.probability>=lower/100&&
     (w.probability<(lower+10)/100||lower===90&&w.probability===1));
   if(!band)return null;
   const [low,n,,rate]=band;
   return performance(w.probability,{low,high:low+10,n,rate,period:test.period,lakes:test.lakes,gap:test.gap});
 }
 function referenceSeason(center,monthDay){
   const year=new Date(center*day).getUTCFullYear();
   for(const y of [year-1,year,year+1]){
     if(Math.abs(utc(y+'-'+monthDay)-center)<=rules.radius)return y;
   }
   return null;
 }
 function participation(w,issued,station,names,evidence,id){
   const pair=evidence?.lakes?.[id];
   if(!pair||!Array.isArray(pair.daily)||!station||!names||station.id!==pair.station||Number(station.lakeId)!==Number(id)||
     station.medium!=='lake'||station.confirmed||station.unit!=='µg/L'||w.source!==evidence.product||
     !Number.isFinite(w.probability)||!Number.isFinite(w.threshold)||w.threshold<=0||
     w.start!==add(issued,w.lead)||w.end!==add(w.start,6))return null;
   const index=station.columns.indexOf('signal'),other=station.columns.indexOf('other');
   const taxa=station.columns.flatMap((code,i)=>Object.hasOwn(names,code)?[{i,code,name:names[code]}]:[]);
   if(!taxa.length||index<0||other<0)return null;
   const daily=new Map(pair.daily.filter(([d,x])=>d<issued&&Number.isFinite(x)&&x>=0).map(([d,x])=>[utc(d),x]));
   const anchor=utc(w.start),target=add(w.start,3).slice(5),seen=new Set(),years=new Map();
   const records=[];
   for(const row of station.rows){
     // Use non-overlapping weeks starting on the target weekday, first complete field sample per week.
     const t=utc(row[0]),start=t-((t-anchor)%7+7)%7;
     if(!Number.isFinite(start)||start+6>=utc(issued)||seen.has(start))continue;
     const year=referenceSeason(start+3,target);
     if(year==null)continue;
     const total=row[index],parts=taxa.map(k=>row[k.i]).concat(row[other]);
     if(!Number.isFinite(total)||total<=0||parts.some(x=>!Number.isFinite(x)||x<0)||
       Math.abs(parts.reduce((a,b)=>a+b,0)-total)>Math.max(.001,total*.00001))continue;
     seen.add(start);
     const obs=Array.from({length:7},(_,j)=>daily.get(start+j)).filter(Number.isFinite).sort((x,y)=>x-y);
     if(!obs.length)continue;
     const median=(obs[(obs.length-1)>>1]+obs[obs.length>>1])/2;
     if(median<=w.threshold)continue;
     const members=taxa.filter(k=>row[k.i]/total>=rules.share).map(k=>k.code);
     if(!years.has(year))years.set(year,[]);
     years.get(year).push(members);
     records.push({date:row[0],start:iso(start),season:year,median,members});
   }
   if(records.length<rules.weeks||years.size<rules.seasons)return null;
   // A year with intensive sampling should not dominate the estimate. Check sensitivity
   // by omitting one whole season at a time, never calling this a confidence interval.
   const estimates=taxa.map(({code,name})=>{
     const rates=[...years.values()].map(a=>a.filter(row=>row.includes(code)).length/a.length);
     const hits=records.filter(row=>row.members.includes(code)).length;
     if(rates.filter(x=>x>0).length<rules.positiveSeasons)return null;
     const leaveOut=rates.map((_,i)=>mean(rates.filter((__,j)=>i!==j)));
     return {code,name,hits,chance:mean(rates),low:Math.min(...leaveOut),high:Math.max(...leaveOut)};
   }).filter(Boolean).sort((a,b)=>b.chance-a.chance||a.name.localeCompare(b.name));
   return {lead:w.lead,station:station.id,area:station.area,source:station.source,url:station.url,
     sampleCount:records.length,seasons:years.size,codes:taxa.length,records,estimates};
 }
 function candidates(windows){
   const seen=new Map();
   for(const w of windows)for(const t of w.composition?.estimates.slice(0,2)||[]){
     if(!seen.has(t.code))seen.set(t.code,{code:t.code,name:t.name});
   }
   return [...seen.values()].map(t=>({...t,forecasts:windows.map(w=>w.composition?.estimates.find(r=>r.code===t.code)||null)}));
 }
 // A station estimate stays attached to its sampling protocol. It never modifies the lake-wide model.
 const measures={density:'cell density',biovolume:'biovolume',biomass:'biomass',chlorophyll:'chlorophyll'};
 function stationEstimate(s,issued,names,asOf=today()){
   if(!s||!issued||issued>asOf||add(issued,36)<asOf||s.last>Number(issued.slice(0,4)))return null;
   const windows=[14,30].map(lead=>{
     const start=add(issued,lead),end=add(start,6);
     const w=end>=asOf&&s.windows.find(a=>a.lead===lead);
     const valid=x=>x&&x.n>=rules.weeks&&x.seasons>=rules.seasons;
     const group=x=>valid(x)?{...x,estimates:x.estimates.filter(e=>names[e.code]&&Number.isFinite(e.chance)&&e.chance>=0&&e.chance<=1).map(e=>({...e,name:names[e.code]}))}:null;
     const signal=valid(w?.signal)&&Number.isFinite(w.signal.chance)&&w.signal.chance>=0&&w.signal.chance<=1?w.signal:null;
     return {lead,start,end,season:group(w?.season),high:group(w?.high),signal,probability:signal?.chance??null};
   });
   const active=windows.filter(w=>w.season?.estimates.length);
   if(!active.length)return null;
   const elevated=active.every(w=>w.high?.estimates.length&&(w.signal||s.indicator==='lake'));
   const selected=windows.map(w=>({...w,composition:w[elevated?'high':'season']}));
   const list=candidates(selected);
   const measure=measures[s.measure]||'chlorophyll';
   return {site:s.id,issued,windows,measure,elevated,list,hasSignal:windows.some(w=>w.signal),
     precision:s.precision,name:s.name,location:s.location,country:s.country,medium:s.medium,lakeId:s.lakeId,
     first:s.first,last:s.last,samples:s.samples,coords:s.coords,threshold:s.threshold,indicator:s.indicator,
     url:s.url,source:s.source,dataset:s.dataset,archive:s.archive};
 }
 function stationMethods(v,showSignal=true){
   const monthly=v.precision==='month';
   const sampling=monthly?'The archive gives months only. We compare the month of the target week’s midpoint and its two neighbouring months. Both windows can share the same estimate.':
     'We use the first eligible sample per week within 45 calendar days of the same time of year.';
   const event=v.elevated?'Only samples above the local '+v.measure+' threshold enter these species estimates.':
     'Species chances cover the season, including ordinary weeks. Too few comparable high samples are available to estimate bloom composition.';
   const source='<a target="_blank" rel="noopener noreferrer" href="'+esc(v.url)+'">'+esc(v.source)+' ↗</a>';
   const extra=v.archive?'<a target="_blank" rel="noopener noreferrer" href="'+esc(v.archive)+'">'+esc(v.dataset)+' ↗</a>':esc(v.dataset);
   return '<p>'+esc(v.location)+' · '+esc(v.country)+(v.coords&&!/^-?[0-9]/.test(v.location)?' · '+v.coords.map(n=>n.toFixed(4)+'°').join(', '):'')+'</p>'+
     '<p>'+v.samples+' archived samples · '+v.first+'–'+v.last+' · '+source+' · '+extra+'</p>'+
     (showSignal&&v.hasSignal?'<p>High '+v.measure+' means above the station’s historical 80th percentile. '+(v.measure==='chlorophyll'?'Threshold '+amount(v.threshold)+' mg/m³.':'The total covers only taxa reported in this archive.')+' This is a seasonal indicator. A local sample is needed to confirm a bloom.</p>':'')+
     '<p>'+sampling+' Each season has equal weight. '+event+'</p>'+
     '<p>At least 10 samples in 5 seasons and records of the species in 2 seasons are required. These are historical estimates for planning samples. Current presence and local prediction accuracy are unknown.</p>'+
     v.windows.map(w=>'<p><b>'+w.lead+' days</b> · '+(showSignal&&w.signal?w.signal.hits+' of '+w.signal.n+' samples were high. ':'')+
       (w.season?w.season.n+' seasonal samples across '+w.season.seasons+' seasons.':'No seasonal estimate for this window.')+'</p>').join('');
 }
 function addProfiles(container,taxa){
   for(const row of container.querySelectorAll('.ab-local .ab-species')){
     const t=taxa[row.dataset.code],box=row.querySelector('.ab-profile');
     if(!t||t.name!==row.querySelector('summary i').textContent||box.querySelector('.ab-traits'))continue;
     const impact=t.evidence==='field_case'?'Reported filter impact':'Possible filter impact';
     box.insertAdjacentHTML('afterbegin','<p class="ab-traits"><b>'+esc(t.group)+'</b> · '+esc(t.shape)+'</p><p><b>'+impact+'</b> · '+esc(t.filter)+'</p>');
   }
 }
 function stationTable(v,link=false){
   if(!v?.list?.length)return '';
   const group=v.elevated?'high':'season';
   const title=v.elevated?'If '+v.measure+' is high':'Seasonal species';
   const items=v.list.map(item=>{
     const cells=item.forecasts.map((t,j)=>'<b aria-label="'+v.windows[j].lead+' days · '+(t?percent(t.chance):'no estimate')+'">'+percent(t?.chance)+'</b>').join('');
     const note=item.forecasts.map((t,i)=>{
       const w=v.windows[i],g=w[group];
       return '<p><b>'+w.lead+' days</b> · '+(t?'Recorded in '+t.hits+' of '+g.n+(v.elevated?' high':'')+' samples across '+g.seasons+' seasons. Omitting one season at a time gives '+percent(t.low)+'–'+percent(t.high)+'.':'Insufficient local records.')+'</p>';
     }).join('');
     return '<details class="ab-species" data-code="'+esc(item.code)+'"><summary><i>'+esc(item.name)+'</i>'+cells+'</summary><div class="ab-profile">'+note+'</div></details>';
   }).join('');
   const origin=esc(v.name)+' · '+esc(v.location)+(v.stationCount>1?' · '+v.stationCount+' stations':'');
   const site=link?'<a href="AlgaDoc-bloom.html?site='+encodeURIComponent(v.site)+'">'+origin+' ↗</a>':'';
   return '<div class="ab-record ab-conditional ab-local"><span class="ab-table-head"><span>'+title+'</span><span>14 d</span><span>30 d</span></span>'+
     items+'<small class="ab-definition">'+(v.elevated?'Chance of detecting each species':'Chance of detection this season')+'</small>'+
     '<small class="ab-support">'+(v.precision==='month'?'Monthly records':'Local samples')+' · '+v.first+'–'+v.last+'</small>'+site+'</div>';
 }
 async function localSpecies(id,issued){
   const db=await load('species');
   if(db.issued!==issued)return null;
   const sites=db.stations.filter(s=>s.lakeId===Number(id));
   if(!sites.length)return null;
   const taxa=await load('taxa'),names=Object.fromEntries(Object.entries(taxa).map(([k,t])=>[k,t.name]));
   // Display a named station, never a pooled estimate over the different parts of a lake.
   const local=stationEstimate(sites[0],db.issued,names);
   if(local)local.stationCount=sites.length;
   return local;
 }
 function stationHistory(s,names,target){
   if(!s)return null;
   const rows=s.rows.filter(r=>r[0].slice(5,7)===target.slice(5,7)&&r[0]<target);
   const found=s.columns.flatMap((code,i)=>names[code]?[{code,name:names[code],n:rows.filter(r=>r[i]>0).length}]:[])
     .filter(r=>r.n>0).sort((a,b)=>b.n-a.n||a.name.localeCompare(b.name));
   if(!rows.length||!found.length)return null;
   return {items:found.slice(0,2),month:month(target),n:rows.length,source:s.source,url:s.url,
     first:rows[0][0],last:rows.at(-1)[0],station:s.id};
 }
 async function history(id,book,target){
   if(book.taxon_by_lake?.[id]){
     const obs=await load('occurrences'),rows=obs.lakes[id]||[];
     const last=rows.find(r=>r[0]<=book.issued)?.[0];
     if(last){
       const entries=rows.filter(r=>r[0]===last);
       const items=[...new Set(entries.map(r=>r[1]))].filter(k=>obs.names[k]).slice(0,2).map(code=>{
         const source=obs.sources[entries.find(t=>t[1]===code)[2]];
         return {code,name:obs.names[code],source:source?.creator,url:source?.url};
       });
       if(items.length)return {items,last,source:[...new Set(entries.map(r=>r[2]))].map(k=>obs.sources[k]?.creator||k).join(' · ')};
     }
   }
   if(!Object.hasOwn(book.examples||{},id))return null;
   const series=await load('bloom');
   return stationHistory(series.stations.find(s=>s.lakeId===Number(id)),series.names,target);
 }
 function fromOutlook(id,book,record=book.examples?.[id],asOf=today()){
   const row=book.catalogue?.[id];
   if(!record&&!row)return null;
   const issued=record?.issued||book.issued;
   if(!issued||record?.replay||issued>asOf||record&&Number(record.lake_id)!==Number(id))return null;
   const windows=[14,30].map((lead,i)=>{
     const w=record?record.windows?.find(w=>w.lead===lead):row&&{status:row[9+i],probability:row[7+i],p80:i?(row[18]??row[6]):row[6],mode:row[12+2*i],input_date:row[13+2*i],product:row[16+i]};
     const start=add(issued,lead),end=add(start,6);
     const aligned=(!w?.start||w.start===start)&&(!w?.end||w.end===end);
     const level=(record?.level_forecast||book.level_forecasts?.[id])?.windows?.find(t=>t.lead===lead);
     const ok=aligned&&w?.status==='ok'&&Number.isFinite(w.probability)&&w.probability>=0&&w.probability<=1&&end>=asOf;
     return {lead,start,end,probability:ok?w.probability:null,threshold:ok?w.p80:null,mode:w?.mode,source:w?.product||row?.[16+i]||'Lakes_cci',input:w?.input_date,adjusted:!!level?.applied||!!w?.enso?.applied||!!book.enso_windows?.[id]?.[i+1]?.applied};
   });
   const valid=windows.filter(w=>Number.isFinite(w.probability));
   const sample=record?.olci_comparison?.screened;
   const latest=sample&&Number.isFinite(sample.mean)&&sample.date<=issued&&add(sample.date,30)>=asOf?{value:sample.mean,date:sample.date,valid:sample.valid,total:sample.total}:null;
   return {id:Number(id),issued,windows,latest,threshold:valid.length&&valid.every(v=>v.threshold===valid[0].threshold)?valid[0].threshold:null,
     seasonal:!!valid.length&&valid.every(w=>w.mode==='season'),hasForecast:!!valid.length};
 }
 async function lake(site){
   const book=await load('outlook');
   let id=Number(site.lakeId),record;
   if(!id&&location.protocol.startsWith('http')&&Number.isFinite(site.y)&&Number.isFinite(site.x)){
     const r=await fetch('/observations/outlook?lat='+encodeURIComponent(site.y)+'&lon='+encodeURIComponent(site.x));
     if(!r.ok)return null;
     record=await r.json();id=Number(record.lake_id);
   }
   if(!id)return null;
   const info=fromOutlook(id,book,record);
   if(!info)return null;
   await enrich(info);
   const target=info.windows.find(w=>w.probability!==null)?.start||info.issued;
   info.past=await history(id,book,target).catch(()=>null);
   return info;
 }
 async function enrich(info,includeLocal=true){
   const {id}=info;
   const evidence=info.hasForecast?await load('bloom-evidence').catch(()=>null):null;
   const linked=evidence?.lakes?.[id];
   const series=linked?await load('bloom').catch(()=>null):null;
   const station=series?.asOf===evidence?.asOf&&series?.stations?.find(s=>s.id===linked.station&&Number(s.lakeId)===id);
   for(const w of info.windows){
     w.check=w.mode==='season'&&evidence?.asOf!==info.issued?null:calibration(w,evidence);
     w.composition=participation(w,info.issued,station,series?.names,evidence,id);
   }
   info.candidates=candidates(info.windows);
   if(includeLocal&&!info.candidates.length)info.local=await localSpecies(id,info.issued).catch(()=>null);
   return info;
 }
 const seasonLabel=p=>p.month?'Past '+p.month+' samples':'Recorded '+when(p.last,true);
 function week(w,issued){
   const year=w.end.slice(0,4)!==issued.slice(0,4);
   const first=w.start.slice(0,7)===w.end.slice(0,7)?Number(w.start.slice(-2)):when(w.start,w.start.slice(0,4)!==w.end.slice(0,4));
   return first+'–'+when(w.end,year);
 }
 function metrics(v){
   return v.windows.map(w=>{
     const verdict=classify(w.probability);
     const check=w.check?'<small class="ab-accuracy">Past accuracy <b>'+percent(w.check.accuracy)+'</b></small>':'';
     return '<div data-lead-days="'+w.lead+'" data-tone="'+verdict.tone+'"><span>'+(v.issued===today()?'In '+w.lead+' days':w.lead+'-day outlook')+
       '</span><small>'+week(w,v.issued)+'</small><div class="ab-verdict"><strong>'+percent(w.probability)+'</strong><b>'+verdict.text+'</b></div>'+check+'</div>';
   }).join('');
 }
 function checkText(w){
   const c=w.check;
   if(!c)return w.probability===null?'No estimate for this week.':'No comparable accuracy check available.';
   return 'In '+c.period+', '+Math.round(c.n*c.accuracy).toLocaleString('en-GB')+' of '+c.n.toLocaleString('en-GB')+
     ' comparable lake weeks were '+(c.above?'above':'at or below')+' the local threshold ('+percent(c.accuracy)+'). The test covers predictions from '+
     c.low+'% to '+(c.high===100?'100%':'under '+c.high+'%')+' across lakes.'+
     (c.gap?' The seasonal test used an archive at least '+c.gap.toLocaleString('en-GB')+' days old.':'');
 }
 function confidence(v,full=false){
   if(!v?.hasForecast)return '';
   const active=v.windows.filter(w=>w.probability!==null);
   const intro=v.threshold!=null?'The signal is a weekly median chlorophyll-a above '+amount(v.threshold)+' mg/m³ for this lake.':
     'The signal is a weekly median chlorophyll-a above the local threshold for each satellite product.';
   const checks=v.windows.map(w=>'<p><b>'+w.lead+' days</b> · '+checkText(w)+'</p>').join('');
   const detail=active.some(w=>w.check)?'<p>Past accuracy counts how often the more likely outcome was correct in the same forecast range and time horizon. This is a historical check across many lakes using the same satellite product and model. Accuracy at this lake is unknown.</p>':'';
   const support=active.filter(w=>w.composition?.estimates.length);
   const methods=support.length?'<p><b>Species if the signal appears</b> · The percentages show how often each species reached 10% of total biomass in comparable local samples. Several species can qualify together.</p>'+
     support.map(w=>{
       const m=w.composition;
       return '<p><b>'+w.lead+' days</b> · '+m.sampleCount+' weeks across '+m.seasons+' seasons, '+m.records[0].date.slice(0,4)+'–'+m.records.at(-1).date.slice(0,4)+'.</p>';
     }).join('')+'<p>We match the first complete local sample in each high week within 45 calendar days of the target time of year. Each season has equal weight. The estimates rely on older samples and may change with local conditions.</p>'+
     (full?'<p>We require at least '+rules.weeks+' high weeks across '+rules.seasons+' seasons and a contribution in at least '+rules.positiveSeasons+' seasons. We can name '+support[0].composition.codes+' monitored taxa here. All other biomass stays in the total.</p>':''):'';
   return '<p>'+intro+' A water sample is needed to confirm a bloom.</p>'+checks+detail+methods;
 }
 function candidateText(v,item){
   return v.windows.map((w,i)=>{
     const t=item.forecasts[i],m=w.composition;
     if(!t||!m)return '<p><b>'+w.lead+' days</b> · Too few local observations.</p>';
     return '<p><b>'+w.lead+' days · '+percent(t.chance)+'</b> · Reached 10% of biomass in '+t.hits+' of '+m.sampleCount+
       ' high weeks. Leaving out one season at a time gives '+percent(t.low)+'–'+percent(t.high)+'.</p>';
   }).join('');
 }
 function conditional(v,compact=false){
   if(!v.candidates?.length)return '';
   const rows=v.candidates.map(item=>{
     const result='<summary><i>'+esc(item.name)+'</i>'+item.forecasts.map((t,i)=>'<b aria-label="'+v.windows[i].lead+' days · '+
       (t?percent(t.chance):'not enough data')+'">'+percent(t?.chance)+'</b>').join('')+'</summary>';
     return '<details class="ab-species" data-code="'+esc(item.code)+'">'+result+'<div class="ab-profile">'+
       (compact?'':candidateText(v,item))+'</div></details>';
   }).join('');
   const numbers=v.windows.map(w=>w.composition?.sampleCount||null);
   const basis=numbers.every(Boolean)?numbers.join(' and ')+' past weeks':numbers.filter(Boolean)[0]+' past weeks for one horizon';
   return '<div class="ab-record ab-conditional"><span class="ab-table-head"><span>If chlorophyll is high</span><span>14 d</span><span>30 d</span></span>'+
     rows+'<small class="ab-definition">Chance of reaching 10% of biomass</small>'+
     '<small class="ab-support">Limited data · '+basis+'</small></div>';
 }
 function species(p){
   const rows=p.items.map(t=>'<details class="ab-species" data-code="'+esc(t.code)+'"><summary><i>'+esc(t.name)+'</i>'+
     (Number.isInteger(t.n)?'<small>'+t.n+' of '+p.n+'</small>':'')+'</summary><div class="ab-profile"></div></details>');
   return '<div class="ab-record"><span>'+esc(seasonLabel(p))+'</span>'+rows.join('')+'</div>';
 }
 function connectSpecies(el,v){
   const p=v.candidates?.length?v.windows.find(w=>w.composition?.estimates.length).composition:v.past;
   for(const entry of el.querySelectorAll('.ab-species')){
     entry.ontoggle=async()=>{
       if(!entry.open||entry.dataset.loading)return;
       entry.dataset.loading='true';
       const box=entry.querySelector('.ab-profile'),code=entry.dataset.code;
       const item=(v.candidates?.length?v.candidates:p.items).find(t=>t.code===code);
       const source=item.source||p.source||'',url=item.url||p.url;
       const record=item.forecasts?'Local biomass · '+p.area:p.month?'Seen in '+item.n+' of '+p.n+' '+p.month+' samples, '+p.first.slice(0,4)+'–'+p.last.slice(0,4):'Recorded '+when(p.last,true);
       const credit=/^https:\/\//.test(url||'')?'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(source)+' ↗</a>':esc(source);
       box.innerHTML=(item.forecasts?candidateText(v,item):'')+'<p>'+esc(record)+' · '+credit+'</p>';
       try{
         const t=(await taxonReference.catalogue())[code];
         if(!t||t.name!==item.name)throw Error('Unknown profile');
         const impact=t.evidence==='field_case'?'Reported filter impact':'Possible filter impact';
         box.innerHTML+='<p><b>'+esc(t.group)+'</b> · '+esc(t.shape)+'</p><p><b>'+impact+'</b> · '+esc(t.filter)+'</p>';
       }catch{box.innerHTML+='<p>Taxon reference unavailable.</p>'}
       delete entry.dataset.loading;
       // Keep the selected row and the start of its profile in view on short screens.
       if(entry.isConnected&&entry.open){
         const parent=document.getElementById('detail');
         const end=entry.getBoundingClientRect().bottom;
         if(end>parent.getBoundingClientRect().bottom-20){
           const anchors=[entry.parentElement,entry];
           const start=anchors.find(node=>node&&end-node.getBoundingClientRect().top<=parent.clientHeight-32)||entry;
           parent.scrollTop+=Math.max(0,start.getBoundingClientRect().top-parent.getBoundingClientRect().top-5);
         }
       }
     };
   }
 }
 function compact(v){
   if(!v)return '<div class="ab-heading">Bloom outlook</div><p>No matching lake record. Species unknown.</p>';
   const sample=v.latest,p=v.past;
   const localSignal=!v.hasForecast&&v.local?.hasSignal;
   const caption=v.hasForecast?'High chlorophyll can indicate a bloom.':localSignal?'Seasonal chance of high '+v.local.measure+' at this station.':'No current bloom estimate.';
   const speciesList=conditional(v,true)||stationTable(v.local,true)||(p?'<p class="ab-gap">Species forecast unavailable.</p>'+species(p):
     '<p class="ab-gap">Too few local samples to estimate species.</p>');
   const more=(v.hasForecast?confidence(v):'')+(v.local?stationMethods(v.local,localSignal):'');
   return '<div class="ab-heading"><b>Bloom outlook</b><span>Issued '+when(v.issued,true)+'</span></div>'+
     '<p class="ab-caption">'+caption+'</p>'+
     (v.hasForecast||localSignal?'<div class="ab-grid">'+metrics(localSignal?v.local:v)+'</div>':'')+
     (v.seasonal?'<p class="ab-gap">Seasonal history only. The outcome is uncertain.</p>':'')+speciesList+
     (!v.local&&!v.candidates.length?'<button type="button" class="ab-browse">Find sites with species estimates →</button>':'')+
     (sample?'<div class="ab-observation"><span>Chlorophyll · '+when(sample.date)+'</span><strong>'+amount(sample.value)+' mg/m³</strong></div>':'')+
     (more?'<details class="ab-checks"><summary>How reliable is this?</summary>'+more+'</details>':'');
 }
 let active;
 function show(site){
   const el=document.getElementById('algaeBrief');
   if(!el||active===site)return;
   active=site;
   el.hidden=!site?.rings?.length;
   delete el.dataset.lake;
   el.replaceChildren();
   if(el.hidden)return;
   el.textContent='Checking bloom indicators…';
   lake(site).then(v=>{
     if(site!==active)return;
     el.innerHTML=compact(v);
     if(v?.local)load('taxa').then(taxa=>addProfiles(el,taxa)).catch(()=>{});
     const browse=el.querySelector('.ab-browse');
     if(browse)browse.onclick=()=>{
       document.getElementById('back').click();
       document.getElementById('explore').click();
       const query=document.getElementById('query');
       query.value='species';query.dispatchEvent(new Event('input',{bubbles:true}));
     };
     if(!v?.local&&(v?.past||v?.candidates?.length))connectSpecies(el,v);
     el.dataset.lake=String(v?.id||'');
   }).catch(()=>{if(active===site)el.textContent='Algae outlook unavailable. Try again in Lake outlook.'});
 }
 return {rules,week,addProfiles,stationMethods,stationTable,stationEstimate,classify,performance,confidence,conditional,participation,calibration,candidates,load,lake,enrich,fromOutlook,stationHistory,metrics,compact,show,when,amount,seasonLabel};
})();
