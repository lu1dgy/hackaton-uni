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
 const percent=n=>!Number.isFinite(n)?'—':n>0&&n<.005?'&lt;1%':n<1&&n>.995?'&gt;99%':Math.round(n*100)+'%';
 const amount=v=>Number.isFinite(v)?Number(v.toPrecision(3)).toLocaleString('en-GB',{maximumFractionDigits:4}):'—';
 function load(key){
   const path='assets/AlgaDoc-'+key+'.json';
   if(window.atlasFiles?.[path])return Promise.resolve(window.atlasFiles[path]);
   if(!cache.has(key))cache.set(key,fetch(path).then(r=>{
     if(!r.ok)throw Error('No local observations');return r.json()
   }).catch(e=>{cache.delete(key);throw e}));
   return cache.get(key);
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
     const w=record?record.windows.find(w=>w.lead===lead):row&&{status:row[9+i],probability:row[7+i],p80:i?(row[18]??row[6]):row[6],mode:row[12+2*i],input_date:row[13+2*i],product:row[16+i]};
     const start=add(issued,lead),end=add(start,6);
     const ok=w?.status==='ok'&&Number.isFinite(w.probability)&&w.probability>=0&&w.probability<=1&&end>=asOf;
     return {lead,start,end,probability:ok?w.probability:null,threshold:ok?w.p80:null,mode:w?.mode,source:w?.product||row?.[16+i]||'Lakes_cci',input:w?.input_date};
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
   const target=info.windows.find(w=>w.probability!==null)?.start||info.issued;
   info.past=await history(id,book,target).catch(()=>null);
   return info;
 }
 const seasonLabel=p=>p.month?'Past '+p.month+' samples':'Recorded '+when(p.last,true);
 function week(w,issued){
   const year=w.end.slice(0,4)!==issued.slice(0,4);
   const first=w.start.slice(0,7)===w.end.slice(0,7)?Number(w.start.slice(-2)):when(w.start,w.start.slice(0,4)!==w.end.slice(0,4));
   return first+'–'+when(w.end,year);
 }
 function metrics(v){
   return v.windows.map(w=>'<div><span>'+(v.issued===today()?'In '+w.lead+' days':w.lead+'-day outlook')+'</span><strong>'+percent(w.probability)+'</strong><small>'+
     (w.probability===null?'No estimate':week(w,v.issued))+'</small></div>').join('');
 }
 function species(p){
   const rows=p.items.map(t=>'<details class="ab-species" data-code="'+esc(t.code)+'"><summary><i>'+esc(t.name)+'</i>'+
     (Number.isInteger(t.n)?'<small>'+t.n+' of '+p.n+'</small>':'')+'</summary><div class="ab-profile"></div></details>');
   return '<div class="ab-record"><span>'+esc(seasonLabel(p))+'</span>'+rows.join('')+'</div>';
 }
 function connectSpecies(el,p){
   for(const entry of el.querySelectorAll('.ab-species')){
     entry.ontoggle=async()=>{
       if(!entry.open)return;
       const box=entry.querySelector('.ab-profile'),code=entry.dataset.code;
       const item=p.items.find(t=>t.code===code);
       const source=item.source||p.source||'',url=item.url||p.url;
       const record=p.month?'Seen in '+item.n+' of '+p.n+' '+p.month+' samples, '+p.first.slice(0,4)+'–'+p.last.slice(0,4):'Recorded '+when(p.last,true);
       const credit=/^https:\/\//.test(url||'')?'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(source)+' ↗</a>':esc(source);
       box.innerHTML='<p>'+esc(record)+' · '+credit+'</p>';
       try{
         const t=(await taxonReference.catalogue())[code];
         if(!t||t.name!==item.name)throw Error('Unknown profile');
         const impact=t.evidence==='field_case'?'Reported filter impact':'Possible filter impact';
         box.innerHTML+='<p><b>'+esc(t.group)+'</b> · '+esc(t.shape)+'</p><p><b>'+impact+'</b> · '+esc(t.filter)+'</p>';
       }catch{box.innerHTML+='<p>Taxon reference unavailable.</p>'}
       // Keep the selected row and the start of its profile in view on short screens.
       if(entry.isConnected&&entry.open){
         const parent=document.getElementById('detail');
         const end=entry.getBoundingClientRect().bottom;
         if(end>parent.getBoundingClientRect().bottom-20){
           const anchors=[el.querySelector('.ab-observation'),entry.parentElement,entry];
           const start=anchors.find(node=>node&&end-node.getBoundingClientRect().top<=parent.clientHeight-32)||entry;
           parent.scrollTop+=Math.max(0,start.getBoundingClientRect().top-parent.getBoundingClientRect().top-5);
         }
       }
     };
   }
 }
 function compact(v){
   if(!v)return '<div class="ab-heading">Algae outlook</div><p>No matching lake record. Species unknown.</p>';
   const sample=v.latest,p=v.past;
   const caption=v.hasForecast?'Chance of high chlorophyll':'No current chlorophyll forecast';
   return '<div class="ab-heading"><b>Algae outlook</b><span>Issued '+when(v.issued,true)+'</span></div>'+
     '<p>'+caption+(v.seasonal?' · seasonal':'')+'</p>'+
     (v.hasForecast?'<div class="ab-grid">'+metrics(v)+'</div>':'')+
     (sample?'<div class="ab-observation"><span>Chlorophyll · '+when(sample.date)+'</span><strong>'+amount(sample.value)+' mg/m³</strong></div>':'')+
     (p?species(p):
       '<p class="ab-gap">No local species sample available.</p>');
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
   el.textContent='Checking algae observations…';
   lake(site).then(v=>{
     if(site!==active)return;
     el.innerHTML=compact(v);
     if(v?.past)connectSpecies(el,v.past);
     el.dataset.lake=String(v?.id||'');
   }).catch(()=>{if(active===site)el.textContent='Algae outlook unavailable. Try again in Lake outlook.'});
 }
 return {load,lake,fromOutlook,stationHistory,metrics,compact,show,when,amount,seasonLabel};
})();
