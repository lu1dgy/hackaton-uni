// node --test tests/AlgaDoc-transport.cjs
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {forecast, travel, hydroRoute, examples} = require('../design/globe/AlgaDoc-transport.js');

// Synthetic samples and velocities are used only here. 86.4 km at 1 m/s takes one day.
const reach = {kind:'river', from:'A', to:'B', km:86.4, min_ms:1, max_ms:1,
  date:'2024-02-28', source:'Test hydraulics'};
const sample = {as_of:'2024-02-28', observed:'2024-02-28', source:'Test lab',
  indicator:'DOC', mg_l:5, baseline_mg_l:2, flow_m3s:10, reaches:[reach]};
const run = patch => forecast({...sample,...patch});

test('cumulative travel time and UTC interval at each stop over a leap day', () => {
  const reaches = [reach, {...reach, from:'B',to:'C', km:259.2, min_ms:0.25, max_ms:0.5}];
  const original = structuredClone(reaches);
  const out = run({reaches});
  assert.equal(out.status,'scenario');
  assert.deepEqual(out.gaps,[]);
  assert.deepEqual(out.stops.map(r => [r.to,r.days_min,r.days_max]), [['B',1,1],['C',7,13]]);
  assert.equal(out.stops[0].arrival_start,'2024-02-29');
  assert.equal(out.arrival_start,'2024-03-06');
  assert.equal(out.arrival_end,'2024-03-12');
  assert.equal(out.week_1,true);
  assert.equal(out.week_2,true);
  assert.deepEqual(reaches, original);
});

test('weeks use issue date, travel uses sample date, fractional days include an unknown sample hour', () => {
  for (const [days,w1,w2] of [[1,false,false],[2,true,false],[8,true,false],[8.2,true,true],
    [9,false,true],[15,false,true],[16,false,false]]) {
    const out = run({as_of:'2024-02-29', reaches:[{...reach,km:days*86.4}]});
    assert.deepEqual([out.week_1,out.week_2],[w1,w2],String(days));
  }
});

test('organic excess is measured at source only, missing values and zero are distinct', () => {
  const out = run({});
  assert.equal(out.excess_mg_l,3);
  assert.equal(out.excess_kg_day,2592);
  assert.equal(run({baseline_mg_l:null}).excess_mg_l,null);
  assert.equal(run({baseline_mg_l:null}).excess_kg_day,null);
  assert.equal(run({flow_m3s:null}).excess_kg_day,null);
  assert.equal(run({flow_m3s:null}).excess_mg_l,3);
  assert.equal(run({mg_l:0}).excess_kg_day,0);
  assert.equal(run({baseline_mg_l:0}).excess_mg_l,5);
  assert.equal(run({baseline_mg_l:6}).excess_mg_l,0);
  for (const indicator of ['POC','TOC']) assert.ok(run({indicator}).warnings.some(s => /Particles/.test(s)));
  assert.equal(run({indicator:'TOC',mg_l:30}).arrival_end,out.arrival_end);
  assert.equal('probability' in out,false);
  assert.equal('mg_l' in out.stops[0],false);
  assert.equal('excess_kg_day' in out.stops[0],false);
});

test('missing source, missing sample, zero discharge and missing route never imply a negative result', () => {
  for (const patch of [{source:' '},{observed:null},{as_of:null},{indicator:'COD'},
    {mg_l:null},{flow_m3s:0},{reaches:[]},{reaches:null}]) {
    const out = run(patch);
    assert.equal(out.status,'unavailable');
    assert.ok(out.gaps.length);
    assert.deepEqual([out.arrival_start,out.arrival_end,out.week_1,out.week_2],[null,null,null,null]);
    assert.deepEqual(out.stops,[]);
  }
});

test('a broken, closed, unknown, reversed, tidal or impounded reach stops the path', () => {
  for (const patch of [{to:'A'},{from:'x'},{to:'B'},{km:0},{min_ms:0},{max_ms:null},
    {source:null},{date:''},{kind:'lake'},{kind:'dam'},{kind:'reservoir'},{kind:'delta'},{kind:'tide'},{kind:null}]) {
    const out = run({reaches:[reach, {...reach,from:'B',to:'C',...patch}, {...reach,from:'C',to:'D'}]});
    assert.equal(out.status,'unavailable',JSON.stringify(patch));
    assert.equal(out.stops.length,1);
    assert.equal(out.stops[0].arrival_end,'2024-02-29');
    assert.deepEqual([out.days_min,out.days_max,out.week_1,out.week_2],[null,null,null,null]);
    assert.equal(out.arrival_end,null);
    assert.ok(out.gaps.length > 0);
  }
});

test('reject future data, impossible dates, swapped speeds and invalid numbers', () => {
  for (const patch of [{observed:'2024-02-29'},{observed:'2024-02-30'},{observed:'2023-02-29'},
    {as_of:'2024'},{flow_m3s:-1},{mg_l:true},{mg_l:'3'},{baseline_mg_l:NaN},
    {mg_l:Number.MAX_VALUE}]) assert.throws(() => run(patch),RangeError);
  for (const patch of [{km:-1},{km:Infinity},{km:1e15},{min_ms:2},{min_ms:-1},{min_ms:1e-100},
    {date:'2024-02-29'},{date:'2024-02-31'},{date:'2025'}])
    assert.throws(() => run({reaches:[{...reach,...patch}]}),RangeError);
});

test('reference routes contain only hydraulics and reproduce USGS times within rounding', () => {
  const [nile,ohio] = examples;
  const local = travel(nile.reaches);
  assert.equal(local.km,8.6);
  assert.ok(Math.abs(local.days_min*24 - 3.79)<0.01);
  assert.ok(Math.abs(local.days_max*24 - 9.56)<0.01);
  // USGS Circular 439, p. 8, table 4. Published totals rounded per reach.
  const river = travel(ohio.reaches);
  assert.equal(river.stops.length,4);
  assert.ok(Math.abs(river.days_min*24 - 154)<1);
  assert.ok(Math.abs(river.days_max*24 - 285)<1);
  assert.deepEqual(river.stops.map(s => s.to),['Bellaire','Parkersburg','Huntington','Cincinnati']);
  for (const example of examples) {
    assert.equal(forecast(example).status,'unavailable');
    assert.equal(travel(example.reaches).arrival_start,null);
    assert.ok(run({reaches:example.reaches}).warnings.some(s => /Historical/.test(s)));
  }
});

test('HydroRIVERS joins in downstream order only. Discharge cannot fill in a missing velocity.', () => {
  const rows = [3,1,2].map(i => ({...reach, HYRIV_ID:10000000+i, NEXT_DOWN:i===3?0:10000001+i,
    LENGTH_KM:86.4*i, DIS_AV_CMS:500}));
  const reaches = hydroRoute(rows,'10000001',10000003);
  assert.deepEqual(reaches.map(r => r.from),['10000001','10000002','10000003']);
  assert.equal(run({reaches}).days_min,6);
  assert.equal(travel(hydroRoute(rows,10000003,10000003)).days_min,3);
  delete rows[2].min_ms;
  assert.equal(travel(hydroRoute(rows,10000001,10000003)).status,'unavailable');
  assert.throws(() => hydroRoute(rows,10000003,10000001),RangeError);
  assert.throws(() => hydroRoute(rows.slice(0,2),10000001,10000003),/connection/);
  assert.throws(() => hydroRoute([...rows,rows[0]],10000001,10000003),/Ambiguous/);
  rows[2].NEXT_DOWN = 10000001;
  assert.throws(() => hydroRoute(rows,10000001,10000003),/Cycle/);
});
