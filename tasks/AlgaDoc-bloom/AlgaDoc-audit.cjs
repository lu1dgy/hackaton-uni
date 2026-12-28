'use strict';
// Write scores and matched-week predictions directly from the browser implementation.
const fs=require('node:fs'),path=require('node:path');
const lib=require('../../design/globe/AlgaDoc-bloom-model.js');
const book=require('../../design/globe/assets/AlgaDoc-bloom.json');
const grid=require('../../design/globe/assets/AlgaDoc-bloom-sea.json');
const output=path.resolve(process.argv[2]||__dirname);
fs.mkdirSync(output,{recursive:true});
function write(name,rows){
 const fmt=n=>typeof n==='number'?Number(n.toFixed(7)):n??'';
 const field=n=>'"'+String(fmt(n)).replaceAll('"','""')+'"';
 fs.writeFileSync(path.join(output,'AlgaDoc-'+name+'.csv'),rows.map(r=>r.map(field).join(',')).join('\n')+'\n');
}
const scores=[['site','name','medium','series','lead_days','test_start','threshold_gt','units','train_weeks','train_high','test_weeks','test_high','missing_weeks','brier','season_brier','persistence_brier','same_weeks_local_brier','same_weeks_temperature_brier','high_with_shares','leader_matches','named_leaders','named_matches','share_error','mean_share_error','snapshot','source','grid_source','after_low_n','after_low_high','after_low_brier','after_low_season','after_high_n','after_high_high','after_high_brier','after_high_season','status']];
const weeks=[['site','series','lead_days','issued','last_input','grid_date','window_start','window_end','probability','season','sample','observed','high','predicted_leader_if_high','observed_leader_if_high','previous_reading','previous_high']];
const top=(codes,a)=>{if(!a)return null;const j=a.indexOf(Math.max(...a));return j===a.lastIndexOf(a[j])?codes[j]:'tie'};
for(const s of book.stations){
 for(const h of [7,14,30])for(const surface of grid[s.id]?[null,grid[s.id]]:[null]){
  const scope=surface?'HYCOM':'standard',info=[s.id,s.name,s.medium,scope,h,s.test];
  let r;
  try{r=lib.run(s,book.names,h,book.asOf,surface)}
  catch(e){
    if(!surface||!e.message.startsWith('Insufficient training'))throw e;
    scores.push([...info,s.threshold,s.unit,...Array(17).fill(null),s.url,surface.url,...Array(8).fill(null),e.message]);continue;
  }
  const z=r.stats,c=z.mixture||{};
  scores.push([...info,r.threshold,s.unit,z.train,z.events,z.test,z.positives,z.missing,z.brier,z.season,z.persistence,z.localOnly,z.withTemperature,c.n,c.matches,c.namedTotal,c.namedMatches,c.error,c.reference,!surface&&lib.canEstimate(z)?r.predict(book.asOf)?.probability:null,s.url,surface?.url,...[z.afterLow,z.afterHigh].flatMap(g=>[g.n,g.positives,g.brier,g.season]),'scored']);
  for(const date of r.dates){
    const p=r.predict(date),o=p.observed;
    weeks.push([s.id,scope,h,date,p.sample,p.gridDate,p.start,p.end,p.probability,p.season,o.date,o.value,Number(o.high),top(r.codes,p.composition?.values),o.high?top(r.codes,o.shares):null,p.signal,Number(p.signal>r.threshold)]);
  }
 }
}
for(const h of [7,14,30]){
 const a=scores.filter(r=>r[4]===h&&r[3]==='standard'),o=scores.filter(r=>r[4]===h&&r[3]==='HYCOM'&&r.at(-1)==='scored');
 console.log('D+'+h, 'standard beats season', a.filter(r=>r[13]<r[14]).length,'/',a.length,'current beats temperature',o.filter(r=>r[13]<r[17]).length,'/',o.length);
}
if(scores.some(r=>r.length!==scores[0].length))throw Error('Unexpected field count');
write('scores',scores);write('weeks',weeks);
