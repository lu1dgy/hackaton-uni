'use strict';
(async function(){
 const $=id=>document.getElementById(id), m=AlgaDocBloom;
 const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
 const num=(n,d=2)=>Number.isFinite(n)?n.toLocaleString('en-US',{maximumFractionDigits:d}):'—';
 const pct=n=>n>0&&n<.005?'<1%':n<1&&n>.995?'>99%':Math.round(100*n)+'%';
 const when=(d,year=true)=>new Date(d+'T00:00Z').toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:year?'numeric':undefined});
 const link=(url,label)=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(label)+'</a>';
 const detail=(label,html)=>'<details><summary>'+label+'</summary>'+html+'</details>';
 const table=(head,rows)=>'<div class="scroll"><table><thead><tr>'+head.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
 const download=(content,name,type)=>{
   const href=URL.createObjectURL(new Blob([content],{type})),a=document.createElement('a');
   a.href=href;a.download='AlgaDoc-'+name;a.click();setTimeout(()=>URL.revokeObjectURL(href),5000);
 };
 const params=new URLSearchParams(location.search);
 const [book,taxa,ocean]=await Promise.all([AlgaDocAlgae.load('bloom'),AlgaDocAlgae.load('taxa'),AlgaDocAlgae.load('bloom-sea').catch(()=>({}))]);
 const names=Object.fromEntries(Object.entries(taxa).map(([k,v])=>[k,v.name]));
 if(Object.entries(book.names).some(([k,v])=>names[k]!==v))throw Error('Station archive and taxon catalogue differ. Refresh both files.');
 const series=new Map(book.stations.map(s=>[s.id,s]));
 const db=await AlgaDocAlgae.load('species').catch(()=>null);
 const localSites=[];
 if(db?.issued===book.asOf){
   const atlas=await AlgaDocAlgae.load('outlook').catch(()=>null);
   for(const r of db.stations){
     const local=AlgaDocAlgae.stationEstimate(r,db.issued,names);
     if(!local||series.has(r.id))continue;
     const linked=r.lakeId&&atlas?.issued===db.issued?AlgaDocAlgae.fromOutlook(r.lakeId,atlas):null;
     if(linked?.hasForecast)await AlgaDocAlgae.enrich(linked,false);
     const columns=[...new Set(local.windows.flatMap(w=>(w.season?.estimates||[]).map(e=>e.code)))];
     const site={...r,local,linked,columns,area:r.country};
     localSites.push(site);series.set(r.id,site);
   }
 }
 const medium={sea:'Sea',lake:'Lake',river:'River'};
 const starting={kinneret:'2012-03-26',hamp10:'2012-08-06',hamp13:'2007-07-16',freeport:'2023-03-13'};
 const stations=$('station'),issues=$('issue'),view=$('view');
 let lead=[7,14,30].includes(+params.get('lead'))?+params.get('lead'):14;
 let s,run,cut,report,grid,revealed=false;
 let archive=params.get('archive')==='1'||params.has('issue')||params.get('ocean')==='1',revision=0;
 const label=k=>k==='other'?'Other taxa':names[k];
 const newest=()=>new Date().toISOString().slice(0,10);
 const digits=x=>Number.isFinite(x)?x.toFixed(3):'—';
 const fine=x=>Number.isFinite(x)?x.toFixed(6):'—';
 // Available stations are determined from actual dated measurements and out-of-sample checks.
 const eligibility=new Map();
 function eligible(r){
   if(r.lakeId||r.local||r.confirmed)return true;
   if(!eligibility.has(r.id)){
     const age=m.day(newest())-m.day(r.rows.at(-1)[0]);
     const ok=age>=0&&age<=21&&book.asOf<=newest()&&[14,7,30].some(h=>{
       try{const trial=m.run(r,names,h,book.asOf);return m.canEstimate(trial.stats)&&!!trial.predict(book.asOf)}
       catch{return false}
     });
     eligibility.set(r.id,ok);
   }
   return eligibility.get(r.id);
 }
 function stationsMenu(selected){
   stations.replaceChildren();
   for(const k of ['lake','sea','river']){
     const g=document.createElement('optgroup');g.label=medium[k];
     for(const r of series.values())if(r.medium===k&&(archive||r.id===selected||eligible(r))){
       if(r.local){
         const group=sitesOf(r);
         if(r!==group[0])continue;
         const active=group.find(x=>x.id===selected)||r;
         g.append(new Option(r.name+' · '+r.country,active.id));
         continue;
       }
       g.append(new Option(r.name+' · '+(!archive&&r.lakeId?r.area.split(', ').at(-1):r.area),r.id));
     }
     if(g.children.length)stations.append(g);
   }
 }
 function feature(key){
   return m.features[key]||({age:['Sample age','days'],level:['Previous reading',''],seasonSin:['Season (sine)',''],seasonCos:['Season (cosine)','']})[key]||[label(key.slice(6)),'share'];
 }
 function profile(code){
   const t=taxa[code],has=s.columns.includes(code)||s.species===code;
   const measures=Object.entries(t.size||{}).map(([k,[lo,hi,,src]])=>{
     const span=lo==null||hi==null?'Range unavailable':num(lo)+'–'+num(hi)+' µm';
     return [esc(k.replaceAll('_',' ')),span,t.sources?.[src]?link(t.sources[src],src):'—'];
   });
   $('profile').innerHTML='<i>'+esc(t.name)+'</i> · '+esc(t.group)+
     '<p class="'+(has?'':'amber')+'">'+(s.local?(has?'Recorded at this station in comparable seasons.':'No supported seasonal estimate for this species here.'):has?'Measured in this station series.':'No species-specific measurements in this series. Local presence is unknown.')+'</p>'+
     '<p>'+esc(t.shape)+'</p>'+(measures.length?table(['Dimension','Reference range','Source'],measures):'<p>No reference dimensions available.</p>')+
     '<p>Reference dimensions vary by life stage. Colony size, aggregates and site conditions can change filter behaviour.</p>';
 }
 function reference(){
   return detail('Taxon reference · '+Object.keys(names).length+' entries','<p>Reference traits describe the organism. Check the local record for evidence of its presence.</p><label>Taxon<select id="taxon"></select></label><div id="profile"></div>');
 }
 function bindTaxa(first){
   for(const [k,v] of Object.entries(names))$('taxon').append(new Option(k+' · '+v,k));
   $('taxon').value=first||Object.keys(names)[0];$('taxon').onchange=()=>profile($('taxon').value);profile($('taxon').value);
 }
 function sourceCredits(){
   if(s.id!=='kinneret')return '';
   return detail('Station A data credits','<p>AlgaDoc joined daily GEISHA records provided by the Forest Ecosystem Monitoring Cooperative under '+link('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')+'. Some zeroes are absences filled by the data providers.</p><p>'+link(s.url,'Zohary et al. (2014), biomass')+' · '+link(s.url.replace('phytoplankton-data','raw-sonde-data'),'Imberger and Marti (2014), temperature')+' · '+link(s.url.replace('phytoplankton-data','raw-nutrient-data'),'Beei-Shlevin et al. (2021), chemistry')+' · '+link(s.url.replace('phytoplankton-data','daily-weather-data'),'Ziv et al. (2014), weather')+'</p>');
 }
 function unavailable(reason){
   view.innerHTML='<section id="reading" class="empty"><h2>'+esc(s.name)+'</h2><p>No current estimate. '+esc(reason)+'</p><button id="seeArchive">View past samples</button></section>';
   $('seeArchive').onclick=()=>changeMode(true);
 }
 async function lakeForecast(key){
   view.textContent='Checking satellite observations…';
   const v=await AlgaDocAlgae.lake(s).catch(()=>null);
   if(key!==revision)return;
   if(!v?.hasForecast){unavailable('The satellite record has no usable forecast for these weeks.');return}
   const p=v.past,l=v.latest,threshold=Number.isFinite(v.threshold)?' above '+num(v.threshold)+' mg/m³':' above the local threshold';
   const species=AlgaDocAlgae.conditional(v)||'<p>No reliable local species forecast.</p>';
   const observation=l?'<div class="lake-observation"><span>Latest satellite reading</span><b>'+AlgaDocAlgae.amount(l.value)+' mg/m³</b><span>Sentinel-3 · '+when(l.date)+'</span></div>':'';
   const provenance=(l?'<p>Sentinel-3 OLCI · '+l.valid+' of '+l.total+' pixels passed screening on '+when(l.date)+'.</p>':'')+
     '<p>The threshold is the 80th percentile of daily chlorophyll-a from 2002 to 2016. Source · ESA Lakes_cci.</p>'+
     (p?'<p>'+esc(s.area)+' · '+link(p.url,p.source)+' · Local sampling history. The archive cannot establish current presence.</p>':'')+sourceCredits();
   view.innerHTML='<section id="reading" class="lake-reading"><div class="head"><h2>'+esc(s.name)+'</h2><span>Issued '+when(v.issued)+'</span></div>'+
     '<div class="lake-grid"><div><h3>Chance of a bloom signal</h3><div class="ab-grid">'+AlgaDocAlgae.metrics(v)+'</div></div>'+
     '<div class="lake-species">'+species+'</div></div>'+observation+'</section>'+
     '<div id="readout"><p>The signal is weekly chlorophyll-a'+threshold+'. A local sample is needed to confirm a bloom. Current species are unknown.</p></div>'+
     detail('How reliable is this?',AlgaDocAlgae.confidence(v,true))+detail('Measurements and sources',provenance)+reference();
   bindTaxa(v.candidates?.[0]?.code||p?.items[0]?.code);
   report={product:'AlgaDoc',type:'lake-chlorophyll',lake:s.name,...v};
   $('save').disabled=false;
 }
 // Sites that share a water body stay separate. A change of sampling point recalculates the whole card.
 const sitesOf=r=>r?.local?localSites.filter(x=>x.name===r.name&&x.country===r.country&&x.medium===r.medium):[];
 function displayLocal(site){
   const v=site.local,signal=v.hasSignal;
   const point=esc(v.location)+' · '+esc(v.country);
   const visible=site.linked?.hasForecast?site.linked:signal?v:null;
   const title=visible===v?'Chance of high '+v.measure:'Chance of high chlorophyll';
   const intro=visible?'<h3>'+title+'</h3><div class="ab-grid">'+AlgaDocAlgae.metrics(visible)+'</div>':
     '<h3>Species outlook</h3><p class="local-note">Local samples support a seasonal estimate. There is no reliable bloom forecast for these weeks.</p>'+
     '<div class="ab-grid local-period">'+v.windows.map(w=>'<div><span>'+w.lead+' days</span><small>'+AlgaDocAlgae.week(w,v.issued)+'</small></div>').join('')+'</div>';
   const origin=visible===v?'Local seasonal estimate':visible?'Lake satellite forecast · seasonal species':'Seasonal estimate';
   const guide=v.elevated?'The species percentages apply when '+v.measure+' is high. Multiple species can occur together.':
     'The percentages show the chance of recording each species this season. Bloom composition is unknown.';
   const method=AlgaDocAlgae.stationMethods(v,visible===v)+(visible&&visible!==v?AlgaDocAlgae.confidence(visible,true):'');
   const rows={};
   for(const w of v.windows)for(const e of w.season?.estimates||[])rows[e.code]=e.name;
   const tableRows=Object.entries(rows).map(([k,n])=>[esc(n),...v.windows.map(w=>{
     const rec=w.season?.estimates.find(t=>t.code===k);
     return rec?pct(rec.chance)+' · '+rec.hits+' / '+w.season.n:'—';
   })]);
   const counts=table(['Taxon','14 days','30 days'],tableRows);
   const samples='<p>Seasonal chance of detection and sample counts. The percentage weights seasons equally. Counts include all eligible samples, even when the bloom indicator was low.</p>'+counts;
   const reportTitle='<div class="head"><h2>'+esc(v.name)+'</h2><span>'+point+'</span></div>';
   view.innerHTML='<section id="reading" class="lake-reading local-reading">'+reportTitle+
      (archive?'<h3>Seasonal sample archive · '+v.first+'–'+v.last+'</h3>'+samples:
      '<div class="lake-grid"><div>'+intro+'</div><div class="lake-species">'+AlgaDocAlgae.stationTable(v)+'</div></div>'+
      '<div class="lake-observation"><span>'+origin+'</span><span>Issued '+when(v.issued)+'</span></div>')+'</section>'+
      (archive?method:'<div id="readout"><p>'+guide+' Estimates use historical observations. Current presence is unknown.</p></div>'+
        detail('How reliable is this?',method)+detail('Seasonal sample counts',samples))+reference();
   AlgaDocAlgae.addProfiles(view,taxa);
   bindTaxa(v.list[0].code);
   report={product:'AlgaDoc',type:archive?'species-archive':'seasonal-species',issued:v.issued,station:v,
     satellite:site.linked?.hasForecast?site.linked.windows:undefined};
   $('save').disabled=false;
 }
 function changeMode(next){
   const current=stations.value||initial;
   archive=next;
   $('includeOcean').checked=false;
   stationsMenu(current);
   stations.value=current;
   reload();shareLocation();
 }
 function draw(){
   revealed=false;render();
 }
 function render(){
   report=null;$('save').disabled=true;
   const a=issues.value?run.predict(issues.value):null;
   const z=run.stats,q=z.mixture,codes=run.codes,obs=a?.observed;
   const source=s.url?link(s.url,s.source):esc(s.source);
   const extra=s.species?' · '+link('https://myfwc.com/research/redtide/statewide/','FWC categories')+' · '+link('https://open-meteo.com/en/docs/marine-weather-api','Marine grid')+' · '+link('https://open-meteo.com/en/docs/historical-weather-api','ERA5 weather')+' · '+link('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0'):s.panel?' · '+link('https://open.canada.ca/en/open-government-licence-canada','Open Government Licence – Canada'):'';
   const kind=s.confirmed?'Confirmed bloom':s.species?'K. brevis bloom':s.panel?'High cell count':s.medium==='river'?'High fluorescence':'High biomass';
   const basis=s.panel?'Share of five species':s.confirmed||s.medium==='lake'?'Biomass share':'';
   const trigger=s.confirmed?'Local assessment records a bloom':num(run.threshold)+' '+s.unit;
   const threshold=s.confirmed?'Confirmed by the local monitoring team.':s.species?'Above the FWC bloom threshold of '+trigger+'.':'Above '+trigger+', the 80th percentile of the training record.';
   const describe=s.confirmed?'Local labels define this outcome.':s.species?'Only Karenia brevis is counted here.':s.panel?'Only the five counted species enter the total.':s.medium==='river'?'A sensor signal alone cannot identify species.':'The total includes all reported taxa.';
   const gated=m.canEstimate(z);
   const fresh=run.predict(cut);
   const missing=grid?'HYCOM overlap ended in 2024.':!fresh?'No sample available in the previous 21 days.':!gated?'The local test needs more evidence or a lower error than the seasonal model.':'';
   const list=vals=>codes.map((k,i)=>({k,v:vals[i]})).sort((l,r)=>r.v-l.v);
   const bar=({k,v})=>'<div class="taxon"><i>'+esc(label(k))+'</i><b>'+esc(pct(v))+'</b><div class="track"><span style="width:'+100*v+'%"></span></div></div>';
   const cards=vals=>list(vals).slice(0,2).filter(o=>o.v>0).map(bar).join('');
   const guide='<p>Request a sample at the intake depth. Compare the counts with filter pressure and backwash logs.</p>';
   let reading='',analysis='',methods='',coverage='',first=s.species||codes[0];
   if(a){
     const {min:low,max:high,n,positive}=a.band;
     const check=!archive&&AlgaDocAlgae.performance(a.probability,{low,high,n,rate:positive/n});
     const verdict=AlgaDocAlgae.classify(a.probability);
     const direction=archive?'':'<span class="station-direction" data-tone="'+verdict.tone+'">'+verdict.text+'</span>';
     const reliability=archive?'<p class="detail">Season alone '+esc(pct(a.season))+'</p>':
       '<p class="detail">'+(check?'Past accuracy <b>'+esc(pct(check.accuracy))+'</b>':n<AlgaDocAlgae.rules.minimumChecks?
         'Too few similar weeks to rate accuracy.':'No comparable accuracy check.')+'</p>';
     const mix=a.composition,ranking=mix?list(mix.values):[];
     first=ranking.find(r=>r.k!=='other')?.k||first;
     const validation=obs?'<div class="kicker amber">Lab or sensor record</div><p>Check the first measurement in the target week.</p><button id="show">Reveal sample</button>':
       '<div class="kicker">Latest sample · '+when(a.sample,false)+'</div><p class="name">'+(s.confirmed?(a.signal?'Bloom':'No bloom'):num(a.signal)+' '+s.unit)+'</p><p class="detail">'+threshold+'</p>';
     const actual=obs&&revealed?'<div class="kicker amber">'+when(obs.date)+' · '+(obs.high?'High':'Below or at limit')+'</div>'+
       '<p><b>'+(s.confirmed?(obs.high?'Confirmed bloom':'No bloom'):num(obs.value)+' '+s.unit)+'</b></p>'+
       (obs.shares?cards(obs.shares):'<p>Species shares unavailable.</p>'):validation;
     const composition=mix?'<div class="kicker">'+(s.confirmed?'If a bloom occurs':'If high')+' · '+basis+'</div>'+cards(mix.values):
       '<div class="kicker">Species coverage</div>'+(s.species?'<p class="name">'+esc(names[s.species])+'</p><p>Only this species is monitored here.</p>':'<p>No composition estimate.</p><p class="detail">Local counts or biomass by taxon are needed for enough high samples.</p>');
     reading='<section id="reading"><div class="head"><h2>'+esc(s.name)+'</h2><span>'+(grid?'HYCOM replay':obs?'Historical replay':'Research estimate')+' · '+when(a.issue)+' · +'+lead+' days</span></div><div class="grid">'+
       '<div class="cell"><div class="kicker">'+kind+'</div><div class="station-probability"><strong class="value">'+esc(pct(a.probability))+'</strong>'+direction+'</div><p>'+when(a.start,false)+' – '+when(a.end)+'</p>'+reliability+'</div>'+
       '<div class="cell">'+composition+'</div><div class="cell observed">'+actual+'</div></div></section>';
     const reasons=a.factors.filter(f=>f.value!==null&&Math.abs(f.contribution)>.005).sort((x,y)=>Math.abs(y.contribution)-Math.abs(x.contribution));
     const signal=key=>key==='level'?num(a.signal)+' '+s.unit:key==='age'?(m.day(a.issue)-m.day(a.sample))+' days':null;
     const field=f=>signal(f.key)??(f.value==null?'Missing':f.key.startsWith('share_')?esc(pct(f.value)):num(f.value,3)+' '+feature(f.key)[1]);
     const effect=f=>f.contribution===null?'Context only':f.value==null?'Mean input':(f.contribution>0?'+':'')+digits(f.contribution);
     const why=reasons.slice(0,3).map(f=>esc(feature(f.key)[0])+' '+(f.contribution>0?'↑':'↓')).join(' · ');
     reading+='<div id="readout"><p>'+(obs?threshold+' '+describe:'The estimate applies to the first sample in this week. Confirm conditions at the intake before changing filter operations.')+
       (obs&&revealed?' <button class="text" id="toggle">Hide sample</button>':'')+'</p></div>';
     analysis='<p>'+esc(s.area)+' · '+esc(s.description)+'</p>'+
       '<p>Last input on '+when(a.sample)+' · '+(s.confirmed?(a.signal?'Bloom':'No bloom'):num(a.signal)+' '+s.unit)+'. '+describe+'</p>'+
       '<div class="block"><div><h3>Why this estimate</h3><p><b>'+why+'</b></p><p>Arrows show the strongest effects relative to average inputs in the training period. They describe associations only.</p></div>'+
       '<div><h3>At the treatment plant</h3>'+guide+'<p>Filter blockage and service intervals need independent checks at the plant.</p></div></div>';
     methods=detail('Inputs and data gaps',(grid?'<p>Offshore inputs on '+when(a.gridDate)+' at 12 UTC · '+link(grid.url,grid.source)+' · grid centre '+grid.coords.join(', ')+' · '+grid.km+' km from the station. The analysis is assumed available after three days. Surface flow may differ from intake flow.</p>':'')+table(['Factor','Last reading','Training weeks','Effect'],a.factors.map(f=>[esc(feature(f.key)[0]),field(f),num(f.n,0),effect(f)]))+
       '<p>Effects are additive changes in log odds from the fitted model. The previous reading enters on a log scale. Missing values use the training mean. Context-only readings had too little training history or variation.</p>'+
       '<p>Unavailable channels at this station include '+(Object.keys(m.features).filter(k=>!s.columns.includes(k)&&!grid?.columns.includes(k)).map(k=>m.features[k][0].toLowerCase()).join(', ')||'none')+'.</p>');
     if(mix){
       const seen=obs?.shares&&revealed;
       coverage=detail('All measured taxa and shares',table(['Taxon','If high',...(seen?['Sample']:[])],ranking.map(({k,v})=>[esc(k==='other'?'Other taxa':k+' · '+label(k)),esc(pct(v)),...(seen?[esc(pct(obs.shares[codes.indexOf(k)]))]:[])]))+
         '<p>Conditional shares average the 12 most similar earlier high samples, using only information available at each issue date. Shares indicate the expected composition if high, distinct from the probability of a high reading. Displayed values are rounded.</p><p class="detail">Earlier target samples · '+mix.dates.join(', ')+'</p>');
     }
     report={product:'AlgaDoc',asOf:cut,station:{...s,rows:undefined},ocean:grid?{...grid,rows:undefined}:undefined,lead,threshold:run.threshold,scope:describe,codes,
       names:Object.fromEntries(codes.map(k=>[k,label(k)])),estimate:{...a,observed:revealed?a.observed:null,...(!archive?{check:check||null}:{})},heldOut:z,archiveWarning:missing,units:m.features};
     $('save').disabled=false;
   }
   const comparison=grid?'<p><b>Matched weeks only</b> · The same samples were used in all three tests.</p>'+table(['Local model','Brier score'],[['Without grid data',fine(z.localOnly)],['With temperature',fine(z.withTemperature)],['With temperature and currents',fine(z.brier)]])+'<p>Adding currents '+(z.brier<z.withTemperature?'reduced':'did not reduce')+' the error in this archive. Sparse blooms limit this comparison.</p>':'';
   const calibration=a&&a.band.n?'<p>For all test estimates in the '+a.band.min+'–'+a.band.max+'% range, '+a.band.positive+' of '+a.band.n+' samples were high. '+(a.band.n<10?'Very few weeks fall in this range. ':'')+'Past accuracy counts correct yes or no forecasts in this range for this station and lead. We show it for at least 30 checks on one side of 50%.</p>':'';
   const transitions=detail('New high readings and continuing highs',table(['Previous sample','High outcomes','Brier','Season'],[['At or below limit',z.afterLow],['High',z.afterHigh]].map(([k,v])=>[k,v.positives+' / '+v.n,digits(v.brier),digits(v.season)]))+
     '<p>The first row checks the chance of a new high after a lower observation. The second checks a high after an earlier high. Sampling gaps prevent exact dating of an onset or proof that the signal stayed high throughout.</p>');
   const check='<div class="block"><div><h3>How reliable was the signal?</h3><p><b>'+z.positives+' high readings in '+z.test+' test weeks.</b> '+z.missing+' weeks lacked matched evidence. Training used '+z.train+' weeks before '+when(s.test)+'.</p>'+
     table(['Probability error','Brier score'],[['AlgaDoc',digits(z.brier)],['Season alone',digits(z.season)],['Repeat last status',digits(z.persistence)]])+
     '<p>Lower scores mean smaller probability errors. '+(!gated?'Evidence is limited or the seasonal score was as good or better. ':'')+'Archival tests cannot establish performance at a new intake.</p>'+calibration+comparison+'</div>'+
     '<div><h3>How reliable was the ranking?</h3>'+(q?'<p><b>'+q.matches+' of '+q.n+' leading categories matched</b> in high test samples.'+(codes.includes('other')?' This includes the combined remainder. Among the '+q.namedTotal+' samples led by a named taxon, '+q.namedMatches+' leaders matched.':'')+'</p><p>Average share error was '+esc(pct(q.error))+', compared with '+esc(pct(q.reference))+' for the mean of all '+q.train+' high training samples. This error is half the sum of absolute share differences.</p>':
     '<p>No verified ranking for this station and forecast window.</p>')+
     '<p>'+esc(s.notes)+'</p></div></div>';
   const siteInfo='<p class="detail">'+source+extra+(grid?' · '+link(grid.url,'HYCOM GOFS 3.1'):'')+' · '+num(s.rows.length)+' records · '+when(s.rows[0][0])+' – '+when(s.rows.at(-1)[0])+'</p>';
   view.innerHTML=reading+(!a?'<h2>No matched weeks</h2>':'')+coverage+
     detail('Why this estimate',analysis+methods)+
     detail('Model accuracy',check+transitions)+reference()+
     detail('Data and sources',siteInfo+sourceCredits()+
     detail('How the forecast works','<p>For each issue, AlgaDoc uses the latest available sample within 21 days. '+(s.confirmed?'Release dates come from your file.':'A two-day reporting delay is assumed. Actual laboratory and weather publication times may differ.')+' The station model is a regularized logistic regression. The seasonal comparison uses only the time of year. Weekly tests start on Mondays after the training period. Missing outcomes stay unscored.</p><p>The archive snapshot is dated '+when(cut)+'. A new research estimate requires at least 30 matched test weeks, at least five events in each class and a lower Brier score than season alone. These screening criteria do not establish reliability. The result is for planning local sampling. It cannot establish toxicity or water safety.</p>'));
   for(const id of ['show','toggle'])if($(id))$(id).onclick=()=>{revealed=!revealed;render()};
   bindTaxa(first);
 }
 function available(trial){
   const estimate=cut<=newest()&&trial.predict(cut);
   if(!estimate||m.day(newest())-m.day(estimate.sample)>21)return null;
   return estimate;
 }
 function leadOptions(){
   // Every lead must independently pass the same freshness and validation checks as its detail card.
   let selected;
   for(const b of document.querySelectorAll('[data-lead]')){
     const h=Number(b.dataset.lead);
     b.setAttribute('aria-pressed',h===lead);
     b.textContent=h+' days';
     if(archive||s.lakeId)continue;
     const result=document.createElement('span');
     result.textContent='—';
     try{
       const trial=m.run(s,names,h,cut);
       if(h===lead)selected=trial;
       const a=m.canEstimate(trial.stats)&&available(trial);
       if(a)result.textContent=pct(a.probability);
     }catch{/* Keep unsupported horizons unavailable. */}
     b.append(result);
   }
   return selected;
 }
 function reload(wanted){
   const key=++revision;
   issues.replaceChildren();$('save').disabled=true;report=null;
   s=series.get(stations.value);cut=s.confirmed?newest():book.asOf;
   $('current').setAttribute('aria-pressed',!archive);
   $('archive').setAttribute('aria-pressed',archive);
   $('archiveDate').hidden=!archive;$('leadControl').hidden=!archive&&!!s.lakeId;
   $('controls').dataset.mode=archive?'archive':s.lakeId?'lake':'station';
   $('ocean').hidden=!archive||!s.species;
   $('samplingPoint').hidden=true;
   if(s.local){
     $('archiveDate').hidden=$('leadControl').hidden=true;
     const group=sitesOf(s);
     $('controls').dataset.mode=group.length>1?'local':'lake';
     $('samplingPoint').hidden=group.length<2;
     $('localStation').replaceChildren(...group.map(r=>new Option(r.location,r.id)));
     $('localStation').value=s.id;
     displayLocal(s);return;
   }
   const selected=leadOptions();
   if(!archive&&s.lakeId){lakeForecast(key);return}
   try{
     const trial=ocean[s.id];

     $('includeOcean').disabled=!trial;
     grid=archive&&$('includeOcean').checked?trial:null;
     $('oceanNote').textContent='Separate historical test using the nearest wet HYCOM grid point, December 2018 to August 2024. The main estimate uses a longer local record.';
     if(!trial&&s.species)$('oceanNote').textContent='The independent current archive is unavailable.';
     if(grid){
       try{
         run=m.run(s,names,lead,cut,grid);
         $('oceanNote').textContent='HYCOM replay · Friday surface temperature and eastward and northward flow, '+grid.km+' km from this station. The comparisons below use identical test weeks.';
       }catch(e){
         $('includeOcean').checked=false;
         grid=null;$('oceanNote').textContent=e.message+' Showing the main model.';
       }
     }
     if(!grid)run=selected||m.run(s,names,lead,cut);
     const z=run.stats;
     if(!archive){
       if(!available(run)){unavailable('No sample available from the last 21 days.');return}
       if(!m.canEstimate(z)){unavailable('The local model has insufficient validation for this week.');return}
       issues.append(new Option(when(cut),cut));draw();return;
     }
     for(const date of [...run.dates].reverse())issues.append(new Option(when(date),date));
     if(!wanted)wanted=starting[s.id];
     if([...issues.options].some(o=>o.value===wanted))issues.value=wanted;
     else if(wanted&&issues.options.length){
       // Keep the nearest available issue when a different start day loses its matching sample.
       const t=Date.parse(wanted);
       if(Number.isFinite(t))issues.value=[...issues.options].sort((a,b)=>Math.abs(Date.parse(a.value)-t)-Math.abs(Date.parse(b.value)-t))[0].value;
     }
     draw();
   }catch(e){view.textContent=e.message}
 }
 for(const b of document.querySelectorAll('[data-lead]'))b.onclick=()=>{lead=+b.dataset.lead;reload(issues.value)};
 $('archive').onclick=()=>{if(!archive)changeMode(true)};
 $('current').onclick=()=>{if(archive)changeMode(false)};
 function shareLocation(){
   const url=new URL(location.href);
   for(const key of ['site','lead','archive','ocean','issue','upload'])url.searchParams.delete(key);
   url.searchParams.set('site',stations.value);
   if(archive)url.searchParams.set('archive','1');
   try{history.replaceState(null,'',url)}catch{/* Local file browsers may disallow URL changes. */}
 }
 $('localStation').onchange=()=>{const id=$('localStation').value;stationsMenu(id);stations.value=id;reload();shareLocation()};
 stations.onchange=()=>{$('includeOcean').checked=false;reload();shareLocation()};issues.onchange=draw;
 $('includeOcean').onchange=()=>reload(issues.value);
 $('save').onclick=()=>{if(report)download(JSON.stringify(report,null,2),'assessment-'+s.id+'-'+(report.issued?report.issued:issues.value+'-'+lead+'d')+'.json','application/json')};
 $('print').onclick=()=>window.print();
 $('upload').onclick=()=>{$('custom').open=!$('custom').open;if($('custom').open)$('stationName').focus()};
 $('template').onclick=()=>download(['date','available','bloom',...Object.keys(m.features),...Object.keys(names),'other'].join(',')+'\n','station.csv','text/csv');
 $('formats').innerHTML=table(['Column','Reading','Units'],Object.entries(m.features).map(([k,v])=>[k,...v]))+table(['Code','Taxon'],Object.entries(names));
 $('uploadForm').onsubmit=async event=>{
   event.preventDefault();$('feedback').textContent='';
   try{
     const f=$('localFile').files[0];if(!f||f.size>12000000)throw Error('Choose a CSV smaller than 12 MB.');
     const custom=m.fromCSV(await f.text(),names,$('waterType').value,$('stationName').value,$('split').value,$('report').value,newest());
     m.run(custom,names,lead,newest());series.set(custom.id,custom);archive=true;stationsMenu();stations.value=custom.id;$('includeOcean').checked=false;reload();$('custom').open=false;document.body.classList.remove('importing');
   }catch(err){$('feedback').textContent=err.message}
 };
 const requested=params.get('site');
 const initial=series.has(requested)?requested:'kinneret';
 stationsMenu(initial);stations.value=initial;
 $('includeOcean').checked=params.get('ocean')==='1';reload(params.get('issue'));
 if(requested&&!series.has(requested)){
   ++revision;stations.selectedIndex=-1;report=null;$('save').disabled=true;
   $('archiveDate').hidden=$('leadControl').hidden=$('ocean').hidden=true;
   view.innerHTML='<section id="reading" class="empty"><h2>Station unavailable</h2><p>This location has no current estimate. Choose another location above.</p></section>';
 }
 if(params.has('upload')){
   $('custom').open=true;document.body.classList.add('importing');
   $('custom').addEventListener('toggle',()=>{if(!$('custom').open)document.body.classList.remove('importing')});
 }
})().catch(e=>{document.getElementById('view').textContent=e.message});
