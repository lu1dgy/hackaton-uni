// Operator plan. Use either a local folder, a portable HTML file or the published URL.
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const arg=process.argv[2]||path.resolve(__dirname,'../design/globe');
const remote=arg.startsWith('https://'),portable=arg.endsWith('.html')&&!remote;
const url=remote?arg:portable?pathToFileURL(arg).href:'http://localhost/AlgaDoc-operator.html';
const shot=process.env.ALGADOC_SHOTS;
const dir=path.resolve(arg);
async function test(browser,width){
 const p=await browser.newPage({viewport:{width,height:width<500?844:950},timezoneId:'Asia/Jerusalem',locale:'en-GB',reducedMotion:'reduce'});
 const errors=[];
 p.setDefaultTimeout(remote?50000:9000);
 p.on('pageerror',err=>errors.push(err.message));
 if(portable)await p.context().setOffline(true);
 if(!remote&&!portable)await p.route('http://localhost/**',route=>{
   const file=path.resolve(dir,'.'+new URL(route.request().url()).pathname);
   if(!file.startsWith(dir+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
   return route.fulfill({path:file});
 });
 const val=id=>p.locator('#'+id);
 try{
   await p.goto(url,{waitUntil:'domcontentloaded'});
   await val('model').waitFor();
   await p.locator('#reservoir option[value="afek"]').waitFor({state:'attached'});
   await p.evaluate(()=>document.fonts.ready);
   await val('normal').click();
   assert.equal(await val('margin').textContent(),'4 h to spare');
   assert.equal(await val('siteName').textContent(),'Afek');
   assert.match(await val('summary').innerText(),/8 days/);
   assert.equal(await val('reservoir').locator('option').count(),14);
   const checkWidth=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'horizontal overflow at '+width);
   await checkWidth();
   if(shot)await p.screenshot({path:path.join(shot,'AlgaDoc-plan-'+width+'.png'),fullPage:true});
   await val('short').click();
   assert.equal(await val('margin').textContent(),'1 h short');
   await val('turn').fill('60');
   assert.equal(await val('margin').textContent(),'No margin');
   await val('turn').fill('-1');
   assert.equal(await val('margin').textContent(),'Check the schedule');
   await val('normal').click();
   await val('manual').locator('summary').click();
   for(const [id,num] of Object.entries({earlierDate:'2026-01-01T12:00',laterDate:'2026-01-02T12:00',earlierResult:'4',laterResult:'8',siteLimit:'6'}))await val(id).fill(num);
   assert.match(await val('chlState').innerText(),/Crossed local level/);
   assert.match(await val('change').innerText(),/\+4 µg\/L per day/);
   await val('laterDate').fill('2025-01-01T11:00');
   assert.match(await val('chlState').innerText(),/No intake/);
   await p.locator('.checks input').first().check();
   await val('reservoir').selectOption('damon');
   assert.equal(await p.locator('.checks input').first().isChecked(),false);
   assert.equal(await val('siteLimit').inputValue(),'');
   assert.match(await val('recent').innerText(),/4\.1\s*NTU/);
   await val('samples').locator('summary').click();
   for(const i of [0,1]){
     await val('sample').selectOption({index:i});
     assert.ok((await val('testValues').locator('a').first().getAttribute('href')).startsWith('https://maagreyasher.co.il/'));
   }
   await checkWidth();
   const totals=await p.evaluate(()=>{
     const v=document.querySelector('#reservoir');let reports=0,values=0;
     for(const opt of v.options){
       if(opt.value==='other')continue;
       v.value=opt.value;v.dispatchEvent(new Event('change'));
       const sel=document.querySelector('#sample');
       for(const o of sel.options){
         sel.value=o.value;sel.dispatchEvent(new Event('change'));reports++;
         values+=document.querySelectorAll('#testValues tbody tr').length/2;
       }
     }
     return {reports,values};
   });
   assert.ok(totals.reports>=93&&totals.values>=553);
   await val('reservoir').selectOption('other');
   await val('own').fill('<b>Other site</b>');
   assert.equal(await val('siteName').innerHTML(),'&lt;b&gt;Other site&lt;/b&gt;');
   assert.equal(await val('testValues').innerHTML(),'');
   await val('pilot').locator('summary').click();
   await val('intakeCode').fill('demo-01');
   await val('actualStart').fill('2026-02-02T08:00');
   await val('requestState').selectOption('received');
   await val('received').fill('2026-02-02T05:00');
   await val('routineSeen').fill('2026-02-02T07:00');
   await val('reviewDone').fill('2026-02-02T04:00');
   await val('addShift').click();
   assert.match(await val('pilotNote').innerText(),/cannot precede/);
   await val('reviewDone').fill('2026-02-02T07:15');
   await val('evidence-chlorophyll').selectOption('yes');
   await val('addShift').click();
   assert.match(await val('shiftSummary').innerText(),/2 h earlier/);
   assert.match(await val('shiftSummary').innerText(),/45 min before/);
   assert.equal(await val('shiftSummary').locator('b').count(),1);
   const [download]=await Promise.all([p.waitForEvent('download'),val('exportShifts').click()]);
   const file=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
   assert.equal(file.rows.length,1);
   assert.equal(file.rows[0].tests.blockage,'unknown');
   assert.equal(file.rows[0].tests.chlorophyll,'yes');
   assert.equal(file.rows[0].timing.irrigation_minus_completion_min,45);
   assert.equal(file.rows[0].timing.routine_minus_request_min,120);
   await download.delete();
   await val('intakeCode').fill('DEMO-01');
   await val('actualStart').fill('2026-02-02T08:00');
   await val('addShift').click();
   assert.match(await val('pilotNote').innerText(),/already/);
   await checkWidth();
   await val('undoShift').click();
   assert.equal(await val('exportShifts').isDisabled(),true);
   await val('pilot').locator('summary').click();
   await val('leadTime').waitFor();
   assert.equal(await val('leadTime').innerText(),'2 h earlier');
   assert.match(await val('timingResult').innerText(),/15 false requests/);
   assert.equal(await val('episodeRows').locator('tbody tr').count(),8);
   await val('episodeLog').locator('summary').click();
   await checkWidth();
   await val('routine').selectOption('four');
   assert.equal(await val('leadTime').innerText(),'Same time');
   assert.equal(await val('episodeLog').isVisible(),false);
   await val('waitHours').selectOption('6');
   await val('routine').selectOption('daily');
   assert.equal(await val('leadTime').innerText(),'5 h 30 min earlier');
   await val('waitHours').selectOption('1');
   assert.match(await val('hourReport').innerText(),/17 \/ 27/);
   await val('testLag').selectOption('6');
   assert.match(await val('hourReport').innerText(),/14 \/ 27/);
   await val('testMethod').selectOption('calendar');
   await val('testYear').selectOption('2025');
   assert.match(await val('hourReport').innerText(),/4 \/ 44/);
   assert.match(await val('trialData').innerText(),/13,248 onsets/);
   assert.match(await val('trialData').innerText(),/2,547/);
   assert.match(await val('trialData').innerText(),/38,613/);
   await val('group').selectOption('known_cells');
   assert.match(await val('trialData').innerText(),/3,312 onsets/);
   await val('additionalStations').locator('summary').click();
   assert.match(await val('extraText').innerText(),/Winona Dam/);
   await val('weeklyComparison').locator('summary').click();
   assert.match(await val('weeklyData').innerText(),/0.16691/);
   assert.match(await val('weeklyData').innerText(),/0.19245/);
   const dataFile=p.waitForEvent('download');
   await val('weeklyData').locator('a[download]').click();
   const saved=await dataFile;
   const proof=JSON.parse(fs.readFileSync(await saved.path(),'utf8'));
   assert.equal(proof.external.eligible_new_lakes,2146);
   await val('group').selectOption('geography');
   assert.match(await val('trialData').innerText(),/753 onsets/);
   await val('delivery').selectOption('0');
   assert.match(await val('trialData').innerText(),/278/);
   await val('group').selectOption('time');
   await val('model').selectOption('season');
   assert.match(await val('trialData').innerText(),/3,801 onsets/);
   await checkWidth();
   assert.deepEqual(errors,[]);
   console.log('PASS',width,totals);
 }finally{await p.close()}
}
(async()=>{
 const browser=await chromium.launch({channel:process.env.BROWSER||'chrome'});
 try{for(const width of [1360,390,320])await test(browser,width)}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
