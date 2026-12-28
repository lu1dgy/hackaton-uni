// Synthetic measurements here are fixtures, never site defaults.
'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {assess}=require('../design/globe/AlgaDoc-intake.js');
const {outlook}=require('../design/globe/AlgaDoc-transport.js');
const date='2026-06-17';
const input={date,plant:'ro',stage:'cartridge',intake:'test A',procedure:'fixture',source:'fixture report',
  drop_kpa:8,drop_trigger:10,flow_m3h:5,comparable:true,due:'2026-06-22',
  raw_ntu:2,post_ntu:0.2,post_trigger:0.4,sdi15:1.1,sdi_trigger:2.5};
const run=patch=>assess({...input,...patch},date);
test('measured cell and colony distributions stay separate from service decisions',()=>{
  const a=run({opening:20,cell50:3,cell90:6,colony50:20,colony90:80});
  assert.equal(a.status,'below_triggers');
  assert.equal(a.sizes.cell.d90_vs_opening,'below');
  assert.equal(a.sizes.colony.d50_vs_opening,'at');
  assert.equal(a.sizes.colony.d90_vs_opening,'above');
  assert.equal(a.turbidity_reduction_pct,90);
  assert.equal(a.clogging_probability,null);
  assert.equal(run({raw_ntu:0}).turbidity_reduction_pct,null);
  assert.equal(run({post_ntu:4}).turbidity_reduction_pct,-100);
  assert.equal(run({}).sizes.cell.d50_um,null);
  assert.equal(run({cell90:10}).sizes.cell.d90_vs_opening,null);
});
test('only an applicable trigger or scheduled date supports replacement review',()=>{
  assert.equal(run({due:date,drop_kpa:null}).status,'replacement_review');
  assert.equal(run({drop_kpa:10}).status,'replacement_review');
  for(const patch of [{procedure:''},{comparable:false},{flow_m3h:null},{flow_m3h:0},{drop_trigger:null}]){
    const result=run({drop_kpa:11,...patch});
    assert.equal(result.status,'incomplete');
    assert.equal(result.flags.delta_p,null);
  }
  assert.equal(run({drop_kpa:11,date:'2026-06-10'}).status,'historical');
  for(const stage of ['media','screen','membrane']){
    const a=run({drop_kpa:11,due:null,stage});
    assert.equal(a.status,'service_review');
    assert.doesNotMatch(a.action,/replacement/);
  }
});
test('filtrate and RO feed checks are distinct from cartridge pressure',()=>{
  for(const patch of [{post_ntu:0.4},{sdi15:3}]){
    const a=run(patch);
    assert.equal(a.status,'pretreatment_review');
    assert.equal(a.flags.delta_p,false);
  }
  assert.equal(run({sdi15:null}).status,'incomplete');
  const treated=run({plant:'drinking',sdi15:null,sdi_trigger:null});
  assert.equal(treated.status,'below_triggers');
  assert.equal(treated.flags.ro_feed,null);
  assert.equal(treated.water_safety,null);
});
test('invalid or mismatched records fail closed',()=>{
  for(const patch of [{date:'2026-06-18'},{date:'2026-02-31'},{intake:' '},{source:''},{stage:'bad'},{sdi15:7},
      {raw_ntu:NaN},{opening:0},{cell50:4,cell90:3},{colony90:25,colonies_ml:0},{stage:'media'},
      {plant:'drinking'},{drop_kpa:-1},{drop_trigger:0},{flow_m3h:Infinity}])assert.throws(()=>run(patch));
});
test('only a verified receiving lake can align with its own forecast weeks',()=>{
  const card={lake_id:12,issued:date,windows:[
    {lead:14,status:'ok',start:'2026-07-01',end:'2026-07-07',probability:.33,ensemble:{temperature_2m_mean:{p10_p50_p90:[1,2,3]}}},
    {lead:30,status:'no_history',start:'2026-07-17',end:'2026-07-23'}]};
  const sample={as_of:date,observed:date,source:'test',indicator:'DOC',mg_l:6,baseline_mg_l:3,flow_m3s:10,
    reaches:[{from:'A',to:'B',km:604.8,kind:'river',date,source:'test',min_ms:.5,max_ms:1}],inlet_lake_id:12};
  const a=outlook(sample,card);
  assert.deepEqual(a.sampling_window,{from:'2026-06-24',through:'2026-07-01',at:'B'});
  assert.deepEqual(a.weeks.map(w=>w.arrival_overlap_days),[1,0]);
  assert.equal(a.weeks[0].review_jointly,true);
  assert.equal(a.weeks[0].chlorophyll_probability,.33);
  assert.equal(a.weeks[0].air_2m_c,2);
  assert.equal(a.weeks[1].chlorophyll_probability,null);
  assert.equal(a.probability_adjusted,false);
  for(const patch of [{lake_id:21},{issued:'2026-06-18'},{replay:true}])assert.deepEqual(outlook(sample,{...card,...patch}).weeks,[]);
  assert.equal(outlook({...sample,baseline_mg_l:null},card).sampling_window,null);
  assert.equal(outlook({...sample,observed:'2026-04-01'},card).sampling_window,null);
  assert.equal(outlook({...sample,mg_l:3},card).weeks[0].review_jointly,false);
  assert.equal(outlook({...sample,flow_m3s:0},card).weeks.length,0);
});
test('follow-up uses comparable lake means, deduplicates dates and excludes future readings',()=>{
  const card={lake_id:12,issued:date};
  const sample={as_of:date,observed:'2026-05-29',source:'test',indicator:'DOC',mg_l:6,baseline_mg_l:3,
    reaches:[{from:'A',to:'B',km:86.4,kind:'river',date:'2026-05-29',source:'test',min_ms:1,max_ms:1}],inlet_lake_id:12};
  const rows=[['2026-05-24',6,10,2],['2026-05-24',4,10,32],['2026-05-25',5,10,4],
    ['2026-05-30',8,10,9],['2026-05-31',2,10,7],['2026-06-01',7,10,5],['2026-06-05',6,10,8],
    ['2026-06-10',4,10,1],['2026-06-11',8,10,301]];
  const archive={issued:date,product:'Sentinel-3 OLCI CHL_NN',lakes:{12:rows,13:[['2026-05-29',9,10,60]]}};
  const r=outlook(sample,card,archive).follow_up;
  assert.equal(r.before.n,2);assert.equal(r.before.median_mg_m3,3);
  assert.equal(r.during.n,1);assert.equal(r.during.median_mg_m3,null);
  assert.equal(r.after[0].change_mg_m3,3.5);
  assert.equal(r.after[1].change_mg_m3,null);
  assert.equal(outlook(sample,{...card,lake_id:13},archive).follow_up,null);
  assert.equal(outlook(sample,card,{...archive,issued:'2026-06-30'}).follow_up.before.n,0);
  const earlier=outlook({...sample,as_of:'2026-06-07'},{...card,issued:'2026-06-07'},{...archive,issued:'2026-06-07'});
  assert.equal(earlier.follow_up.after[0].n,1);
  rows.push(['2026-06-07',6,11,1]);
  assert.equal(outlook(sample,card,archive).follow_up.after[0].change_mg_m3,null);
});
test('screened archive maps to actual lake IDs, unique UTC dates and published coverage rules',()=>{
  const archive=require('../design/globe/assets/AlgaDoc-transit-observations.json');
  const atlas=require('../design/globe/assets/AlgaDoc-outlook.json');
  assert.equal(archive.issued,atlas.issued);
  for(const [id,rows] of Object.entries(archive.lakes)){
    assert.ok(atlas.catalogue[id]);
    let last='';
    for(const [d,n,total,x] of rows){
      assert.ok(last<d&&d<=archive.through&&n>=Math.max(3,.25*total)&&n<=total&&x>=.01&&x<=300);
      last=d;
    }
  }
});
