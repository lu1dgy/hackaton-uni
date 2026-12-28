'use strict';
const assert=require('node:assert/strict');
const m=require('../design/globe/AlgaDoc-bloom-model.js');
const b=require('../design/globe/assets/AlgaDoc-bloom.json');
const ocean=require('../design/globe/assets/AlgaDoc-bloom-sea.json');
const reference=require('../design/globe/assets/AlgaDoc-taxa.json');
const sites=Object.fromEntries(b.stations.map(s=>[s.id,s]));
assert.deepEqual(b.names,Object.fromEntries(Object.entries(reference).map(([k,t])=>[k,t.name])));
assert(Object.keys(b.names).length>=89);
assert.equal(b.stations.length,18);
const fit=(s,h=14,grid=null)=>m.run(s,b.names,h,b.asOf,grid);
const sum=a=>a.reduce((s,t)=>s+t,0);
let n=0;
for(const s of b.stations){
 for(const h of [7,14,30])for(const g of (ocean[s.id]?[null,ocean[s.id]]:[null])){
  if(g&&s.id==='pier'){assert.throws(()=>fit(s,h,g),/Insufficient training/); continue}
  const r=fit(s,h,g),z=r.stats;
  assert.equal(r.dates.length,z.test);
  assert.equal(z.afterLow.n+z.afterHigh.n,z.test);
  assert.equal(z.afterLow.positives+z.afterHigh.positives,z.positives);
  assert.equal(sum(z.bands.map(v=>v.n)),z.test);
  assert.equal(sum(z.bands.map(v=>v.positive)),z.positives);
  assert(z.brier>=0&&z.brier<=1);
  const errors=[];
  for(const date of r.dates){
   const p=r.predict(date),o=p.observed;
   assert(p.probability>=0&&p.probability<=1&&p.release<=date);
   assert.equal(new Date(date).getUTCDay(),1);
   assert(m.day(date)-m.day(p.sample)<=21);
   assert.equal(m.day(p.start)-m.day(date),h);
   assert(o.date>=p.start&&o.date<=p.end);
   assert.equal(o.high,o.value>r.threshold);
   if(p.composition){
    assert(Math.abs(1-sum(p.composition.values))<1e-8);
    assert.equal(p.composition.dates.length,12);
    assert(p.composition.dates.every(d=>d<s.test));
   }
   if(g){
    assert.equal(m.day(p.gridDate)+3,m.day(date));
    assert.equal(p.factors.filter(f=>['gridTemp','east','north'].includes(f.key)&&Number.isFinite(f.contribution)).length,3);
   }
   errors.push((p.probability-Number(o.high))**2);n++;
  }
  assert(Math.abs(sum(errors)/errors.length-z.brier)<1e-12);
 }
}
const lake=fit(sites.kinneret),coast=fit(sites.hamp10);
assert.equal(lake.predict(b.asOf),null);
assert.equal(lake.stats.test,146);assert.equal(lake.stats.afterLow.positives,9);assert.equal(lake.stats.mixture.namedMatches,13);
assert.equal(coast.stats.mixture.matches,19);
function peak(codes,values){return codes[values.indexOf(Math.max(...values))]}
for(const [r,date,a,pred,obs] of [[lake,'2012-03-26',97,'F01','F01'],[coast,'2012-08-06',75,'M31','M32']]){
 const p=r.predict(date);
 assert.equal(Math.round(p.probability*100),a); assert(p.observed.high);
 assert.equal(peak(r.codes,p.composition.values),pred);assert.equal(peak(r.codes,p.observed.shares),obs);
}
// Perturb only unavailable observations. Diagnostic test results may change, forecasts must stay fixed.
const issue='2012-03-26',changed=structuredClone(sites.kinneret);
for(const row of changed.rows)if(row[0]>'2012-03-24'){row[1]=1;row.fill(0,2);row[changed.columns.indexOf('other')]=1}
const replay=fit(changed).predict(issue),original=lake.predict(issue);
assert.deepEqual(replay.composition,original.composition);assert.equal(replay.probability,original.probability);
assert.notEqual(replay.observed.high,original.observed.high);
const river=fit(sites.freeport).predict('2023-03-13');
assert.equal(river.composition,null);
for(const key of ['water','velocity','fdom'])assert(river.factors.find(f=>f.key===key)?.n>50);
assert(fit(sites.boca).predict(b.asOf).factors.find(f=>f.key==='speed').contribution===null);
assert.throws(()=>fit(sites.boca,14,ocean.nokomis),/same site/);
assert.throws(()=>lake.predict('2006-12-31'),/evaluation/);
assert.throws(()=>m.day('2026-02-29'),/valid date/);
assert.throws(()=>fit(sites.boca,15),/Unsupported/);
// Operator files use their own labels and report dates. Check a taxon absent from every demonstration.
const additional=Object.keys(b.names).find(k=>!b.stations.some(s=>s.columns.includes(k)||s.species===k));
const lines=['date,available,bloom,east,'+additional+',other'];
for(let j=0;j<158;j++){
 const t=m.day('2021-01-04')+j*7;
 lines.push([m.iso(t),m.iso(t+4),j%3===0?1:0,-.12,j%3===0?20:2,1].join(','));
}
const parse=text=>m.fromCSV(text,b.names,'sea','Test Station','2023-01-01','local survey',b.asOf);
const csv=lines.join('\n'),local=fit(parse(csv));
assert.equal(local.codes[0],additional);assert.equal(local.threshold,.5);
assert.equal(local.predict('2023-01-02').sample,'2022-12-26');
assert.throws(()=>parse(csv.replace('20,1','20,')),/Incomplete/);
assert.throws(()=>parse(csv.replace('2021-01-08','2021-01-01')),/dates/);
assert.throws(()=>parse(csv.replace('2021-01-08','2030-01-01')),/dates/);
assert.throws(()=>fit(parse(csv+'\n'+lines.at(-1))),/duplicate/);
assert.equal(fit(parse(csv.replace(/,east,.*$/m,'').split('\n').map(v=>v.split(',').slice(0,3).join(',')).join('\n'))).codes.length,0);
console.log('AlgaDoc checks passed for',n,'predictions, 18 stations, 3 windows, paired surface trials, delayed reports and local CSV.');
