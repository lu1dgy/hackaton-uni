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
   await val('model').waitFor({state:'attached'});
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
   await p.locator('#pilot > summary').click();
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
   await val('operatingLog').locator('summary').click();
   await val('dropKpa').fill('12.5');
   await val('addShift').click();
   assert.match(await val('pilotNote').innerText(),/measurement time/);
   await val('filterTime').fill('2026-02-02T07:12');
   await val('washWater').fill('0');
   await val('extraTrips').fill('1');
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
   assert.equal(file.rows[0].operations.dropKpa,12.5);
   assert.equal(file.rows[0].operations.washWater,0);
   assert.equal(file.rows[0].operations.lostMinutes,null);
   assert.equal(file.results_by_intake[0].comparison.median_routine_minus_request_min,120);
   assert.match(await val('intakeSummary').innerText(),/1 of 1 timed shifts/);
   assert.match(await val('intakeSummary').innerText(),/0 m³/);
   assert.match(await val('intakeSummary').innerText(),/Unknown/);
   await download.delete();
   await val('intakeCode').fill('DEMO-01');
   await val('actualStart').fill('2026-02-02T08:00');
   await val('addShift').click();
   assert.match(await val('pilotNote').innerText(),/already/);
   await checkWidth();
   await val('undoShift').click();
   assert.equal(await val('exportShifts').isDisabled(),true);
   const restore=async doc=>{await val('restoreShifts').setInputFiles({name:'AlgaDoc-test.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(doc))})};
   const note=async pat=>{await p.waitForFunction(pattern=>new RegExp(pattern).test(document.getElementById('pilotNote').textContent),pat)};
   file.rows[0].timing.routine_minus_request_min=999;
   file.results_by_intake[0].comparison.median_routine_minus_request_min=999;
   await restore(file);await note('Imported 1');
   assert.match(await val('shiftSummary').innerText(),/2 h earlier/);
   assert.match(await val('intakeSummary').innerText(),/120 min earlier/);
   await restore(file);await note('Skipped 1');
   const legacy={...file.rows[0],intake:'second',operations:undefined};
   await restore({...file,rows:[legacy,{...file.rows[0],tests:{...file.rows[0].tests,blockage:'yes'}}]});
   await note('disagree');
   assert.equal(await val('shiftSite').locator('option').count(),1);
   await restore({...file,rows:[legacy]});await note('Imported 1');
   assert.equal(await val('shiftSite').locator('option').count(),2);
   await val('shiftSite').selectOption({index:1});
   assert.match(await val('intakeSummary').innerText(),/0 shifts include/);
   assert.equal(await val('intakeSummary').locator('b').count(),0);
   await restore({...file,rows:[{...legacy,intake:'x',actualStart:'1990-01-01'}]});await note('valid completed timestamps');
   assert.equal(await val('shiftSite').locator('option').count(),2);
   await checkWidth();
   await val('undoShift').click();await val('undoShift').click();
   assert.equal(await val('exportShifts').isDisabled(),true);
   // Synthetic shift logs exercise strict deadlines, ties, negatives and missing results.
   const fixture=(day,request,receipt,routine,chl,done=null,intake='sample')=>{
     const at=t=>t?'2026-02-0'+day+'T'+t+':00.000Z':null;
     return {site:'Test',intake,actualStart:at('08:00'),request,received:at(receipt),routineSeen:at(routine),
       reviewDone:at(done),tests:{chlorophyll:chl,bloom:'unknown',toxin:'unknown',blockage:'unknown'}};
   };
   await restore({...file,rows:[
     fixture(1,'received','06:00','07:00','yes','08:00'),
     fixture(2,'received','08:00','07:00','yes','08:05'),
     fixture(3,'received','07:00','07:00','no'),
     fixture(4,'received','07:10','06:59','unknown'),
     fixture(5,'none',null,'07:00','yes'),
     fixture(6,'unknown',null,null,'no'),
     fixture(7,'received','08:01',null,'no'),
     fixture(1,'none',null,null,'unknown',null,'other')
   ]});
   await note('Imported 8');
   assert.match(await val('intakeSummary').innerText(),/5.5 min later/);
   const [savedReport]=await Promise.all([p.waitForEvent('download'),val('exportShifts').click()]);
   const [a,b]=JSON.parse(fs.readFileSync(await savedReport.path(),'utf8')).results_by_intake;
   await savedReport.delete();
   assert.deepEqual(a.comparison,{pairs:4,earlier:1,tied:1,later:2,unpaired:3,median_routine_minus_request_min:-5.5});
   assert.deepEqual(a.completion,{known:2,on_time:1,unknown:5});
   assert.deepEqual(a.chlorophyll,{eligible:5,unknown:2,events:3,before:1,before_without_exceedance:1,
     at_or_after:1,at_or_after_without_exceedance:1,no_request:1,no_request_without_exceedance:0,
     early_precision:0.5,early_recall:1/3});
   assert.equal(b.chlorophyll.early_precision,null);
   assert.equal(b.chlorophyll.early_recall,null);
   assert.equal(b.comparison.median_routine_minus_request_min,null);
   await checkWidth();
   await p.locator('#pilot > summary').click();
   for(const group of await p.locator('details.study > summary').all())await group.click();
   await val('leadTime').waitFor();
   assert.equal(await val('leadTime').innerText(),'2 h earlier');
   assert.match(await val('timingResult').innerText(),/15 false requests/);
   assert.equal(await val('episodeRows').locator('tbody tr').count(),8);
   assert.match(await val('deadlineResults').innerText(),/6 of 8 pairs/);
   assert.match(await val('deadlineResults').innerText(),/best-case/);
   assert.equal(await val('allDeadlines').locator('tbody tr').count(),24);
   const hourBars=val('startChart').locator('button');
   assert.equal(await hourBars.count(),24);
   assert.equal(await val('requestTotal').innerText(),'6 / 8');
   assert.equal(await val('routineTotal').innerText(),'0 / 8');
   assert.equal(await hourBars.nth(8).getAttribute('aria-pressed'),'true');
   const barValues=await hourBars.evaluateAll(bs=>bs.map(b=>[...b.querySelectorAll('i')].map(i=>parseFloat(i.style.height))));
   const choices=await val('allDeadlines').locator('tbody tr').evaluateAll(rs=>rs.map(row=>[...row.cells].slice(1).map(c=>Number(c.textContent))));
   assert.deepEqual(barValues,choices.map(([both,a,b])=>[12.5*(both+a),12.5*(both+b)]));
   await hourBars.nth(13).click();
   assert.equal(await val('deadlineHour').inputValue(),'13');
   await hourBars.nth(13).press('ArrowRight');
   assert.equal(await val('deadlineHour').inputValue(),'14');
   assert.ok(await hourBars.nth(14).evaluate(el=>document.activeElement===el));
   assert.equal(await val('routineTotal').innerText(),'8 / 8');
   assert.match(await val('deadlineResults').innerText(),/8 both on time/);
   await val('deadlineMinutes').fill('0');
   assert.ok(await val('startStudy').isHidden());
   assert.match(await val('deadlineResults').innerText(),/whole number/);
   await val('deadlineMinutes').fill('120');
   await val('reviewHour').selectOption('0');
   assert.equal(await val('leadTime').innerText(),'5 h earlier');
   await val('reviewHour').selectOption('7');
   await val('deadlineHour').selectOption('8');
   await val('episodeLog').locator('summary').click();
   await checkWidth();
   await val('routine').selectOption('four');
   assert.equal(await val('leadTime').innerText(),'Same time');
   assert.equal(await val('episodeRows').locator('tbody tr').count(),24);
   assert.match(await val('deadlineResults').innerText(),/19 both on time/);
   await val('deadlineHour').selectOption('3');
   assert.match(await val('deadlineResults').innerText(),/Routine review would allow 3 more/);
   assert.equal(await hourBars.nth(3).getAttribute('aria-pressed'),'true');
   assert.equal(parseInt(await val('routineTotal').innerText())-parseInt(await val('requestTotal').innerText()),3);
   await val('deadlineHour').selectOption('8');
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
   assert.match(await val('weeklyData').innerText(),/0\.16549/);
   assert.match(await val('weeklyData').innerText(),/0\.16172/);
   assert.match(await val('weeklyData').innerText(),/0.19245/);
   const dataFile=p.waitForEvent('download');
   await val('weeklyData').locator('a[download]').click();
   const saved=await dataFile;
   const proof=JSON.parse(fs.readFileSync(await saved.path(),'utf8'));
   assert.equal(proof.external.eligible_new_lakes,2146);
   assert.deepEqual(proof.reference.map(r=>[r.lead,r.lakes,r.n,r.version]),[[14,127,600,'457f0c8'],[30,110,480,'457f0c8']]);
   for(const r of proof.reference)assert.ok(Math.abs(r.skill_fraction-(1-r.brier/r.season_brier))<1e-12);
   await val('group').selectOption('geography');
   assert.match(await val('trialData').innerText(),/753 onsets/);
   await val('delivery').selectOption('0');
   assert.match(await val('trialData').innerText(),/278/);
   await val('group').selectOption('time');
   await val('model').selectOption('season');
   assert.match(await val('trialData').innerText(),/3,801 onsets/);
   await checkWidth();
   assert.equal(await val('enso').evaluate(e=>e.open),false);
   await val('enso').locator(':scope > summary').click();
   await val('phaseLead').waitFor();
   assert.match(await val('phaseResults').innerText(),/8,940 pairs of days on 925 lakes/);
   assert.match(await val('phaseResults').innerText(),/928/);
   await val('phaseLead').selectOption('2');
   assert.match(await val('phaseResults').innerText(),/8,933/);
   await val('phaseLead').selectOption('3');
   assert.match(await val('phaseResults').innerText(),/8,926/);
   await val('phaseResults').locator('summary').click();
   assert.match(await val('phaseResults').innerText(),/0.09935/);
   await p.locator('a[href="#sensorReplay"]').click();
   await val('sensorDemo').click();
   await p.waitForFunction(()=>document.getElementById('sensorStatus').innerText.includes('USGS 072632996'));
   assert.match(await val('sensorStatus').innerText(),/21,469 later/);
   assert.match(await val('sensorResults').innerText(),/120 min earlier\s+Median difference across 8 paired/);
   assert.deepEqual(await val('sensorResults').locator('.tile strong').allTextContents(),['6 / 8','0 / 8']);
   await checkWidth();
   const [sample]=await Promise.all([p.waitForEvent('download'),val('sensorCSV').click()]);
   const bytes=fs.readFileSync(await sample.path());
   await sample.delete();
   assert.equal(bytes.toString().trim().split('\n').length,28236);
   const requests=[];
   const capture=req=>requests.push(req.method()+' '+req.resourceType());
   p.on('request',capture);
   const input=async buffer=>val('sensorFile').setInputFiles({name:'AlgaDoc-test.csv',mimeType:'text/csv',buffer});
   await input(bytes);
   await p.waitForFunction(()=>document.getElementById('sensorStatus').innerText.includes('Local file'));
   assert.match(await val('sensorResults').innerText(),/Request only · 6/);
   await val('sensorIrrigation').selectOption('14');
   assert.deepEqual(await val('sensorResults').locator('.tile strong').allTextContents(),['8 / 8','8 / 8']);
   await val('sensorReview').selectOption('four');
   assert.match(await val('sensorResults').innerText(),/Same time\s+Median difference across 24 paired/);
   await val('sensorMinutes').fill('0');
   assert.ok(await val('sensorSave').isDisabled());
   await val('sensorMinutes').fill('120');
   const [result]=await Promise.all([p.waitForEvent('download'),val('sensorSave').click()]);
   const report=JSON.parse(fs.readFileSync(await result.path(),'utf8'));
   await result.delete();
   assert.equal(report.events.length,42);
   assert.equal(report.pairs,24);
   assert.equal(report.settings.zone,'America/Chicago');
   assert.match(report.source,/unverified/);
   await input(Buffer.from('utc,rfu\n2024-01-01T00:00:00Z,1\n2024-01-01T00:00:00Z,2\n'));
   await p.waitForFunction(()=>document.getElementById('sensorStatus').innerText.includes('Duplicate'));
   assert.equal(await val('sensorResults').innerText(),'');
   assert.ok(await val('sensorSave').isDisabled());
   await val('sensorReset').click();
   p.off('request',capture);
   assert.deepEqual(requests,[]);
   await checkWidth();
   if(width===1360){
     for(const id of ['weeklyComparison','pilot','enso']){
       await p.goto(url+'?site=afek&view='+id+'#'+id,{waitUntil:'domcontentloaded'});
       await p.waitForFunction(id=>document.getElementById(id)?.open&&document.getElementById(id).getBoundingClientRect().top<innerHeight,id);
     }
   }
   for(const id of [805,1414]){
     await p.goto(url+'?lake='+id,{waitUntil:'domcontentloaded'});
     await p.waitForFunction(()=>document.getElementById('reservoir')?.value==='atlas');
     const evidence=await val('summary').innerText();
     assert.match(evidence,/\+14 days/);
     assert.match(evidence,/\+30 days/);
     if(id===805){
       assert.match(evidence,/GLCD250-MOD/);
       assert.match(evidence,/Risk remains possible/);
       assert.match(evidence,/<1%/);
     }else assert.match(evidence,/Sentinel-3 observation/);
     await checkWidth();
   }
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
