'use strict';
(()=>{
 const $=id=>document.getElementById(id);
 const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const link=(url,label)=>/^https:\/\//.test(url||'')?'<a target="_blank" rel="noreferrer noopener" href="'+escape(url)+'">'+escape(label)+' ↗</a>':escape(label);
 const load=async name=>{
   const path='assets/AlgaDoc-'+name+'.json';
   if(window.atlasFiles?.[path])return window.atlasFiles[path];
   const r=await fetch(path);
   if(!r.ok)throw Error('Unavailable');
   return await r.json();
 };
 const set=(id,text)=>{$(id).textContent=text};
 const html=(id,text)=>{$(id).innerHTML=text};
 const option=(v,t)=>'<option value="'+escape(v)+'">'+escape(t)+'</option>';
 const fmt=(x,n=2)=>Number(x).toLocaleString('en',{maximumFractionDigits:n});
 const pct=x=>x==null?'—':fmt(x*100,1)+'%';
 const minute=60000;
 const duration=m=>[Math.floor(m/60)?Math.floor(m/60)+' h':'',m%60?m%60+' min':''].filter(Boolean).join(' ')||'0 min';
 const pad=n=>String(n).padStart(2,'0');
 const local=when=>{
   const d=new Date(when);
   return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())+'T'+pad(d.getHours())+':'+pad(d.getMinutes());
 };
 const stamp=ms=>local(ms).replace('T',' ');
 function readTime(id){
   const val=$(id).value;
   const ms=new Date(val).getTime();
   return val&&Number.isFinite(ms)&&local(ms)===val?ms:NaN;
 }
 const plan=document.querySelector('.plan');
 let example,archive,site,atlas;
 const params=new URLSearchParams(location.search);
 const lake=params.get('lake');
 function fromCard(row,issued){
   if(!params.has('card'))return null;
   try{
     const card=JSON.parse(sessionStorage.getItem('AlgaDoc.weekly'));
     const age=Date.now()-card.time;
     if(card.id!==lake||!Number.isSafeInteger(card.time)||String(card.time)!==params.get('card')||
        age<0||age>10*minute||card.issued!==new Date().toISOString().slice(0,10)||card.issued<issued||
        !Array.isArray(card.windows)||card.windows.length!==2)return null;
     const projected=row.slice();
     for(const [j,w] of card.windows.entries()){
       if(w.lead!==[14,30][j]||!['ok','no_history','sparse_season','insufficient_reference'].includes(w.status))return null;
       if(w.status==='ok'){
         if(!Number.isFinite(w.probability)||w.probability<0||w.probability>1||!Number.isFinite(w.p80)||w.p80<=0||
           !['season','olci','power','atmosphere','recent','glcd','aqua'].includes(w.mode)||
           !['Lakes_cci','GLCD250-MOD'].includes(w.product))return null;
         if(w.input_date!=null&&(!/^\d{4}-\d{2}-\d{2}$/.test(w.input_date)||w.input_date>card.issued))return null;
       }
       projected[7+j]=w.probability;
       projected[9+j]=w.status;
       projected[12+2*j]=w.mode;
       projected[13+2*j]=w.input_date;
       projected[16+j]=w.product;
       projected[j===0?6:18]=w.p80;
     }
     return {row:projected,issued:card.issued,card:true};
   }catch{return null}
 }
 function atlasSelection(){
   if(!atlas)return;
   set('archiveNote','HydroLAKES '+lake+' · '+(atlas.row[1]||'Location on file'));
   set('siteName',atlas.title);
   const map=location.protocol==='file:'?(window.AlgaDocAtlasFile||'AlgaDoc.html'):'./';
   let note='<p><a href="'+map+'#outlook/'+lake+'">Return to this water body ↗</a></p>';
   const row=atlas.row;
   if(params.has('card')&&!atlas.card)note+='<p class="lag">The open card could not be restored. This saved forecast may differ from your last refresh.</p>';
   note+='<p>'+(atlas.card?'From your atlas card · issued ':'Atlas snapshot issued ')+escape(atlas.issued)+'. Each probability refers to a week of elevated chlorophyll a across the lake.</p>';
   if(atlas.issued<new Date().toISOString().slice(0,10))note+='<p class="lag">This snapshot predates today. Check the atlas for an updated forecast.</p>';
   for(const [j,lead] of [14,30].entries()){
     const p=row[7+j],mode=row[12+2*j],observed=escape(row[13+2*j]);
     if(row[9+j]!=='ok'||!Number.isFinite(p)){
       note+='<p>No '+lead+'-day chlorophyll estimate in this snapshot.</p>';
       continue;
     }
     const start=new Date(Date.parse(atlas.issued+'T00:00:00Z')+lead*86400000).toISOString().slice(0,10);
     const source=mode==='olci'?'Sentinel-3 observation '+observed+'.':
       ['power','atmosphere'].includes(mode)?'Seasonal history and NASA POWER weather through '+observed+'. No recent water reading entered this estimate.':
       mode==='season'?'Seasonal estimate.':({recent:'Lakes_cci',glcd:'GLCD',aqua:'Aqua'}[mode]||'Water observation')+(observed?' · '+observed:'')+'.';
     const value=p<.01?'&lt;1%':p>.99?'&gt;99%':pct(p);
     const threshold=j?(row[18]??row[6]):row[6];
     note+='<p><b>+'+lead+' days · '+value+'</b> for the week starting '+start+'<br>'+escape(row[16+j])+
       (Number.isFinite(threshold)?' · weekly median above '+fmt(threshold,2)+' mg/m³':'')+' · '+source+
       (p===0&&mode==='season'?' No exceedance in the seasonal sample. Risk remains possible.':'')+
       (p===1&&mode==='season'?' Every seasonal sample exceeded the threshold. The outcome is still uncertain.':'')+'</p>';
   }
   note+='<p>No local intake result is linked. A lake estimate cannot establish a bloom or present conditions at your intake.</p>';
   html('summary',note+'<p>Use the site procedure to plan a local check. The schedule above is independent of the probability.</p>');
 }
 function drill(hours){
   example=hours;
   $('irrigation').value=local(Date.now()+hours*60*minute);
   $('turn').value='120';
   renderClock();
 }
 function renderClock(){
   const now=Math.floor(Date.now()/minute)*minute;
   const due=readTime('irrigation');
   const turn=$('turn').valueAsNumber;
   const left=(due-now)/minute;
   const valid=left>0&&Number.isSafeInteger(turn)&&turn>0&&Number.isFinite(new Date(now+turn*minute).getTime());
   $('normal').setAttribute('aria-pressed',String(example===6));
   $('short').setAttribute('aria-pressed',String(example===1));
   set('planKind',(example?'Example schedule':'Your schedule')+' · '+stamp(now));
   $('axis').hidden=!valid;
   plan.classList.toggle('late',!valid||left<=turn);
   if(!valid){
     set('margin','Check the schedule');
     set('buffer','Enter a future irrigation time and a positive whole number of minutes.');
     set('next','');return;
   }
   const buffer=left-turn;
   set('margin',buffer<0?duration(-buffer)+' short':buffer===0?'No margin':duration(buffer)+' to spare');
   set('buffer','Start now for a result by '+stamp(now+turn*minute)+'.');
   set('now','Now · '+local(now).slice(-5));
   set('end','Irrigation · '+stamp(due));
   $('work').style.width=$('finish').style.left=Math.min(100,100*turn/left)+'%';
   set('next',buffer<0?
     'The planned check would finish after irrigation starts. Contact the duty operator now to review timing under the site procedure.':
     'Latest start for the full check is '+stamp(due-turn*minute)+'. '+(buffer?'Confirm that sampling and review can finish in the time shown.':'Any delay would put the review past the irrigation start.'));
 }
 $('zone').textContent=Intl.DateTimeFormat().resolvedOptions().timeZone||'local time';
 for(const id of ['turn','irrigation'])$(id).oninput=()=>{example=0;renderClock()};
 $('normal').onclick=()=>drill(6);
 $('short').onclick=()=>drill(1);
 $('print').onclick=()=>{renderClock();window.print()};
 drill(6);
 setInterval(renderClock,30000);
 const readings=['earlierDate','earlierResult','laterDate','laterResult','siteLimit'];
 function compare(){
   const t=readTime('earlierDate'),u=readTime('laterDate');
   const [a,b,limit]=['earlierResult','laterResult','siteLimit'].map(id=>$(id).valueAsNumber);
   const reset=status=>{set('chlState',status);$('chlState').classList.remove('crossing')};
   reset('No intake comparison');
   if(!readings.some(id=>$(id).value)){set('change','');return}
   if(!(t<u&&u<=Date.now()&&[a,b,limit].every(Number.isFinite)&&Math.min(a,b)>=0&&limit>0)){
     set('change','Use two non-negative results in chronological order, no future dates and a positive local review level.');return;
   }
   const difference=b-a;
   const rate=difference*86400000/(u-t);
   const sign=difference>0?'+':'';
   const state=b>limit?(a<=limit?'Crossed local level':'Above local level'):'At or below local level';
   $('chlState').classList.toggle('crossing',b>limit);
   set('chlState',state+' · '+stamp(u));
   set('change',state+'. '+sign+fmt(difference,4)+' µg/L over '+duration((u-t)/minute)+
     ' ('+sign+fmt(rate,4)+' µg/L per day). Two entered readings show a change between samples. They do not establish the time it began or predict the next reading.');
 }
 for(const id of readings)$(id).oninput=compare;
 $('clear').onclick=()=>{readings.forEach(id=>{$(id).value=''});compare()};
 const result=v=>escape(v.display??((v.qualifier==='='?'':v.qualifier||'')+v.value));
 const delay=r=>r.reported_date?(Date.parse(r.reported_date)-Date.parse(r.date))/86400000:null;
 function delaySummary(){
   const all=archive.reservoirs.flatMap(r=>r.samples);
   const known=all.map(delay).filter(Number.isFinite).sort((a,b)=>a-b);
   if(!known.length)return '';
   const median=(known[Math.floor(known.length/2)]+known[Math.floor((known.length-1)/2)])/2;
   return '<p class="lag"><strong>'+fmt(median)+' days</strong> median from sample to report date across '+known.length+' of '+all.length+' reports for '+archive.reservoirs.length+' reservoirs. Time of receipt is unknown.</p>';
 }
 const quality=v=>v.outside_accreditation?' · Outside accreditation scope':'';
 function sample(){
   const item=site.samples[Number($('sample').value)];
   if(!item)return;
   const rows=Object.entries(item.results).map(([k,v])=>{
     const m=archive.metrics[k];
     return '<tr><td>'+escape(m.label)+'</td><td>'+result(v)+' '+escape(m.unit||'')+'</td></tr><tr><td colspan="2"><small>'+escape(v.method||'Method unavailable')+quality(v)+'</small></td></tr>';
   });
   html('testValues','<p>'+link(item.source_url+(item.source_page?'#page='+Number(item.source_page):''),'Source report')+' · '+escape(item.sampling_method||'Sampling method unavailable')+(item.reported_date?' · Reported '+escape(item.reported_date)+' ('+delay(item)+' days after sampling)':' · Report date unknown')+'</p>'+
     '<table><thead><tr><th>Analyte</th><th>Lab result</th></tr></thead><tbody>'+rows.join('')+'</tbody></table>');
 }
 function siteChange(){
   $('clear').click();
   document.querySelectorAll('.checks input').forEach(e=>e.checked=false);
   site=archive?.reservoirs.find(s=>s.id===$('reservoir').value);
   $('own').hidden=!!site;
   $('samples').open=false;
   $('samples').hidden=true;
   $('manual').open=!site;
   html('recent','');html('testValues','');html('sample','');
   if(atlas&&$('reservoir').value==='atlas'){
     $('own').hidden=true;
     atlasSelection();
     return;
   }
   if(!site){
     set('archiveNote',archive?'Independent of the Israel report archive.':'Reports unavailable. Manual planning is available.');
     set('siteName',$('own').value.trim()||'Your site');
     set('summary','No reports are linked here. Compare your local intake readings or use the checklist to plan a sample.');
     return;
   }
   set('archiveNote','Maagrey Asher · Israel · '+archive.reservoirs.length+' treated-effluent reservoirs');
   set('siteName',site.name);
   const rows=site.samples;
   const source=link(archive.source_url,'Report archive')+' · '+link(site.source_url,'Reservoir');
   if(!rows.length){
     html('summary','No verified sample in this release. '+source);return;
   }
   html('summary','<p>'+fmt(rows.length)+' sample '+(rows.length===1?'report':'reports')+' · Latest sample '+escape(site.latest_date)+' · '+source+'</p>'+
     delaySummary()+'<p class="muted">Archived lab results. Check each date. Intake conditions may differ.</p>');
   const preferred=['total_p','nitrate_n','ammonium_n','turbidity','tss','ph','conductivity','cod','bod5','kjeldahl_n'];
   const codes=[...new Set([...preferred,...Object.keys(site.latest)])].filter(k=>site.latest[k]).slice(0,4);
   const values=codes.map(k=>{
     const v=site.latest[k],m=archive.metrics[k];
     return '<div class="tile"><small>'+escape(m.label)+'</small><strong>'+result(v)+' <em>'+escape(m.unit||'')+'</em></strong><small>'+
       link(v.source_url,v.date)+quality(v)+'</small></div>';
   });
   html('recent','<div class="tiles">'+values.join('')+'</div>');
   const ordered=rows.map((r,i)=>[i,r]).sort((a,b)=>b[1].date.localeCompare(a[1].date));
   $('samples').hidden=false;
   html('sample',ordered.map(([i,r],index)=>option(i,r.date+' · Report '+(index+1)+' · '+Object.keys(r.results).length+' results')).join(''));
   sample();
 }
 $('sample').onchange=sample;
 $('reservoir').onchange=siteChange;
 $('own').oninput=()=>set('siteName',$('own').value.trim()||'Your site');
 const siteReady=load('irrigation').then(async data=>{
   if(!Array.isArray(data.reservoirs)||!data.reservoirs.length)throw Error('No records');
   archive=data;
   html('reservoir',data.reservoirs.map(r=>option(r.id,r.name)).join('')+option('other','Other reservoir · enter a site'));
   if(lake&&/^\d{1,7}$/.test(lake)){
     const book=await load('outlook');
     const row=book.catalogue[lake];
     if(row){
       atlas={row,title:row[0]||'Lake '+lake,issued:book.issued,...fromCard(row,book.issued)};
       $('reservoir').insertAdjacentHTML('afterbegin',option('atlas',atlas.title+' · World atlas'));
     }
   }
   const id=params.has('lake')?(atlas?'atlas':'other'):params.get('site')||'afek';
   $('reservoir').value=[...$('reservoir').options].some(o=>o.value===id)?id:'other';
   siteChange();
 }).catch(()=>{archive=null;$('reservoir').value='other';siteChange()});
 const grid=(headers,rows)=>'<table><thead><tr>'+headers.map(v=>'<th scope="col">'+escape(v)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+escape(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
 const outcomes={chlorophyll:'Site chlorophyll review level exceeded',bloom:'Bloom confirmed by local assessment',toxin:'Toxin detected in assay',blockage:'Blockage confirmed in filter log'};
 html('pilotEvidence',Object.entries(outcomes).map(([k,name])=>'<label>'+name+'<select id="evidence-'+k+'">'+option('unknown','Unknown / untested')+option('yes','Yes')+option('no','No')+'</select></label>').join(''));
 const shifts=[];
 const shiftInputs=['actualStart','received','routineSeen','reviewDone'];
 function resetShift(){
   $('requestState').value='unknown';
   $('received').disabled=true;
   $('intakeCode').value='';
   for(const key of [...shiftInputs,'filterTime',...fields])$(key).value='';
   for(const key in outcomes)$('evidence-'+key).value='unknown';
 }
 $('reservoir').addEventListener('change',resetShift);
 $('own').addEventListener('change',resetShift);
 $('requestState').onchange=()=>{
   $('received').disabled=$('requestState').value!=='received';
   if($('received').disabled)$('received').value='';
 };
 const minutesApart=(a,b)=>a&&b?Math.round((Date.parse(a)-Date.parse(b))/minute):null;
 const fields=['dropKpa','flowRate','washWater','lostMinutes','extraTrips'];
 const normal=v=>v.trim().toLowerCase();
 const identity=(site,intake)=>JSON.stringify([normal(site),normal(intake)]);
 const signature=(site,intake,time)=>JSON.stringify([normal(site),normal(intake),time]);
 function realNumber(x,k){
   if(x==null)return null;
   if(typeof x!=='number'||!Number.isFinite(x)||x<0||x>Number.MAX_SAFE_INTEGER||
      (['lostMinutes','extraTrips'].includes(k)&&!Number.isSafeInteger(x)))throw Error('Use nonnegative readings, with whole numbers for minutes and trips.');
   return x;
 }
 function storedTime(val){
   if(val==null)return null;
   if(typeof val!=='string'||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:00\.000Z$/.test(val)||!Number.isFinite(Date.parse(val))||
       new Date(val).toISOString()!==val||Date.parse(val)>Date.now())throw Error('Use valid completed timestamps in the original export format.');
   return val;
 }
 function shiftRow(row){
   if(!row||typeof row.site!=='string'||typeof row.intake!=='string'||!row.site.trim()||!row.intake.trim()||
       row.site.length>256||row.intake.length>32||!['unknown','none','received'].includes(row.request))throw Error('Invalid site, intake code or request status.');
   const site=row.site.trim(),intake=row.intake.trim(),request=row.request;
   const tests={};
   for(const key of Object.keys(outcomes)){
     const v=row.tests?.[key];
     if(!['unknown','yes','no'].includes(v))throw Error('All four outcomes must have an explicit status.');
     tests[key]=v;
   }
   const t=Object.fromEntries(shiftInputs.map(k=>[k,storedTime(row[k])]));
   if(!t.actualStart||Boolean(t.received)!==(request==='received'))throw Error('Check the irrigation start and request time.');
   if(t.received&&t.reviewDone&&t.reviewDone<t.received)throw Error('Review completion cannot precede the request it answers.');
   if(row.operations!=null&&(typeof row.operations!=='object'||Array.isArray(row.operations)))throw Error('Invalid operating log.');
   const operations={filterTime:storedTime(row.operations?.filterTime)};
   for(const key of fields)operations[key]=realNumber(row.operations?.[key],key);
   if((operations.dropKpa!=null||operations.flowRate!=null)!==Boolean(operations.filterTime))throw Error('Add a measurement time with a pressure or flow reading.');
   return {key:signature(site,intake,t.actualStart),site,intake,request,...t,tests,operations,timing:{
     routine_minus_request_min:minutesApart(t.routineSeen,t.received),
     irrigation_minus_request_min:minutesApart(t.actualStart,t.received),
     irrigation_minus_completion_min:minutesApart(t.actualStart,t.reviewDone)
   }};
 }
 // Use UTC differences on observed shifts only. A request at start has no lead time.
 function pilotMeasures(group){
   const paired=group.map(s=>s.timing.routine_minus_request_min).filter(n=>n!=null).sort((a,b)=>a-b);
   const completed=group.map(s=>s.timing.irrigation_minus_completion_min).filter(n=>n!=null);
   const counts={before:[0,0],late:[0,0],none:[0,0]};
   for(const s of group){
     if(s.request==='unknown'||s.tests.chlorophyll==='unknown')continue;
     const key=s.request==='none'?'none':s.timing.irrigation_minus_request_min>0?'before':'late';
     counts[key][s.tests.chlorophyll==='yes'?0:1]++;
   }
   const [hit,unexpected]=counts.before;
   const eligible=Object.values(counts).flat().reduce((a,b)=>a+b,0);
   const events=hit+counts.none[0]+counts.late[0];
   return {site:group[0].site,intake:group[0].intake,shifts:group.length,
     completion:{known:completed.length,on_time:completed.filter(v=>v>=0).length,unknown:group.length-completed.length},
     comparison:{pairs:paired.length,earlier:paired.filter(t=>t>0).length,tied:paired.filter(t=>t===0).length,
       later:paired.filter(t=>t<0).length,unpaired:group.length-paired.length,
       median_routine_minus_request_min:paired.length?(paired[Math.floor(paired.length/2)]+paired[Math.floor((paired.length-1)/2)])/2:null},
     chlorophyll:{eligible,unknown:group.length-eligible,events,before:hit,before_without_exceedance:unexpected,
       at_or_after:counts.late[0],at_or_after_without_exceedance:counts.late[1],
       no_request:counts.none[0],no_request_without_exceedance:counts.none[1],
       early_precision:hit+unexpected?hit/(hit+unexpected):null,early_recall:events?hit/events:null}};
 }
 function localReport(){
   const id=$('shiftSite').value;
   const group=shifts.filter(s=>identity(s.site,s.intake)===id);
   if(!group.length){set('intakeSummary','');return}
   const {completion,comparison,chlorophyll:c}=pilotMeasures(group);
   const med=comparison.median_routine_minus_request_min;
   const pairedText=med===null?'No paired detection times.':(med===0?'Median difference of zero':fmt(Math.abs(med))+' min '+(med>0?'earlier':'later')+' at the median')+
     ' across '+comparison.pairs+' independent pairs. Requests came earlier in '+comparison.earlier+', tied in '+comparison.tied+' and came later in '+comparison.later+'.';
   const summary=Object.entries(outcomes).map(([k,label])=>[label,...['yes','no','unknown'].map(x=>group.filter(s=>s.tests[k]===x).length)]);
   const totals=[['washWater','Backwash water','m³'],['lostMinutes','Downtime','min'],['extraTrips','Extra trips','trips']].map(([key,label,unit])=>{
     const vals=group.map(s=>s.operations[key]).filter(v=>v!=null);
     return [label,vals.length?fmt(vals.reduce((sum,v)=>sum+v,0),4)+' '+unit:'Unknown',vals.length+' / '+group.length];
   });
   const pressure=group.filter(s=>s.operations.dropKpa!=null);
   html('intakeSummary','<h3>Did the request arrive before routine detection?</h3><p>'+pairedText+' Shifts without a pair · '+comparison.unpaired+'</p>'+
     '<p>'+(completion.known?'Review finished by irrigation in '+completion.on_time+' of '+completion.known+' timed shifts.':'No timed completions.')+
     ' Completion unknown for '+completion.unknown+'.</p>'+
     '<h3>Did the request arrive before irrigation?</h3>'+
     '<p>We matched the request status to a local chlorophyll result on '+c.eligible+' shifts. Missing evidence excluded '+c.unknown+' shifts. A request at the start leaves no time to act.</p>'+
     '<div class="table">'+grid(['Request','Above local level','At or below'],[
       ['Before irrigation',c.before,c.before_without_exceedance],['At or after start',c.at_or_after,c.at_or_after_without_exceedance],
       ['No request',c.no_request,c.no_request_without_exceedance]])+'</div>'+
     '<p>'+(c.early_precision===null?'No early requests with matched results.':pct(c.early_precision)+' of matched early requests had a local exceedance.')+
     ' '+(c.early_recall===null?'No matched exceedances.':pct(c.early_recall)+' of matched exceedances had an early request.')+'</p>'+
     '<div class="table">'+grid(['Local records','Yes','No','Unknown'],summary)+'</div>'+
     '<p>'+pressure.length+' shifts include a dated pressure reading. Totals below cover recorded shifts only. These are observed costs, without an estimate of savings.</p>'+
     '<div class="table">'+grid(['Item','Total','Recorded shifts'],totals)+'</div>');
 }
 $('shiftSite').onchange=localReport;
 function showShifts(){
   $('exportShifts').disabled=$('undoShift').disabled=shifts.length===0;
   $('shiftDetail').hidden=!shifts.length;
   html('shiftSummary','');
   const locations=new Map(shifts.map(s=>[identity(s.site,s.intake),s.site+' · '+s.intake]));
   const previous=$('shiftSite').value;
   html('shiftSite',Array.from(locations,([key,name])=>option(key,name)).join(''));
   if(locations.has(previous))$('shiftSite').value=previous;
   localReport();
   if(!shifts.length)return;
   const rows=shifts.slice(-5).reverse().map(s=>{
     const t=s.timing.routine_minus_request_min,m=s.timing.irrigation_minus_completion_min;
     return [s.site+' · '+s.intake,stamp(Date.parse(s.actualStart)),t==null?'Unknown':t===0?'Same time':duration(Math.abs(t))+(t>0?' earlier':' later'),m==null?'Unknown':m===0?'At start':duration(Math.abs(m))+(m>0?' before':' after')];
   });
   html('shiftSummary','<p><b>'+shifts.length+' shifts in this tab.</b></p><div class="table">'+grid(['Last five entries','Irrigation','Request vs routine','Review vs irrigation'],rows)+'</div>');
 }
 $('addShift').onclick=()=>{
   const fail=t=>set('pilotNote',t);
   const intake=$('intakeCode').value.trim(),request=$('requestState').value;
   const name=$('siteName').textContent.trim();
   if(!name||$('reservoir').value==='other'&&!$('own').value.trim()||!intake)return fail('Enter a site and an intake code for this shift.');
   const times={};
   for(const k of [...shiftInputs,'filterTime']){
     const t=readTime(k);
     if($(k).validity.badInput)return fail('Enter a valid date and time.');
     if(!$(k).value&&k!=='actualStart'&&!(k==='received'&&request==='received'))times[k]=null;
     else if(!Number.isFinite(t)||t>Date.now())return fail('Use completed shift times, including the actual start and the time of any received request.');
     else times[k]=new Date(t).toISOString();
   }
   const operations={filterTime:times.filterTime};
   for(const k of fields){
     if(!$(k).validity.valid)return fail('Check each log value and its units. Use whole numbers for minutes and trips.');
     operations[k]=$(k).value===''?null:$(k).valueAsNumber;
   }
   const tests=Object.fromEntries(Object.keys(outcomes).map(k=>[k,$('evidence-'+k).value]));
   let added;
   try{added=shiftRow({site:name,intake,request,...times,tests,operations})}catch(err){return fail(err.message)}
   if(shifts.some(s=>s.key===added.key))return fail('That shift is already in this tab. Undo the last row if it needs correction.');
   if(shifts.length>=2000)return fail('This tab holds 2,000 shifts. Save your file before starting another batch.');
   shifts.push(added);
   set('pilotNote','Shift added. Review the recorded times below.');
   showShifts();$('shiftSite').value=identity(added.site,added.intake);localReport();resetShift();
 };
 $('restoreShifts').onchange=async e=>{
   const f=e.target.files[0];
   if(!f)return;
   e.target.value='';
   try{
     if(f.size>10000000)throw Error('File exceeds 10 MB.');
     const data=JSON.parse(await f.text());
     if(data?.schema!=='AlgaDoc-pilot/1'||data.timestamps!=='UTC'||!Array.isArray(data.rows)||!data.rows.length||data.rows.length>2000)
       throw Error('Choose an AlgaDoc pilot JSON export containing 1–2,000 shifts.');
     const batch=[],seen=new Map(shifts.map(s=>[s.key,s]));
     let skipped=0;
     for(const row of data.rows){
       const s=shiftRow(row);
       if(seen.has(s.key)){
         const same=seen.get(s.key);
         if(JSON.stringify({...s,site:same.site,intake:same.intake})!==JSON.stringify(same))throw Error('Two versions of the same shift disagree. Resolve the conflict before merging.');
         skipped++;continue;
       }
       batch.push(s);seen.set(s.key,s);
     }
     if(seen.size>2000)throw Error('This batch would exceed 2,000 shifts.');
     shifts.push(...batch);showShifts();
     set('pilotNote','Imported '+batch.length+' shifts. Skipped '+skipped+' duplicates. Times are shown in your device time zone.');
   }catch(err){
     set('pilotNote','No rows imported. '+(err instanceof SyntaxError?'Invalid JSON.':err.message));
   }
 };
 $('undoShift').onclick=()=>{shifts.pop();showShifts();set('pilotNote','Last entry removed. '+shifts.length+' remaining.')};
 $('exportShifts').onclick=()=>{
   if(!shifts.length)return;
   const byIntake=new Map();
   for(const s of shifts){
     const id=identity(s.site,s.intake);
     if(!byIntake.has(id))byIntake.set(id,[]);
     byIntake.get(id).push(s);
   }
   const file={schema:'AlgaDoc-pilot/1',exported:new Date().toISOString(),time_zone:$('zone').textContent,
     timestamps:'UTC',source:'operator-entered, unverified',results_by_intake:Array.from(byIntake.values(),pilotMeasures),
     rows:shifts.map(({key,...row})=>row)};
   const blob=new Blob([JSON.stringify(file,null,2)+'\n'],{type:'application/json'});
   const a=document.createElement('a');
   a.href=URL.createObjectURL(blob);a.download='AlgaDoc-pilot-'+file.exported.slice(0,10)+'.json';
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
 };
 const timesOfDay=Array.from({length:24},(_,h)=>option(h,pad(h)+':00')).join('');
 for(const id of ['reviewHour','deadlineHour'])html(id,timesOfDay);
 $('reviewHour').value='7';
 $('deadlineHour').value='8';
 // Both bars use the same set of paired events. Keep the selected hour in sync
 // with the native select, including when the routine or duration changes.
 function startChart(all,hour,pairs){
   if(!pairs)return;
   $('startStudy').hidden=false;
   const [both,a,b]=all[hour];
   set('startTitle','On time by '+pad(hour)+':00');
   set('requestTotal',(both+a)+' / '+pairs);
   set('routineTotal',(both+b)+' / '+pairs);
   const chart=$('startChart');
   all.forEach(([both,request,routine],h)=>{
     let btn=chart.children[h];
     if(!btn){
       btn=document.createElement('button');
       btn.type='button';
       btn.innerHTML='<span class="bars" aria-hidden="true"><i></i><i></i></span>'+pad(h);
       btn.onclick=()=>{
         $('deadlineHour').value=String(h);
         $('deadlineHour').dispatchEvent(new Event('change'));
       };
       btn.onkeydown=e=>{
         const delta={ArrowLeft:-1,ArrowRight:1,Home:-h,End:23-h}[e.key];
         if(!Number.isInteger(delta))return;
         e.preventDefault();
         const target=chart.children[(h+delta+24)%24];
         target.click();target.focus({preventScroll:true});
       };
       chart.append(btn);
     }
     btn.tabIndex=h===hour?0:-1;
     btn.setAttribute('aria-pressed',String(h===hour));
     btn.title=pad(h)+':00 · '+(both+request)+' of '+pairs+' on time with a request, '+(both+routine)+' of '+pairs+' with routine review';
     btn.setAttribute('aria-label',btn.title);
     const bars=btn.firstElementChild.children;
     bars[0].style.height=(100*(both+request)/pairs)+'%';
     bars[1].style.height=(100*(both+routine)/pairs)+'%';
   });
 }
 function deadlines(item,schedule,lag,slot,r,clock){
   const panel=$('deadlineStudy');
   if(!schedule||schedule.series!==item.series||!schedule.simulated){
     panel.hidden=$('episodeLog').hidden=true;return;
   }
   const group=schedule.cases[String(lag)][slot];
   if(!group||group.pairs.length!==r.pairs){
     panel.hidden=$('episodeLog').hidden=true;return;
   }
   const minutes=Number($('deadlineMinutes').value),hour=Number($('deadlineHour').value);
   panel.hidden=false;
   $('startStudy').hidden=!r.pairs;
   if(!Number.isInteger(minutes)||minutes<1||minutes>1440){
     $('startStudy').hidden=true;
     set('deadlineResults','Enter a whole number from 1 to 1,440 minutes.');set('allDeadlines','');
     $('episodeLog').hidden=true;return;
   }
   const count=h=>{
     const totals=[0,0,0,0];
     for(const [,request,routine,limit] of group.pairs){
       const a=request+minutes<=limit[h],b=routine+minutes<=limit[h];
       totals[a?(b?0:1):(b?2:3)]++;
     }
     return totals;
   };
   const all=Array.from({length:24},(_,h)=>count(h));
   startChart(all,hour,r.pairs);
   const [both,early,regular,neither]=all[hour];
   const gain=all.map(([,a,b])=>a-b);
   const more=gain.filter(d=>d>0).length,less=gain.filter(d=>d<0).length;
   const same=24-more-less;
   const message=early===regular?'Both methods fit equally often.':early>regular?
     'The request would allow '+(early-regular)+' more checks to finish on time.':
     'Routine review would allow '+(regular-early)+' more checks to finish on time.';
   const counts=r.pairs?'<p class="comparison"><b>'+message+'</b> At '+pad(hour)+':00, the check fits in '+(both+early)+' of '+r.pairs+' pairs with a request and '+(both+regular)+' of '+r.pairs+' with routine review.</p>'+
     '<p>'+both+' both on time · '+early+' request only · '+regular+' routine only · '+neither+' neither on time.</p>':
     '<p>No paired readings for this schedule.</p>';
   const best=early>regular&&early-regular===Math.max(...gain);
   html('deadlineResults',counts+(r.pairs?'<p class="lag">'+(best?'This is a best-case start time in this replay. ':'')+
     'Across 24 possible starts, requests fit more often at '+more+' times, equally often at '+same+' and less often at '+less+'.</p>':'')+
     '<small>Calendar simulation only. The comparison excludes signals that faded, data gaps and false requests. It does not establish any avoided blockage or missed irrigation.</small>');
   html('allDeadlines',grid(['Start','Both','Request only','Routine only','Neither'],all.map((row,h)=>[pad(h)+':00',...row])));
   const signals=new Map(item.events.map(e=>[e.start_utc,e.signal_rfu]));
   const rows=group.pairs.map(([start,a,b,cut])=>{
     const show=d=>clock.format(new Date(Date.parse(start)+d*minute));
     const result=a+minutes<=cut[hour]?(b+minutes<=cut[hour]?'Both':'Request only'):(b+minutes<=cut[hour]?'Routine only':'Neither');
     return [show(0),signals.get(start).join(' / '),show(a),show(b),show(cut[hour]),result];
   });
   html('episodeRows',grid(['First high','Three readings','Request','Routine review','Irrigation','On time'],rows));
   set('episodeNote','Current simulation in '+item.timezone+' local time. The first three high readings use relative fluorescence units (RFU). Results show which checks could finish by the hypothetical deadline.');
   $('episodeLog').hidden=!rows.length;
 }
 function timing(data,schedule,clock){
   const item={...data.sites[data.primary],series:data.primary},lag=Number($('waitHours').value);
   const stats=item['lag_'+lag],daily=$('routine').value==='daily',review=Number($('reviewHour').value);
   $('reviewLabel').hidden=!daily;
   const r=daily?stats.by_hour[review]:stats.four;
   const title=v=>v===null?'No comparable events':v===0?'Same time':duration(Math.abs(v))+(v>0?' earlier':' later');
   const headline=title(r.median_minutes);
   const other=daily?stats.four:stats.by_hour[review];
   const tile=(v,label)=>'<div class="tile"><strong>'+escape(v)+'</strong><small>'+escape(label)+'</small></div>';
   html('timingResult','<div class="timingHero"><div><strong id="leadTime">'+escape(headline)+'</strong>'+
     '<span>Median difference across '+r.pairs+' paired events</span></div>'+
     '<p>'+r.earlier+' earlier · '+r.tied+' tied · '+r.later+' later.<br>In '+r.enough_for_two_hours+' of '+r.pairs+' pairs, a two-hour check could fit before the routine review.</p></div>'+
     '<div class="tiles">'+tile(item.confirmed+' / '+item.requests,'Review requests followed by a third high reading')+
     tile(item.false_requests+' false requests',item.unverified+' requests without a third reading')+'</div>'+
     '<p>Of '+item.confirmed+' sustained rises, '+r.returned_below+' ended before the scheduled reading and '+r.unknown+' lacked follow-up. Only '+r.pairs+' could be compared.</p>'+
     '<p class="lag">With '+(daily?'four reviews per day':'one review at '+pad(review)+':00')+' and the same delay, the result was '+title(other.median_minutes).toLowerCase()+' across '+other.pairs+' pairs.</p>'+
     '<p class="muted">Simulated review times on real readings. This is not a measured saving on a shift or a forecast of a bloom.</p>');
   $('episodeLog').hidden=true;
   deadlines(item,schedule,lag,daily?String(review):'four',r,clock);
 }
 function hours(runs){
   const subset=runs.filter(r=>r.year===$('testYear').value&&r.lag===Number($('testLag').value)&&r.model===$('testMethod').value);
   html('hourReport','<p>'+subset[0].sites+' US stations with follow-up. Each test station was held out of model fitting. Its local reference was set using an earlier year.</p><div class="table">'+
     grid(['Lead','Detected','Missed','False','Unverified','Precision'],subset.map(r=>[
       r.lead+' h',r.detected+' / '+r.events,r.missed,r.false_alerts,r.unverified,pct(r.precision)]))+'</div>'+
     '<p class="muted">Precision counts only alerts with known outcomes. This exploratory test added earlier sensor history after a smaller first study had too few events.</p>');
 }
 const timingReady=Promise.all([load('intake'),load('schedule').catch(()=>null)]).then(([{timing:data,hourly},schedule])=>{
   const s=data.sites[data.primary];
   const stamp=new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:s.timezone});
   html('timingIntro',link(s.url,s.name)+' · '+s.first.slice(0,10)+' to '+s.last.slice(0,10)+'. A real US station provides '+fmt(s.followup_hours)+' hourly observations. The schedule is simulated. This site is separate from the selected reservoir.');
   set('methodText','Six hours at or below the '+s.reference+' local 80th percentile ('+fmt(s.p80,4)+' RFU), then two consecutive hourly readings above it, trigger a review request. A third high reading confirms a sustained signal. This threshold is specific to this instrument. USGS 32315 measures relative chlorophyll fluorescence.');
   html('stationDetails','<p>All six channels in the comparison, with a separate reference for each depth</p><div class="table">'+
     grid(['Sensor','Hours in test','Sustained rises','False requests','Pairs at 07:00'],Object.values(data.sites).map(q=>[
       q.name+(q.placement?' · '+q.placement:''),q.followup_hours??'Insufficient reference',q.confirmed??'—',q.false_requests??'—',q.lag_1?.daily.pairs??'—']))+'</div>');
   $('timingInputs').hidden=$('timingMethod').hidden=false;
   for(const id of ['routine','waitHours','reviewHour','deadlineHour'])$(id).onchange=()=>timing(data,schedule,stamp);
   $('deadlineMinutes').oninput=()=>timing(data,schedule,stamp);
   for(const id of ['testYear','testLag','testMethod'])$(id).onchange=()=>hours(hourly);
   timing(data,schedule,stamp);hours(hourly);
 }).catch(()=>{set('timingIntro','Historical sensor replay unavailable. No time advantage can be calculated.');set('hourReport','Test results unavailable.')});
 const dataURLs={},datasets={};
 function download(key,name){
   const path='assets/AlgaDoc-'+key+'.json';
   const doc=datasets[key]||window.atlasFiles?.[path];
   if(doc&&!dataURLs[key])dataURLs[key]=URL.createObjectURL(new Blob([JSON.stringify(doc)],{type:'application/json'}));
   return '<a download="AlgaDoc-'+key+'.json" href="'+escape(dataURLs[key]||path)+'">'+escape(name)+'</a>';
 }
 function supportingTests(checks){
   const channels=checks.extra_channels;
   const tested=channels.filter(c=>c.status==='evaluated');
   const samples=tested.filter(c=>c.lag_1.daily.pairs>0);
   const site=samples[0],one=site?.lag_1.daily,four=site?.lag_1.four;
   const panel=$('additionalStations');
   panel.hidden=false;
   html('extraText','<p>We repeated the same sensor test on '+channels.length+' other US lake channels with readings in more than one calendar year. '+(channels.length-tested.length)+' lacked a usable reference year. Only '+samples.length+' had comparable events at 07:00.</p>'+
     (site?'<p>'+link(site.url,site.name)+' had '+site.requests+' requests, '+site.confirmed+' sustained changes and '+site.false_requests+' false requests. With a one-hour delay, '+one.returned_below+' changes ended before daily review and '+one.unknown+' lacked follow-up.</p>'+
       '<div class="table">'+grid(['Daily reviews','Pairs','Earlier','Tied','Later','Median gain'],[one,four].map((c,i)=>[i?4:1,c.pairs,c.earlier,c.tied,c.later,c.median_minutes==null?'Unknown':c.median_minutes+' min']))+'</div>':'')+
     '<p>These are simulated shifts. With so few pairs, the comparison cannot establish a typical benefit for another intake.</p>');
   const cci=checks.cci[0],reference=checks.reference||[cci];
   const rows=checks.glcd_olci.runs.map(r=>{
      const g=r.subsets.geographic;
      return ['GLCD · 2023–24',r.lead+' days',g.lakes,fmt(g.n),g.season.brier.toFixed(5),g.water.brier.toFixed(5)];
   });
   rows.unshift(...reference.map(r=>['Lakes_cci · '+r.year,r.lead+' days',r.lakes,fmt(r.n),r.season_brier.toFixed(5),r.brier.toFixed(5)]));
   html('weeklyData','<p>Each row compares two forecasts of the same week in regions outside training. A smaller Brier score means the probabilities were closer to what happened. Compare scores within each row.</p>'+
     '<div class="table">'+grid(['Target','Lead','Lakes','Weeks','Season','With OLCI'],rows)+'</div>'+
     '<p>In version '+escape(reference[0].version)+', the Sentinel-3 OLCI model reduced Brier error against the local seasonal estimate by '+reference.map(r=>pct(r.skill_fraction)+' at '+r.lead+' days').join(' and ')+'. The target was a week of elevated chlorophyll. We simulated a 1,458-day gap in the Lakes_cci archive.</p>'+
     '<p>We used these 2022 weeks to select models. The earlier 14-day version '+escape(cci.version)+' scored '+cci.brier.toFixed(5)+' on the same weeks. Repeating the test adds no independent evidence. Individual lakes can perform worse.</p>'+
     '<p>For GLCD, adding OLCI increased error in both tests. AlgaDoc keeps this candidate out of the forecast. The products have different scales and reference periods for the available observations.</p>'+
     '<p>'+download('checks','Save evaluation results')+'</p>');
   $('weeklyComparison').hidden=false;
 }
 function performance(data,checks){
   const group=$('group').value,method=$('model').value,lag=Number($('delivery').value);
   const extra=group==='unseen_cells'||group==='known_cells';
   const runs=(extra?checks.external:data).runs.filter(r=>r.assumed_latency_days===lag);
   const labels=['Found','Missed','False alerts','Unverified','Recall','Precision'];
   const rows=runs.map(r=>{
     const z=r[group],m=z.methods[method];
     const values=[fmt(m.detected),fmt(m.missed),fmt(m.false_alerts),fmt(m.unverified),pct(m.recall),pct(m.precision)];
     return '<tr><td>D + '+r.lead_days+' · '+fmt(z.observed_onsets)+' onsets</td>'+values.map((v,i)=>'<td data-label="'+labels[i]+'">'+v+'</td>').join('')+'</tr>';
   });
   const one=runs[0][group],a=one.methods[method],s=one.methods.season;
   html('trialData','<p><strong>'+fmt(one.calendar_lakes)+' lakes in this comparison.</strong> '+fmt(one.event_lakes)+' had observed transitions on the first horizon. '+
     (lag?'Inputs stop three days before issue.':'Optimistic scenario. Results are assumed available on the observation date.')+
     ' Each row targets one calendar date.</p>'+
     '<div class="table"><table><thead><tr><th>Target date</th>'+labels.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>'+
     '<small>Recall includes misses when no signal was available. Precision counts only alerts with a verifiable outcome. Unverified alerts lack one or both daily observations. One episode can cross the threshold more than once. Do not add the rows together.</small>'+
     '<p class="sources">D + 1 · '+fmt(a.alerts)+' alerts, including '+fmt(a.unverified)+' without a verifiable outcome. The seasonal comparison generated '+fmt(s.alerts)+' alerts and found '+fmt(s.detected)+' transitions.</p>'+
     '<p class="sources">'+link('https://doi.org/10.5281/zenodo.22912781','GLCD250-MOD, Yang et al.')+' · '+link('https://doi.org/10.5281/zenodo.22913019','Additional lakes')+' · '+link('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')+' · '+download(extra?'checks':'alerts','Save evaluation data')+'</p>');
 }
 const checksReady=Promise.all([load('alerts'),load('checks').catch(()=>null)]).then(([data,checks])=>{
   datasets.alerts=data;datasets.checks=checks;
   const extra=checks?option('unseen_cells','New lakes in unseen regions')+option('known_cells','New lakes in training regions'):'';
   set('trialIntro','We tested daily satellite observations in 2023–24 on '+fmt(data.base_lakes)+' original lakes.'+(checks?' We then tested the same model and thresholds on '+fmt(checks.external.eligible_new_lakes)+' additional lakes.':'')+' A transition means chlorophyll rose above its local 2002–16 80th percentile after a day at or below it. This test cannot confirm a bloom or establish hours of warning. It is separate from the selected intake.');
   html('trialOptions','<div class="filters">'+
     '<label>Test set<select id="group">'+extra+option('geography','Original lakes in unseen regions')+option('time','Original lakes in training regions')+'</select></label>'+
     '<label>Data delay<select id="delivery">'+option(3,'Three days')+option(0,'Same day')+'</select></label>'+
     '<label>Predictors<select id="model">'+option('trend','Chlorophyll and trend')+option('last','Latest measurement')+option('season','Season only')+'</select></label></div>');
   for(const id of ['group','delivery','model'])$(id).onchange=()=>performance(data,checks);
   performance(data,checks);
   if(checks)supportingTests(checks);
 }).catch(()=>set('trialIntro','Historical results unavailable. No short-term forecast is issued here.'));
 const climateReady=load('ENSO').then(report=>{
   if(report.schema!=='AlgaDoc-ENSO/1'||report.prediction_input!==false)throw Error('Unexpected comparison');
   datasets.ENSO=report;
   const phaseReport=()=>{
     const v=report.runs.find(row=>row.lead_days===Number($('phaseLead').value));
     const rows=[['Warm',v.warm],['Cold',v.cold]].map(([label,r])=>[label,fmt(r.crossings),fmt(r.detected),fmt(r.missed),fmt(r.false_alerts),pct(r.recall),pct(r.precision)]);
     const scores=[['Warm',v.warm],['Cold',v.cold]].map(([label,r])=>[label,r.season_brier.toFixed(5),r.trend_brier.toFixed(5)]);
     html('phaseResults','<p>We compared <b>'+fmt(v.observed_pairs)+' pairs of days on '+fmt(v.lakes)+' lakes</b> in regions outside training. Each pair matches the same lake, month and day in 2023 and 2024. The model used observations at least three days old.</p>'+
       '<p>NOAA classified July 2023 through February 2024 as warm in its historical relative Niño index. The corresponding months in the other year were cold. We used those labels only after scoring.</p>'+
       '<div class="table">'+grid(['Pacific phase','Crossings','Found','Missed','False alerts','Recall','Precision'],rows)+'</div>'+
       '<p class="lag">The warning missed '+pct(v.warm.missed/v.warm.crossings)+' of observed crossings during this warm episode. A crossing means a rise above the lake’s historical chlorophyll threshold. It cannot identify a harmful bloom.</p>'+
       '<details><summary>Check probability error and missing dates</summary>'+
       '<p>'+fmt(v.observed_pairs)+' of '+fmt(v.candidate_pairs)+' possible date pairs had enough measurements to verify both outcomes. We count missed events when inputs are stale or already high. Only '+fmt(v.jointly_scored_pairs)+' pairs on '+fmt(v.jointly_scored_lakes)+' lakes had forecasts on both dates.</p>'+
       '<div class="table">'+grid(['Pacific phase','Seasonal Brier score','Water and trend Brier score'],scores)+'</div>'+
       '<p>Lower probability error is better. These paired dates cover one warm episode. Differences in cloud cover and sampling can change the results. This test cannot establish causation or predict a future Super El Niño.</p>'+
       '<p>'+download('ENSO','Save the historical comparison')+' · <a href="#performance">See unverified alerts in the full test</a></p></details>');
   };
   $('phaseControls').hidden=false;
   $('phaseLead').onchange=phaseReport;
   phaseReport();
 }).catch(()=>set('phaseResults','Matched observations unavailable. No local forecast is inferred from the climate index.'));
 const stationReady=load('station-alerts').then(data=>{
   datasets['station-alerts']=data;
   AlgaDocStationAlerts.mount(data);
   html('stationSources',link(data.source,'USGS stations')+' · '+download('station-alerts','Save replay data'));
   $('stationLoading').hidden=true;
   $('stationExperiment').hidden=$('modelExperiment').hidden=false;
 }).catch(()=>{
   set('stationLoading','Station replay unavailable.');
   $('modelExperiment').before('Model comparison unavailable.');
 });
 // A direct presentation link may arrive before its data section is visible.
 function reveal(){
   const id=location.hash.slice(1);
   if(!['pilot','sensorReplay','timing','deadlineStudy','additionalStations','weeklyComparison','enso','performance','hourTests','stationAlerts','modelComparison'].includes(id))return;
   const target=$(id);
   if(!target||target.hidden)return;
   const section=target.closest('details.study');
   if(section)section.open=true;
   if(target.tagName==='DETAILS')target.open=true;
   target.scrollIntoView({block:'start'});
 }
 window.addEventListener('hashchange',reveal);
 Promise.allSettled([siteReady,timingReady,checksReady,climateReady,stationReady,document.fonts.ready]).then(reveal);
})();
