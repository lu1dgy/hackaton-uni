// AlgaDoc · local replay of one hourly chlorophyll fluorescence (RFU) series.
// Calendar settings are hypothetical. No sensor values are sent to the server.
'use strict';
(()=>{
 const H=3600000, iso=t=>new Date(t*60000).toISOString().replace('.000Z','Z');
 const sort=(a,b)=>a-b;
 function quantile(a,p){
   const i=(a.length-1)*p,lo=Math.floor(i),hi=Math.ceil(i);
   return a[lo]+(i-lo)*(a[hi]-a[lo]);
 }
 function csv(text){
   const lines=text.replace(/^\uFEFF/,'').trimEnd().split(/\r?\n/);
   if(lines[0]!=='utc,rfu'||lines.length<2)throw Error('Use the header utc,rfu followed by exact UTC hours and nonnegative values.');
   return lines.slice(1).map((line,i)=>{
     const fields=line.split(','),[stamp,x]=fields,t=Date.parse(stamp);
     if(fields.length!==2||!/^\d{4}-\d\d-\d\dT\d\d:00:00Z$/.test(stamp)||!Number.isFinite(t)||iso(t/60000)!==stamp||
       !/^\d+(?:\.\d+)?$/.test(x)||!Number.isFinite(Number(x)))throw Error('Check the UTC hour and RFU value on line '+(i+2)+'.');
     return [t/H,Number(x)];
   });
 }
 function prepare(rows,now=Date.now()){
   if(!rows.length||rows.length>100000)throw Error('Use 1 to 100,000 rows per channel.');
   const values=new Map(),years=new Map();
   for(const [t,v] of rows){
     if(!Number.isSafeInteger(t)||t<0||t*H>now||!Number.isFinite(v)||v<0)throw Error('Use past UTC hours since 1970 and finite nonnegative readings.');
     if(values.has(t))throw Error('Duplicate hour '+iso(t*60)+'. Select a single sensor and depth.');
     values.set(t,v);
     const d=new Date(t*H),y=d.getUTCFullYear();
     if(!years.has(y))years.set(y,{months:new Set(),samples:[]});
     years.get(y).months.add(d.getUTCMonth());
     years.get(y).samples.push(v);
   }
   const series=[...values.keys()].sort(sort);
   for(const reference of [...years.keys()].sort(sort)){
     const {months,samples}=years.get(reference);
     if(samples.length<720||months.size<3||reference>=new Date(now).getUTCFullYear())continue;
     samples.sort(sort);
     const p80=quantile(samples,.8);
     if(p80<=quantile(samples,.5))continue;
     const start=Date.UTC(reference+1,0,1)/H,follow=series.filter(t=>t>=start);
     if(!follow.length)throw Error('Add readings after the '+reference+' reference year for an independent time comparison.');
     const events=[];
     for(const t of follow){
       if(!(values.get(t)>p80&&values.get(t+1)>p80))continue;
       let low=true;
       for(let j=t-6;j<t;j++)if(!(values.get(j)<=p80)){low=false;break}
       if(!low)continue;
       const status=!values.has(t+2)?'unverified':values.get(t+2)>p80?'confirmed':'false';
       events.push({t,status});
     }
     return {values,events,last:follow.at(-1),meta:{reference,reference_hours:samples.length,p80,
       followup_hours:follow.length,first_utc:iso(follow[0]*60),last_utc:iso(follow.at(-1)*60)}};
   }
   throw Error('No qualifying reference year. Use at least 720 hours over three or more months in a previous UTC year, with the 80th percentile above the median.');
 }
 // Enumerate real instants. Allow a missing local hour and both routine rounds in a repeated hour.
 // For irrigation use only the first instance of any local clock hour on a calendar date.
 function calendar(zone){
   let fmt;
   try{fmt=new Intl.DateTimeFormat('en-GB',{timeZone:zone,hourCycle:'h23',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})}
   catch{throw Error('Select a valid time zone.')}
   const cache=new Map();
   const at=m=>{
     if(!cache.has(m)){
       const parts=Object.fromEntries(fmt.formatToParts(new Date(m*60000)).map(x=>[x.type,x.value]));
       cache.set(m,{key:[parts.year,parts.month,parts.day,parts.hour].join('-'),hour:+parts.hour,minute:+parts.minute});
     }
     return cache.get(m);
   };
   return (start,times,slot)=>{
     const seen=new Set();
     let routine=null,deadline=null;
     for(let m=start-180;m<=start+54*60;m+=60){
       const local=at(m),t=m+(60-local.minute)%60,current=at(t);
       if(current.minute)continue;
       if(t>=start){
         if(routine==null&&times.includes(current.hour))routine=t;
         if(deadline==null&&current.hour===slot&&!seen.has(current.key))deadline=t;
         if(routine!=null&&deadline!=null)return [routine,deadline];
       }
       seen.add(current.key);
     }
     throw Error('Unable to resolve a local deadline. Check the time zone.');
   };
 }
 function compare(series,settings){
   const {zone,irrigation_hour,review,delay,minutes}=settings;
   const valid=h=>Number.isInteger(h)&&h>=0&&h<=23;
   if(!valid(irrigation_hour)||!(review==='four'||valid(review))||![1,6].includes(delay)||!Number.isInteger(minutes)||minutes<1||minutes>1440)throw Error('Choose a schedule and a check time of 1–1,440 whole minutes.');
   const schedule=calendar(zone),times=review==='four'?[1,7,13,19]:[review];
   const {values,last,events,meta}=series;
   const result={...meta,settings,requests:events.length,confirmed:0,false_requests:0,unverified:0,
     pairs:0,returned_below:0,unknown:0,earlier:0,tied:0,later:0,median_minutes:null,
     on_time:{both:0,request_only:0,routine_only:0,neither:0},events:[]};
   const differences=[];
   for(const {t,status} of events){
     const receipt=(t+1+delay)*60;
     const item={start_utc:iso(t*60),status,request_utc:iso(receipt)};
     result.events.push(item);
     if(status!=='confirmed'){result[status==='false'?'false_requests':'unverified']++;continue}
     result.confirmed++;
     const [routine,deadline]=schedule((t+delay)*60,times,irrigation_hour);
     const latest=Math.floor(routine/60)-delay;
     item.routine_utc=iso(routine);
     item.deadline_utc=iso(deadline);
     item.outcome='paired';
     for(let k=t;k<=latest;k++){
       if(!values.has(k)||k+delay>last){item.outcome='unknown';break}
       if(values.get(k)<=meta.p80){item.outcome='returned_below';break}
     }
     if(receipt>last*60)item.outcome='unknown';
     result[item.outcome==='paired'?'pairs':item.outcome]++;
     if(item.outcome!=='paired')continue;
     const delta=routine-receipt;
     item.difference_minutes=delta;
     differences.push(delta);
     result[delta>0?'earlier':delta<0?'later':'tied']++;
     const a=receipt+minutes<=deadline,b=routine+minutes<=deadline;
     item.on_time=a?(b?'both':'request_only'):(b?'routine_only':'neither');
     result.on_time[item.on_time]++;
   }
   if(differences.length)result.median_minutes=quantile(differences.sort(sort),.5);
   return result;
 }
 if(typeof module!=='undefined'&&module.exports){module.exports={csv,prepare,compare};return}
 const $=name=>document.getElementById('sensor'+name);
 const example='assets/AlgaDoc-sensor.json';
 const zone=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
 const zones=[...new Set([zone,'UTC','Asia/Jerusalem','America/Chicago',...(Intl.supportedValuesOf?.('timeZone')||[])])];
 for(const z of zones)$('Zone').add(new Option(z,z));
 for(let h=0;h<24;h++)for(const name of ['Review','Irrigation'])$(name).add(new Option(String(h).padStart(2,'0')+':00',String(h)));
 $('Review').add(new Option('01, 07, 13 and 19','four'));
 $('Review').value='7';$('Irrigation').value='8';
 let token=0,data=null,report=null,source='',sample=null;
 function clear(){
   token++;data=report=null;source='';
   $('Results').replaceChildren();
   $('Save').disabled=true;
   $('Status').textContent='No series loaded.';
   $('Zone').value=zone;
 }
 function paragraph(text){
   const p=document.createElement('p');p.textContent=text;
   $('Results').appendChild(p);
 }
 function comparison(r){
   const m=r.median_minutes,q=r.on_time;
   const block=document.createElement('div'),main=document.createElement('div');
   const title=document.createElement('strong'),caption=document.createElement('span'),detail=document.createElement('p');
   block.className='timingHero';
   title.textContent=m===null?'No pairs':m===0?'Same time':Math.abs(m)+' min '+(m>0?'earlier':'later');
   caption.textContent=m===null?'A time advantage cannot be estimated.':'Median difference across '+r.pairs+' paired events';
   detail.textContent=r.requests+' requests · '+r.confirmed+' sustained signals · '+r.false_requests+' false requests · '+r.unverified+' missing third readings.';
   main.append(title,caption);block.append(main,detail);$('Results').appendChild(block);
   if(r.pairs){
     const tiles=document.createElement('div');
     tiles.className='tiles';
     for(const [count,label] of [[q.both+q.request_only,'Checks on time with a request'],[q.both+q.routine_only,'Checks on time with routine review']]){
       const tile=document.createElement('div'),value=document.createElement('strong'),name=document.createElement('small');
       tile.className='tile';value.textContent=count+' / '+r.pairs;name.textContent=label;
       tile.append(value,name);tiles.appendChild(tile);
     }
     $('Results').appendChild(tiles);
     paragraph('Both on time · '+q.both+'　 Request only · '+q.request_only+'　 Routine only · '+q.routine_only+'　 Neither · '+q.neither);
     paragraph('Requests arrived earlier in '+r.earlier+' pairs, tied in '+r.tied+' and arrived later in '+r.later+'.');
   }
 }
 function render(){
   $('Results').replaceChildren();
   $('Save').disabled=true;report=null;
   if(!data)return;
   try{
     const settings={zone:$('Zone').value,delay:+$('Lag').value,minutes:$('Minutes').valueAsNumber,
       irrigation_hour:+$('Irrigation').value,review:$('Review').value==='four'?'four':+$('Review').value};
     const r=compare(data,settings);
     const fmt=n=>n.toLocaleString('en-US',{maximumSignificantDigits:6});
     $('Status').textContent=source+' · '+r.reference+' reference · '+fmt(r.reference_hours)+' hours · P80 '+fmt(r.p80)+' RFU · '+fmt(r.followup_hours)+' later readings through '+r.last_utc.slice(0,10)+' UTC.';
     comparison(r);
     paragraph('Of the sustained signals, '+r.returned_below+' faded before review and '+r.unknown+' lacked follow-up.');
     paragraph('These are simulated reviews after a signal starts. They cannot establish a bloom, toxin exposure, filter blockage or avoided loss.');
     report={schema:'AlgaDoc-replay/1',source,interpretation:'Simulated review of one RFU series. All event timestamps are UTC.',...r};
     $('Save').disabled=false;
   }catch(e){$('Status').textContent=e.message}
 }
 function download(name,type,text){
   const a=document.createElement('a');
   a.href=URL.createObjectURL(new Blob([text],{type}));a.download=name;a.click();
   setTimeout(()=>URL.revokeObjectURL(a.href),10000);
 }
 $('Save').onclick=()=>{if(report)download('AlgaDoc-replay.json','application/json',JSON.stringify(report,null,2)+'\n')};
 $('Reset').onclick=()=>{clear();$('File').value=''};
 for(const name of ['Zone','Review','Irrigation','Lag','Minutes'])$(name).addEventListener('input',render);
 async function load(file){
   const chosen=$('Zone').value;
   clear();const id=token;
   $('Status').textContent='Checking this channel…';
   try{
     let rows;
     if(file){
       if(file.size>6000000)throw Error('Select a CSV file no larger than 6 MB.');
       rows=csv(await file.text());
     }else{
       sample=sample||window.atlasFiles?.[example]||await fetch(example).then(r=>{if(!r.ok)throw Error('Example unavailable.');return r.json()});
       rows=sample.readings;
     }
     if(id!==token)return;
     data=prepare(rows);
     source=file?'Local file · unverified':'Lake Maumelle · USGS 072632996';
     $('Zone').value=file?chosen:sample.timezone;
     $('CSV').hidden=!sample;
     render();
   }catch(e){if(id===token)$('Status').textContent=e.message}
 }
 $('Demo').onclick=()=>{$('File').value='';load(null)};
 $('File').onchange=e=>{
   const f=e.target.files[0];
   if(f)load(f);
   e.target.value='';
 };
 $('CSV').onclick=()=>{
   if(sample)download('AlgaDoc-USGS-072632996.csv','text/csv','utc,rfu\n'+sample.readings.map(([t,v])=>iso(t*60)+','+v).join('\n')+'\n');
 };
})();
