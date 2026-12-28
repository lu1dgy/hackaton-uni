'use strict';
// The compact outlook reads the same issued probabilities as the full globe. Species estimates require paired, local high weeks.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const dir=path.resolve(__dirname,'../design/globe');
const read=f=>fs.readFileSync(path.join(dir,f),'utf8');
const assets=Object.fromEntries(['outlook','bloom','bloom-evidence','occurrences','taxa','species'].map(name=>{
 const file='assets/AlgaDoc-'+name+'.json';return [file,JSON.parse(read(file))];
}));
const book=assets['assets/AlgaDoc-outlook.json'],catalogue=assets['assets/AlgaDoc-taxa.json'];
const clock=Date.parse(book.issued+'T12:00:00Z');
class Issued extends Date{constructor(...args){super(...(args.length?args:[clock]))}}
const api=vm.runInNewContext(read('AlgaDoc-algae.js')+'\nAlgaDocAlgae',{window:{atlasFiles:assets},location:{protocol:'file:'},Date:Issued});
(async()=>{
 const evidence=assets['assets/AlgaDoc-bloom-evidence.json'],series=assets['assets/AlgaDoc-bloom.json'];
 const db=assets['assets/AlgaDoc-species.json'];
 const names=Object.fromEntries(Object.entries(catalogue).map(([k,v])=>[k,v.name]));
 assert.equal(db.issued,book.issued);
 assert.equal(db.radius,api.rules.radius);
 assert.equal(new Set(db.stations.map(s=>s.id)).size,db.stations.length);
 const byLake=new Map();
 for(const station of db.stations){
   if(station.lakeId){
     assert(book.catalogue[station.lakeId]);
     if(!byLake.has(station.lakeId))byLake.set(station.lakeId,station.id);
   }
   const v=api.stationEstimate(station,db.issued,names);
   assert(v.list.length>0&&v.site===station.id);
   assert.equal(api.stationEstimate(station,db.issued,names,'2099-12-31'),null);
   assert.equal(api.stationEstimate(station,db.issued,names,'2001-01-01'),null);
   assert.equal(api.stationEstimate(station,db.issued,{}),null);
   const short={...station,windows:station.windows.map(w=>({...w,high:{...w.high,n:2}}))};
   assert.equal(api.stationEstimate(short,db.issued,names).elevated,false);
   for(const w of v.windows){
     assert.equal(Date.parse(w.start)-Date.parse(db.issued),w.lead*86400000);
     for(const g of [w.season,w.high].filter(Boolean)){
       assert(g.n>=api.rules.weeks&&g.seasons>=api.rules.seasons&&g.seasons<=g.n);
       for(const e of g.estimates){
         assert(e.hits>=api.rules.positiveSeasons&&e.hits<=g.n);
         assert(e.low<=e.chance&&e.chance<=e.high);
         assert.equal(e.name,catalogue[e.code].name);
       }
     }
     if(w.signal)assert(w.signal.hits<=w.signal.n&&w.signal.chance>=0&&w.signal.chance<=1);
     if(w.high&&w.signal)assert.equal(w.high.n,w.signal.hits);
   }
 }
 let dated=0,paired=0,checked=0,both=0,available=0;
 for(const [id,row] of Object.entries(book.catalogue)){
   const v=await api.lake({lakeId:id});
   assert.equal(v.id,Number(id));
   assert.equal(v.local?.site,byLake.get(Number(id)));
   if(v.local){
     assert(api.compact(v).includes('?site='+v.local.site));
     if(!v.hasForecast&&v.local.hasSignal)assert(api.compact(v).includes('Seasonal chance of high'));
   }
   for(const [i,w] of v.windows.entries()){
     assert.equal(w.lead,[14,30][i]);
     assert.equal(w.probability,row[9+i]==='ok'?row[7+i]:null,'Wrong lake or window '+id);
     assert.equal(Date.parse(w.start)-Date.parse(book.issued),w.lead*86400000);
   }
   if(v.hasForecast)available++;
   if(v.windows.every(w=>w.probability!==null))both++;
   if(v.candidates.length)paired++;
   for(const w of v.windows){
     if(w.check){
       checked++;
       assert(['atmosphere','season','olci'].includes(w.mode));assert(!w.adjusted);
       const test=evidence.checks[w.source][w.mode][w.lead];
       assert.equal(test.period,w.check.period);
       if(w.mode==='season')assert.equal(w.check.gap,w.source==='Lakes_cci'?1458:727);
       assert(w.probability*100>=w.check.low&&w.probability*100<=w.check.high);
       assert(w.check.n>=api.rules.minimumChecks);
       assert.equal(w.check.accuracy,w.probability>=.5?w.check.rate:1-w.check.rate);
     }
     if(!w.composition)continue;
     const m=w.composition;
     assert.equal(evidence.lakes[id].station,m.station);
     assert(m.sampleCount>=api.rules.weeks&&m.seasons>=api.rules.seasons);
     assert.equal(new Set(m.records.map(r=>r.start)).size,m.sampleCount);
     for(const r of m.records)assert(r.date<v.issued&&r.median>w.threshold);
     for(const t of m.estimates){
       assert.equal(t.name,catalogue[t.code].name);
       assert(t.low<=t.chance&&t.chance<=t.high);
     }
   }
   if(!evidence.lakes[id])assert.equal(v.candidates.length,0);
   const past=v.past;
   if(!past)continue;
   assert(past.last<=book.issued);
   for(const item of past.items)assert.equal(item.name,catalogue[item.code].name);
   if(past.station){
     const source=assets['assets/AlgaDoc-bloom.json'].stations.find(s=>s.id===past.station);
     assert.equal(source.lakeId,v.id);
     for(const item of past.items)assert(item.n>0&&item.n<=past.n);
   }else{
     const local=assets['assets/AlgaDoc-occurrences.json'].lakes[id];
     for(const item of past.items)assert(local.some(r=>r[0]===past.last&&r[1]===item.code));
     ++dated;
   }
 }
 const card=book.examples[1414],lake=await api.lake({lakeId:1414});
 const st=series.stations.find(s=>s.lakeId===1414),first=lake.windows[0];
 for(const [value,label] of [[null,'No estimate'],[0,'Unlikely'],[.45,'Leans no'],[.5,'Even odds'],[.55,'Leans yes'],[.7,'Likely']])assert.equal(api.classify(value).text,label);
 const bin={n:130,rate:.3,low:20,high:40};
 assert.equal(api.performance(.34,bin).accuracy,.7);
 assert.equal(api.performance(.33,{...bin,n:29}),null);
 assert.equal(api.performance(.47,{...bin,low:40,high:60}),null);
 assert.equal(api.performance(.5,{...bin,low:50,high:60}),null);
 assert.equal(api.calibration({...first,adjusted:true},evidence),null);
 assert.equal(api.calibration({...first,mode:'season'},evidence).gap,1458);
 assert.equal(api.calibration({...first,mode:'level'},evidence),null);
 assert.equal(api.calibration({...first,mode:'atmosphere',source:'GLCD250-MOD',lead:30},evidence),null);
 assert.equal(api.calibration({...first,mode:'atmosphere',source:'GLCD250-MOD',lead:14},evidence).period,'2023–24');
 assert.equal(api.calibration({...first,source:'Other'},evidence),null);
 const compare=(w,s,e=evidence)=>api.participation(w,book.issued,s,series.names,e,1414);
 assert.equal(compare(first,{...st,lakeId:1261}),null);
 assert.equal(compare(first,{...st,rows:st.rows.slice(-9)}),null);
 assert.equal(compare(first,{...st,rows:st.rows.map(r=>r.map((x,i)=>i===1?x*2:x))}),null);
 assert.equal(compare({...first,probability:null},st),null);
 assert.equal(compare({...first,threshold:Infinity},st),null);
 assert.equal(compare({...first,source:'Other'},st),null);
 assert.equal(compare({...first,end:first.start},st),null);
 assert.equal(compare(first,st,{...evidence,lakes:{}}),null);
 assert.equal(api.fromOutlook(1414,book,{...card,windows:[{...card.windows[0],start:'2012-01-01'}]}).hasForecast,false);
 if(book.issued==='2026-12-28'){
   assert.equal(paired,1);
   assert.equal(lake.candidates.length,2);
   for(const [i,[n,seasons,accuracy]] of [[13,6,80],[17,7,58]].entries()){
     const w=lake.windows[i];assert.equal(w.composition.sampleCount,n);
     assert.equal(w.composition.seasons,seasons);assert.equal(Math.round(w.check.accuracy*100),accuracy);
   }
   for(const [code,expected] of Object.entries({F07:[61,52],F01:[50,62]})){
     const t=lake.candidates.find(t=>t.code===code);
     assert.deepEqual(Array.from(t.forecasts,f=>Math.round(f.chance*100)),expected);
   }
   const duplicate=st.rows.flatMap(r=>[r,r]);
   assert.equal(compare(first,{...st,rows:duplicate}).sampleCount,13);
   assert(!api.compact(lake).includes('Historical replay'));
   evidence.asOf='2000-01-01';
   assert.equal((await api.lake({lakeId:1414})).candidates.length,0);
   evidence.asOf=series.asOf;
 }
 console.log('Forecasts',available,'both leads',both,'with species',paired,'checked horizons',checked);
 assert.equal(api.fromOutlook(1414,book,{...card,replay:true}),null);
 assert.equal(api.fromOutlook(1261,book,card),null);
 assert.equal(api.fromOutlook(1414,book,card,'2012-01-01'),null);
 const expired=api.fromOutlook(1414,book,card,'2099-12-31');
 assert.equal(expired.latest,null);assert.equal(expired.hasForecast,false);
 assert.equal(await api.lake({lakeId:999999999}),null);
 assert.equal(dated,Object.keys(book.taxon_by_lake).length);
 console.log('AlgaDoc checked',Object.keys(book.catalogue).length,'lake outlooks,',dated,'local occurrence series,',Object.keys(catalogue).length,'reference taxa');
})().catch(e=>{console.error(e);process.exitCode=1});
