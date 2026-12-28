// Independent check of the AlgaDoc browser replay against the frozen Python event logs.
'use strict';
const assert=require('node:assert/strict');
const sensor=require('../design/globe/AlgaDoc-sensor.js');
const asset=name=>require('../design/globe/assets/AlgaDoc-'+name+'.json');
const archive=asset('sensor'),schedule=asset('schedule'),timing=asset('intake').timing;
const ref=timing.sites[timing.primary],input=sensor.prepare(archive.readings);
assert.equal(schedule.series,archive.series);
assert.equal(schedule.input_sha256,archive.archive_sha256);
assert.equal(archive.readings.length,ref.reference_hours+ref.followup_hours);
assert.equal(input.meta.reference,ref.reference);
assert.equal(input.meta.p80,ref.p80);
let count=0;
for(const delay of [1,6]){
 const trials=ref['lag_'+delay];
 for(const [key,group] of Object.entries(schedule.cases[delay])){
   const review=key==='four'?key:Number(key);
   const target=key==='four'?trials.four:trials.by_hour[key];
   for(let slot=0;slot<24;slot++){
     const r=sensor.compare(input,{zone:archive.timezone,delay,review,irrigation_hour:slot,minutes:120});
     for(const k of ['requests','confirmed','false_requests','unverified'])assert.equal(r[k],ref[k]);
     for(const k of ['pairs','returned_below','unknown','earlier','tied','later','median_minutes'])assert.equal(r[k],target[k]);
     assert.deepEqual(Object.values(r.on_time),group.at_120_minutes[slot]);
     const pairs=r.events.filter(e=>e.outcome==='paired').map(e=>{
       const offset=t=>(Date.parse(t)-Date.parse(e.start_utc))/60000;
       return [e.start_utc,offset(e.request_utc),offset(e.routine_utc),offset(e.deadline_utc)];
     });
     assert.deepEqual(pairs,group.pairs.map(([t,a,b,d])=>[t,a,b,d[slot]]));
     count++;
   }
 }
}
assert.equal(count,1200);
for(const bad of ['utc,rfu\n2024-02-31T00:00:00Z,1','utc,rfu\n2024-02-28T00:01:00Z,2',
 'utc,rfu\n2024-02-28T00:00:00Z,-1','utc,rfu\n2024-02-28T00:00:00Z,NaN','utc,rfu\n2024-02-28T00:00:00Z,','x,y\n1,1'])assert.throws(()=>sensor.csv(bad));
assert.throws(()=>sensor.prepare([[1,1],[1,1]]),/Duplicate/);
assert.throws(()=>sensor.prepare([[1,1]]),/reference year/);
assert.throws(()=>sensor.prepare([[100000000000,1]]),/past UTC/);
const settings={zone:'UTC',delay:1,review:7,irrigation_hour:8,minutes:120};
assert.throws(()=>sensor.compare(input,{...settings,zone:'Unknown'}),/time zone/);
assert.throws(()=>sensor.compare(input,{...settings,minutes:0}),/schedule/);
// Fractional offsets, local daylight transitions and a third sample missing at the end.
const hour=s=>Date.parse(s)/3600000;
const test=(stamp,extra={})=>{
 const t=hour(stamp);
 const series={meta:{p80:1},values:new Map(Array.from({length:48},(_,i)=>[t+i,2])),last:t+47,events:[{t,status:'confirmed'}]};
 return sensor.compare(series,{...settings,...extra}).events[0];
};
assert.equal(test('2024-08-01T00:00:00Z',{zone:'Asia/Kathmandu'}).routine_utc,'2024-08-01T01:15:00Z');
assert.equal(test('2024-03-10T06:00:00Z',{zone:'America/Chicago',irrigation_hour:2}).deadline_utc,'2024-03-11T07:00:00Z');
assert.equal(test('2024-11-03T06:00:00Z',{zone:'America/Chicago',irrigation_hour:1}).deadline_utc,'2024-11-04T07:00:00Z');
const tail=hour('2025-01-01T12:00:00Z');
const rows=[...archive.readings.filter(([t])=>t<hour('2024-01-01T00:00:00Z')),
  ...Array.from({length:6},(_,i)=>[tail-6+i,1]),[tail,3],[tail+1,3]];
assert.equal(sensor.compare(sensor.prepare(rows),settings).unverified,1);
rows.splice(-4,1);
assert.equal(sensor.prepare(rows).events.length,0);
console.log('AlgaDoc sensor replay',count,'scenarios, all paired timestamps, local clocks and missing data verified');
