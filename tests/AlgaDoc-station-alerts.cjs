'use strict';
// Run against a directory, the offline operator file or its deployed HTTPS URL.
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const {group}=require('../design/globe/AlgaDoc-alert-groups.js');
const arg=process.argv[2]||path.resolve(__dirname,'../design/globe');
const remote=arg.startsWith('https://'),portable=!remote&&arg.endsWith('.html');
const url=remote?arg:portable?pathToFileURL(arg).href:'http://localhost/AlgaDoc-operator.html';
const dir=path.resolve(arg),shot=process.env.ALGADOC_SHOTS;

const batch=Object.freeze([['A',24],['A',0],['A',23],['B',5],['A',30],['A',NaN],['A',NaN]]);
const groups=group(batch,e=>e[0],e=>e[1]*3600000);
assert.deepEqual(groups.map(g=>g.items.map(e=>e[1])),[[0,23],[5],[24,30],[NaN],[NaN]]);
assert.equal(group(batch,e=>e[0],e=>e[1],0).length,batch.length);

async function test(browser,width){
 const page=await browser.newPage({viewport:{width,height:960},timezoneId:'Asia/Jerusalem',reducedMotion:'reduce'});
 const errors=[];
 page.setDefaultTimeout(remote?45000:10000);
 page.on('pageerror',error=>errors.push(error.message));
 if(portable)await page.context().setOffline(true);
 if(!portable&&!remote)await page.route('http://localhost/**',route=>{
   const file=path.resolve(dir,'.'+new URL(route.request().url()).pathname);
   if(!file.startsWith(dir+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
   return route.fulfill({path:file});
 });
 const loc=sel=>page.locator(sel);
 const choose=(id,value)=>loc('#'+id).selectOption(value);
 const metrics=()=>loc('#stationStats strong').allTextContents();
 const models=()=>loc('#modelBars .model-line b').allTextContents();
 const fits=async id=>{
   assert.ok(await loc('#'+id).evaluate(el=>el.scrollWidth<=el.clientWidth+1),id+' overflow at '+width);
   if(shot)await loc('#'+id).screenshot({path:path.join(shot,'AlgaDoc-'+id+'-'+width+'.png')});
 };
 try{
   await page.goto(url+'#stationAlerts',{waitUntil:'domcontentloaded'});
   await loc('#stationExperiment').waitFor();
   await page.evaluate(()=>document.fonts.ready);
   assert.deepEqual(await metrics(),['1,127 → 468','58.5%','18 of 36']);
   assert.match(await loc('#stationStats').textContent(),/36 of 71.*18 detections in updates.*1,075 false alerts and 16 unverified.*34 cards.*423.*11 unresolved/);
   assert.match(await loc('#stationTimeline').textContent(),/Lynchburg Reservoir.*2025-04-18 06:00.*False alert.*2025-04-18 18:00.*2025-04-19 18:00.*Rise detected/);
   await fits('stationAlerts');
   const [download]=await Promise.all([page.waitForEvent('download'),loc('#stationSources a[download]').click()]);
   assert.equal(JSON.parse(fs.readFileSync(await download.path(),'utf8')).alerts.length,1127);
   await download.delete();
   for(const [interval,count,first] of [['0',1127,36],['12',702,24],['18',548,15],['24',468,18]]){
     await choose('stationInterval',interval);
     assert.equal(await loc('#stationCard option').count(),count);
     assert.equal((await metrics())[2],first+' of 36');
   }
   await choose('stationYear','2026');
   assert.deepEqual(await metrics(),['370 → 151','59.2%','11 of 17']);
   await choose('stationFilter','USGS-04236000');
   assert.match(await loc('#stationStats').textContent(),/No alerts/);
   assert.ok(await loc('#stationExample').isHidden());
   assert.equal(await loc('#stationTimeline').innerText(),'');
   await choose('stationYear','2025');
   assert.match(await loc('#stationTimeline').textContent(),/Skaneateles/);
   await loc('#stationAlerts a[href="#modelComparison"]').click();
   assert.deepEqual(await models(),['37 / 71','32 / 71','32 / 71','22 / 71','27 / 71','17 / 71']);
   await fits('modelComparison');
   await choose('modelLag','6');
   assert.deepEqual(await models(),['27 / 71','35 / 71','29 / 71','24 / 71','23 / 71','22 / 71']);
   await choose('modelYear','2026');
   assert.deepEqual(await models(),['13 / 27','15 / 27','13 / 27','9 / 27','9 / 27','10 / 27']);
   assert.deepEqual(errors,[]);
   console.log('PASS · AlgaDoc grouped station replay, timeline, download and matched-budget models at '+width+' px');
 }finally{await page.close()}
}
(async()=>{
 const browser=await chromium.launch({channel:process.env.BROWSER||'chrome'});
 try{for(const width of [1360,320])await test(browser,width)}
 finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
