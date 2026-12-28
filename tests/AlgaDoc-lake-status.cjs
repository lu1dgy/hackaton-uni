'use strict';
// Exercise the production transport with deterministic readings. No writes to the live API.
const {chromium}=require('playwright'),assert=require('node:assert/strict');
const base=process.argv[2]||'http://127.0.0.1:57839/';
const labels={routine:'Routine',watch:'Watch',priority:'Priority',unknown:'Unknown'};
const ink={routine:'rgb(122, 215, 170)',watch:'rgb(242, 188, 111)',priority:'rgb(255, 128, 108)',unknown:'rgb(184, 200, 208)'};
const time=delta=>new Date(Date.now()+delta).toISOString();
function assessment(url,status,mode){
 const params=url.searchParams;
 const point={mode:'live',lat:+params.get('lat'),lon:+params.get('lon'),reservoir_id:params.get('reservoir_id')};
 const water={...point,source:'Test',available_at:time(-1200),observations:[{metric:'ndci',unit:'1',value:.13,observed_at:time(-1800000)}]};
 const weather={...point,source:'Test',available_at:time(-1700),forecast:[{for_time:time(3600000),wind_m_s:3,air_temp_c:10}]};
 const unavailable=mode==='no-weather';
 const result={...point,status,as_of:time(-50),valid_until:time(mode==='expired'?-1:mode==='short'?1200:900000),recheck_at:time(900000),
   reasons:['Test reading'],limitation:'Test',weather_mode:unavailable?'unavailable':'live',input_times:{water:water.available_at,weather:unavailable?null:weather.available_at},
   inputs:unavailable?{water}:{water,weather}};
 if(mode==='mixed')result.input_times.water=time(-50000);
 if(mode==='wrong-point')water.lon+=1;
 return result;
}
async function test(browser,width,height){
 const touch=width<500;
 const p=await browser.newPage({viewport:{width,height},isMobile:touch,hasTouch:touch,reducedMotion:'reduce'});
 const q=sel=>p.locator(sel);
 p.setDefaultTimeout(15000);
 const initial={kinneret:'routine',geneva:'unknown',garda:'priority',tahoe:'routine',baikal:'watch','hydrolakes-78':'routine','hydrolakes-18':'routine','hydrolakes-1698':'unknown'};
 let status='watch',mode='valid',requests=0;
 const errors=[],other=[];
 p.on('pageerror',e=>errors.push(e.message));
 await p.route('**/observations/**',async route=>{
   const url=new URL(route.request().url());
   if(url.pathname.endsWith('/status'))return route.fulfill({json:{enabled:true,risk:true,risk_snapshot:true}});
   if(url.pathname.endsWith('/risk')){
     assert.equal(url.searchParams.get('snapshot'),'1');
     const id=url.searchParams.get('reservoir_id');
     requests++;
     return route.fulfill({json:assessment(url,id==='baikal'?status:initial[id],id==='baikal'?mode:'valid')});
   }
   if(/\/(weather|water)$/.test(url.pathname)){
     other.push(url.pathname);
     return route.fulfill({status:503,json:{error:'Fixture has no split inputs'}});
   }
   return route.continue();
 });
 const check=async(id,expected)=>{
   const value=await p.evaluate(id=>{
     const s=exploreSites.find(s=>streams.reservoir(s)===id),dot=s.pin.querySelector('i');
     return {state:s.pin.dataset.state,colour:getComputedStyle(dot).backgroundColor,
       badge:s.item.querySelector('.badge')?.innerText,flag:getComputedStyle(s.pin.querySelector('.flag'),'::before').content,
       actual:monitor.assessment(s).status};
   },id);
   assert.deepEqual(value,{state:expected,colour:ink[expected],badge:labels[expected],flag:'none',actual:expected},id+' '+JSON.stringify(value));
 };
 try{
   await p.goto(base,{waitUntil:'domcontentloaded'});await q('#loading').waitFor({state:'hidden'});
   await p.waitForFunction(()=>exploreSites.every(s=>streams.currentRisk(s)));
   assert.equal(requests,8);assert.deepEqual(other,[]);
   for(const [id,expected] of Object.entries(initial))await check(id,expected);
   const rows=()=>q('#list .site b').allTextContents();
   assert.deepEqual(await rows(),['Lake Kinneret','Lake Garda','Lake Tahoe','Lake Baikal','Lake Titicaca']);
   assert.equal(await q('#list [data-state=unknown],.lake-pin[data-state=unknown]:visible').count(),0);
   await q('#compareBtn').click();
   assert.equal(await q('#comparison tbody tr').count(),5);
   assert.equal(await q('#comparison [data-state=unknown]').count(),0);
   await q('#closeCompare').click();
   await q('#query').fill('Geneva');await q('#matches button').first().waitFor();
   await q('#clear').click();
   const refresh=async(next,scenario='valid')=>{
     status=next;mode=scenario;
     await p.evaluate(()=>streams.refresh(data.find(s=>s.id==='baikal'),null,true));
   };
   await q('#list button').filter({hasText:'Baikal'}).click();await q('#tag').waitFor();
   for(const [next,scenario] of [['watch','valid'],['priority','valid'],['watch','no-weather'],['routine','valid'],['unknown','valid']]){
     await refresh(next,scenario);await check('baikal',next);
     assert.equal(await q('#tag').innerText(),labels[next]);
     assert.equal(await q('#tag').evaluate(el=>getComputedStyle(el,'::before').backgroundColor),ink[next]);
     assert.equal(await q('#status').getAttribute('data-state'),next);
   }
   await q('#back').click();await q('#detail').waitFor({state:'hidden'});
   assert.deepEqual(await rows(),['Lake Kinneret','Lake Garda','Lake Tahoe','Lake Titicaca','Lake Malawi']);
   await refresh('priority','short');await check('baikal','priority');
   await p.waitForFunction(()=>data.find(s=>s.id==='baikal').pin.dataset.state==='unknown');
   for(const fault of ['mixed','expired','wrong-point']){
     await refresh('priority',fault);
     assert.equal(await p.evaluate(()=>streams.currentRisk(data.find(s=>s.id==='baikal'))),null);
     assert.equal(await q('.lake-pin').filter({hasText:'Baikal'}).getAttribute('data-state'),'unknown');
   }
   await refresh('watch');await check('baikal','watch');
   await p.context().setOffline(true);
   await p.waitForFunction(()=>data.every(s=>s.pin.dataset.state==='unknown'));
   assert.deepEqual(await rows(),[]);
   assert.equal(await q('#compareBtn').isVisible(),false);
   assert.equal(await q('#exploreNote').isVisible(),true);
   assert.deepEqual(errors,[]);
   console.log('AlgaDoc status verified',width,'watch, priority, routine, unknown, missing weather, expiry, mismatch, offline');
 }finally{await p.close()}
}
(async()=>{
 const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{for(const [w,h] of [[1440,900],[390,844]])await test(browser,w,h)}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
