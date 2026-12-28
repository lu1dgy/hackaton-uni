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
 const file=async path=>{
   if(window.atlasFiles?.[path])return window.atlasFiles[path];
   const r=await fetch(path);if(!r.ok)throw Error('Station data unavailable.'); return r.json();
 };
 const download=(content,name,type)=>{
   const href=URL.createObjectURL(new Blob([content],{type})),a=document.createElement('a');
   a.href=href;a.download='AlgaDoc-'+name;a.click();setTimeout(()=>URL.revokeObjectURL(href),5000);
 };
 const params=new URLSearchParams(location.search);
 const [book,taxa,ocean]=await Promise.all([file('assets/AlgaDoc-bloom.json'),file('assets/AlgaDoc-taxa.json'),file('assets/AlgaDoc-bloom-sea.json').catch(()=>({}))]);
 const names=Object.fromEntries(Object.entries(taxa).map(([k,v])=>[k,v.name]));
 if(Object.entries(book.names).some(([k,v])=>names[k]!==v))throw Error('Station archive and taxon catalogue differ. Refresh both files.');
 const series=new Map(book.stations.map(s=>[s.id,s]));
 const medium={sea:'Sea',lake:'Lake',river:'River'};
 const starting={kinneret:'2012-03-26',hamp10:'2012-08-06',hamp13:'2007-07-16',freeport:'2023-03-13'};
 const stations=$('station'),issues=$('issue'),view=$('view');
 let lead=[7,14,30].includes(+params.get('lead'))?+params.get('lead'):14;
 let s,run,cut,report,grid,revealed=false;
 const label=k=>k==='other'?'Other taxa':names[k];
 const newest=()=>new Date().toISOString().slice(0,10);
 const digits=x=>Number.isFinite(x)?x.toFixed(3):'—';
 const fine=x=>Number.isFinite(x)?x.toFixed(6):'—';
 function stationsMenu(){
   stations.replaceChildren();
   for(const k of ['sea','river','lake']){
     const g=document.createElement('optgroup');g.label=medium[k];
     for(const r of series.values())if(r.medium===k)g.append(new Option(r.name+' · '+r.area,r.id));
     stations.append(g);
   }
 }
 function feature(key){
   return m.features[key]||({age:['Sample age','days'],level:['Previous reading',''],seasonSin:['Season (sine)',''],seasonCos:['Season (cosine)','']})[key]||[label(key.slice(6)),'share'];
 }
 function profile(code){
   const t=taxa[code],has=run.codes.includes(code)||s.species===code;
   const measures=Object.entries(t.size||{}).map(([k,[lo,hi,,src]])=>{
     const span=lo==null||hi==null?'Range unavailable':num(lo)+'–'+num(hi)+' µm';
     return [esc(k.replaceAll('_',' ')),span,t.sources?.[src]?link(t.sources[src],src):'—'];
   });
   $('profile').innerHTML='<i>'+esc(t.name)+'</i> · '+esc(t.group)+
     '<p class="'+(has?'':'amber')+'">'+(has?'Measured in this station series.':'No species-specific measurements in this series. Local presence is unknown.')+'</p>'+
     '<p>'+esc(t.shape)+'</p>'+(measures.length?table(['Dimension','Reference range','Source'],measures):'<p>No reference dimensions available.</p>')+
     '<p>Reference dimensions vary by life stage. Colony size, aggregates and site conditions can change filter behaviour.</p>';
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
   let reading='',methods='',coverage='',first=s.species||codes[0];
   if(a){
     const mix=a.composition,ranking=mix?list(mix.values):[];
     first=ranking.find(r=>r.k!=='other')?.k||first;
     const validation=obs?'<div class="kicker amber">Lab or sensor record</div><p>Check the first measurement in the target week.</p><button id="show">Reveal sample</button>':
       '<div class="kicker amber">Awaiting a sample</div>'+guide;
     const actual=obs&&revealed?'<div class="kicker amber">'+when(obs.date)+' · '+(obs.high?'High':'Below or at limit')+'</div>'+
       '<p><b>'+(s.confirmed?(obs.high?'Confirmed bloom':'No bloom'):num(obs.value)+' '+s.unit)+'</b></p>'+
       (obs.shares?cards(obs.shares):'<p>Species shares unavailable.</p>'):validation;
     const composition=mix?'<div class="kicker">'+(s.confirmed?'If a bloom occurs':'If high')+' · '+basis+'</div>'+cards(mix.values):
       '<div class="kicker">Species coverage</div>'+(s.species?'<p class="name">'+esc(names[s.species])+'</p><p>Single-species monitoring. Community shares are unknown.</p>':'<p>No composition estimate.</p><p class="detail">Local counts or biomass by taxon are needed for enough high samples.</p>');
     reading='<section id="reading"><div class="head"><h2>'+esc(s.name)+'</h2><span>'+(grid?'HYCOM replay':obs?'Historical replay':'Research estimate')+' · '+when(a.issue)+' · +'+lead+' days</span></div><div class="grid">'+
       '<div class="cell"><div class="kicker">'+kind+'</div><strong class="value">'+esc(pct(a.probability))+'</strong><p>'+when(a.start,false)+' – '+when(a.end)+'</p><p class="detail">Season alone '+esc(pct(a.season))+'</p></div>'+
       '<div class="cell">'+composition+'</div><div class="cell observed">'+actual+'</div></div></section>';
     const reasons=a.factors.filter(f=>f.value!==null&&Math.abs(f.contribution)>.005).sort((x,y)=>Math.abs(y.contribution)-Math.abs(x.contribution));
     const signal=key=>key==='level'?num(a.signal)+' '+s.unit:key==='age'?(m.day(a.issue)-m.day(a.sample))+' days':null;
     const field=f=>signal(f.key)??(f.value==null?'Missing':f.key.startsWith('share_')?esc(pct(f.value)):num(f.value,3)+' '+feature(f.key)[1]);
     const effect=f=>f.contribution===null?'Context only':f.value==null?'Mean input':(f.contribution>0?'+':'')+digits(f.contribution);
     const why=reasons.slice(0,3).map(f=>esc(feature(f.key)[0])+' '+(f.contribution>0?'↑':'↓')).join(' · ');
     reading+='<div id="readout"><p><b>'+esc(s.area)+' · '+esc(s.description)+'</b></p><p>'+threshold+' '+describe+' The target is the first measured sample in this week.</p>'+
       '<p class="detail">Last input on '+when(a.sample)+' · '+(s.confirmed?(a.signal?'Bloom':'No bloom'):num(a.signal)+' '+s.unit)+'. '+(a.signal>run.threshold?'The previous reading was already high. ':'The previous reading was at or below the limit. ')+(obs&&revealed?'<button class="text" id="toggle">Hide sample</button>':'')+'</p></div>'+
       '<div class="block"><div><h3>Why this estimate</h3><p><b>'+why+'</b></p><p>Arrows show the strongest effects relative to average inputs in the training period. They describe associations only.</p></div>'+
       '<div><h3>At the treatment plant</h3>'+guide+'<p>Filter blockage and service intervals need independent checks at the plant.</p></div></div>';
     methods=detail('Inputs and data gaps',(grid?'<p>Offshore inputs on '+when(a.gridDate)+' at 12 UTC · '+link(grid.url,grid.source)+' · grid centre '+grid.coords.join(', ')+' · '+grid.km+' km from the station. The analysis is assumed available after three days. Surface flow may differ from intake flow.</p>':'')+table(['Factor','Last reading','Training weeks','Effect'],a.factors.map(f=>[esc(feature(f.key)[0]),field(f),num(f.n,0),effect(f)]))+
       '<p>Effects are additive changes in log odds from the fitted model. The previous reading enters on a log scale. Missing values use the training mean. Context-only readings had too little training history or variation.</p>'+
       '<p>Unavailable channels at this station include '+Object.keys(m.features).filter(k=>!s.columns.includes(k)&&!grid?.columns.includes(k)).map(k=>m.features[k][0].toLowerCase()).join(', ')||'none'+'.</p>');
     if(mix){
       const seen=obs?.shares&&revealed;
       coverage=detail('All measured taxa and shares',table(['Taxon','If high',...(seen?['Sample']:[])],ranking.map(({k,v})=>[esc(k==='other'?'Other taxa':k+' · '+label(k)),esc(pct(v)),...(seen?[esc(pct(obs.shares[codes.indexOf(k)]))]:[])]))+
         '<p>Conditional shares average the 12 most similar earlier high samples, using only information available at each issue date. Shares indicate the expected composition if high, distinct from the probability of a high reading. Displayed values are rounded.</p><p class="detail">Earlier target samples · '+mix.dates.join(', ')+'</p>');
     }
     report={product:'AlgaDoc',asOf:cut,station:{...s,rows:undefined},ocean:grid?{...grid,rows:undefined}:undefined,lead,threshold:run.threshold,scope:describe,codes,
       names:Object.fromEntries(codes.map(k=>[k,label(k)])),estimate:{...a,observed:revealed?a.observed:null},heldOut:z,archiveWarning:missing,units:m.features};
     $('save').disabled=false;
   }
   const comparison=grid?'<p><b>Matched weeks only</b> · The same samples were used in all three tests.</p>'+table(['Local model','Brier score'],[['Without grid data',fine(z.localOnly)],['With temperature',fine(z.withTemperature)],['With temperature and currents',fine(z.brier)]])+'<p>Adding currents '+(z.brier<z.withTemperature?'reduced':'did not reduce')+' the error in this archive. Sparse blooms limit this comparison.</p>':'';
   const calibration=a&&a.band.n?'<p>For all test estimates in the '+a.band.min+'–'+a.band.max+'% range, '+a.band.positive+' of '+a.band.n+' samples were high. '+(a.band.n<10?'Very few weeks fall in this range. ':'')+'This check uses the full test period.</p>':'';
   const transitions=detail('New high readings and continuing highs',table(['Previous sample','High outcomes','Brier','Season'],[['At or below limit',z.afterLow],['High',z.afterHigh]].map(([k,v])=>[k,v.positives+' / '+v.n,digits(v.brier),digits(v.season)]))+
     '<p>The first row checks the chance of a new high after a lower observation. The second checks a high after an earlier high. Sampling gaps prevent exact dating of an onset or proof that the signal stayed high throughout.</p>');
   const check='<div class="block"><div><h3>How reliable was the signal?</h3><p><b>'+z.positives+' high readings in '+z.test+' test weeks.</b> '+z.missing+' weeks lacked matched evidence. Training used '+z.train+' weeks before '+when(s.test)+'.</p>'+
     table(['Probability error','Brier score'],[['AlgaDoc',digits(z.brier)],['Season alone',digits(z.season)],['Repeat last status',digits(z.persistence)]])+
     '<p>Lower scores mean smaller probability errors. '+(!gated?'Evidence is limited or the seasonal score was as good or better. ':'')+'Archival tests cannot establish performance at a new intake.</p>'+calibration+comparison+'</div>'+
     '<div><h3>How reliable was the ranking?</h3>'+(q?'<p><b>'+q.matches+' of '+q.n+' leading categories matched</b> in high test samples.'+(codes.includes('other')?' This includes the combined remainder. Among the '+q.namedTotal+' samples led by a named taxon, '+q.namedMatches+' leaders matched.':'')+'</p><p>Average share error was '+esc(pct(q.error))+', compared with '+esc(pct(q.reference))+' for the mean of all '+q.train+' high training samples. This error is half the sum of absolute share differences.</p>':
     '<p>No verified ranking for this station and forecast window.</p>')+
     '<p>'+esc(s.notes)+'</p></div></div>';
   const siteInfo='<p class="detail">'+source+extra+(grid?' · '+link(grid.url,'HYCOM GOFS 3.1'):'')+' · '+num(s.rows.length)+' records · '+when(s.rows[0][0])+' – '+when(s.rows.at(-1)[0])+'</p>';
   view.innerHTML=reading+(!a?'<h2>No matched weeks</h2>':'')+siteInfo+(missing?'<p class="amber">As of '+when(cut)+' · '+missing+' '+(a?'Showing a historical replay.':'')+'</p>':'')+check+transitions+coverage+methods+
     detail('Taxon reference · '+Object.keys(names).length+' entries','<p>Reference traits apply to the organism. Each station has its own record of occurrence.</p><label>Taxon<select id="taxon"></select></label><div id="profile"></div>')+
     (s.id==='kinneret'?detail('Station A data credits','<p>AlgaDoc joined and aggregated daily GEISHA records provided by the Forest Ecosystem Monitoring Cooperative under '+link('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')+'. Taxon zeroes include absences filled by the data providers.</p><p>'+link(s.url,'Zohary et al. (2014), biomass')+' · '+link(s.url.replace('phytoplankton-data','raw-sonde-data'),'Imberger and Marti (2014), temperature')+' · '+link(s.url.replace('phytoplankton-data','raw-nutrient-data'),'Beei-Shlevin et al. (2021), chemistry')+' · '+link(s.url.replace('phytoplankton-data','daily-weather-data'),'Ziv et al. (2014), weather')+'</p>'):'')+
     detail('How the forecast works','<p>For each issue, AlgaDoc uses the latest available sample within 21 days. '+(s.confirmed?'Release dates come from your file.':'A two-day reporting delay is assumed. Actual laboratory and weather publication times may differ.')+' The station model is a regularized logistic regression. The seasonal comparison uses only the time of year. Weekly tests start on Mondays after the training period. Missing outcomes stay unscored.</p><p>The archive snapshot is dated '+when(cut)+'. A new research estimate requires at least 30 matched test weeks, at least five events in each class and a lower Brier score than season alone. These screening criteria do not establish reliability. The result is for planning local sampling. It cannot establish toxicity or water safety.</p>')+
     '<p class="detail">Explore a replay · <a href="?site=kinneret&issue=2012-03-26&lead=14">Lake Kinneret</a> · <a href="?site=hamp10&issue=2012-08-06&lead=14">Sainte-Flavie</a> · <a href="?site=freeport&issue=2023-03-13&lead=14">Sacramento River</a> · <a href="?site=boca&lead=14">Boca Grande Pier</a></p>';
   for(const id of ['show','toggle'])if($(id))$(id).onclick=()=>{revealed=!revealed;render()};
   for(const [k,v] of Object.entries(names))$('taxon').append(new Option(k+' · '+v,k));
   $('taxon').value=first||Object.keys(names)[0];$('taxon').onchange=()=>profile($('taxon').value);profile($('taxon').value);
 }
 function reload(wanted){
   issues.replaceChildren();$('save').disabled=true;report=null;
   s=series.get(stations.value);cut=s.confirmed?newest():book.asOf;
   for(const b of document.querySelectorAll('[data-lead]'))b.setAttribute('aria-pressed',+b.dataset.lead===lead);
   try{
     const trial=ocean[s.id];
     $('ocean').hidden=!s.species;
     $('includeOcean').disabled=!trial;
     grid=$('includeOcean').checked?trial:null;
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
     if(!grid)run=m.run(s,names,lead,cut);
     const z=run.stats;
     if(run.predict(cut)&&m.canEstimate(z))issues.append(new Option('Estimate · '+when(cut),cut));
     for(const date of [...run.dates].reverse())issues.append(new Option('Replay · '+when(date),date));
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
 stations.onchange=()=>{$('includeOcean').checked=false;reload()};issues.onchange=draw;
 $('includeOcean').onchange=()=>reload(issues.value);
 $('save').onclick=()=>{if(report)download(JSON.stringify(report,null,2),'assessment-'+s.id+'-'+issues.value+'-'+lead+'d.json','application/json')};
 $('print').onclick=()=>window.print();
 $('upload').onclick=()=>{$('custom').open=!$('custom').open;if($('custom').open)$('stationName').focus()};
 $('template').onclick=()=>download(['date','available','bloom',...Object.keys(m.features),...Object.keys(names),'other'].join(',')+'\n','station.csv','text/csv');
 $('formats').innerHTML=table(['Column','Reading','Units'],Object.entries(m.features).map(([k,v])=>[k,...v]))+table(['Code','Taxon'],Object.entries(names));
 $('uploadForm').onsubmit=async event=>{
   event.preventDefault();$('feedback').textContent='';
   try{
     const f=$('localFile').files[0];if(!f||f.size>12000000)throw Error('Choose a CSV smaller than 12 MB.');
     const custom=m.fromCSV(await f.text(),names,$('waterType').value,$('stationName').value,$('split').value,$('report').value,newest());
     m.run(custom,names,lead,newest());series.set(custom.id,custom);stationsMenu();stations.value=custom.id;$('includeOcean').checked=false;reload();$('custom').open=false;document.body.classList.remove('importing');
   }catch(err){$('feedback').textContent=err.message}
 };
 stationsMenu();stations.value=series.has(params.get('site'))?params.get('site'):'kinneret';
 $('includeOcean').checked=params.get('ocean')==='1';reload(params.get('issue'));
 if(params.has('upload')){
   $('custom').open=true;document.body.classList.add('importing');
   $('custom').addEventListener('toggle',()=>{if(!$('custom').open)document.body.classList.remove('importing')});
 }
})().catch(e=>{document.getElementById('view').textContent=e.message});
