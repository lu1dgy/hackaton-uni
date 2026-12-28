'use strict';
// Run with the local atlas base URL or without arguments to test the self-contained files.
const fs=require('node:fs/promises'),assert=require('node:assert/strict'),path=require('node:path');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const {stations,names}=require('../design/globe/assets/AlgaDoc-bloom.json');
const base=process.argv[2]||pathToFileURL(path.resolve(__dirname,'../design/AlgaDoc.html')).href;
const pageURL=new URL('AlgaDoc-bloom.html',base).href;
async function check(browser,width){
 const p=await browser.newPage({viewport:{width,height:850},isMobile:width<600,reducedMotion:'reduce',timezoneId:'Asia/Jerusalem'});
 const errors=[],calls=[];
 p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>calls.push(r.url()));p.setDefaultTimeout(12000);
 if(base.startsWith('file:'))await p.context().setOffline(true);
 const q=k=>p.locator('#'+k),read=k=>q(k).innerText();
 const fits=async()=>assert(await p.evaluate(()=>document.body.scrollWidth<=window.innerWidth+1),'Page overflow '+width);
 try{
  await p.clock.setFixedTime(new Date(require('../design/globe/assets/AlgaDoc-bloom.json').asOf+'T09:00:00Z'));
  await p.goto(base);await q('openBloom').click();await q('reading').waitFor();
  const download=async()=>{
   const d=p.waitForEvent('download');await q('save').click();
   const result=await d;return JSON.parse(await fs.readFile(await result.path(),'utf8'));
  };
  const forecast=await download();
  assert.equal(forecast.type,'lake-chlorophyll');
  assert.deepEqual(forecast.windows.map(w=>w.lead),[14,30]);
  assert.equal(forecast.candidates.length,2);
  assert(forecast.windows.every(w=>w.check.n>=30&&w.composition.station==='kinneret'));
  assert(forecast.windows.every(w=>w.composition.records.every(x=>x.date<forecast.issued)));
  assert.deepEqual(await p.locator('#reading .ab-species summary b').allTextContents(),
    forecast.candidates.flatMap(t=>t.forecasts.map(f=>Math.round(100*f.chance)+'%')));
  const lake=await read('reading');
  assert.match(lake,/Lake Kinneret/);assert.doesNotMatch(lake,/2012|replay/i);
  assert.match(lake,/If chlorophyll is high/);
  assert.match(await read('readout'),/Current species are unknown/);
  assert.equal(await q('issue').isVisible(),false);
  assert.equal(await q('show').count(),0);
  assert.equal(await p.locator('#taxon option').count(),Object.keys(names).length);
  assert.equal(await p.locator('#reading .ab-grid strong').count(),2);
  await fits();
  await q('archive').click();await q('show').waitFor();
  assert(await read('reading').then(t=>t.includes('97%')&&t.includes('93%')&&!t.includes('96%')));
  assert.equal((await download()).estimate.observed,null);
  await q('show').click();assert.match(await read('reading'),/96%/);assert.equal((await download()).estimate.observed.date,'2012-04-15');
  await p.selectOption('#station','hamp10');assert.match(await read('reading'),/75%/);
  await q('show').click();assert.match(await read('reading'),/Pseudo-nitzschia pungens/);
  await p.getByText('Model accuracy',{exact:true}).click();
  assert.match(await read('view'),/19 of 50/);
  await q('current').click();assert.match(await read('reading'),/No current estimate/);
  assert.equal(await q('show').count(),0);
  await q('seeArchive').click();
  for(const st of stations){
    await p.selectOption('#station',st.id);
    for(const h of [7,14,30]){
      await p.locator('[data-lead="'+h+'"]').click();
      const result=await read('reading');
      assert(result.includes(st.name)&&result.includes('+'+h+' days'),st.id+' '+h);await fits();
      if(st.id==='freeport')assert(result.includes('No composition estimate'));
    }
  }
  await p.goto(pageURL+'?site=boca&lead=14');await q('reading').waitFor();
  assert.match(await read('reading'),/Research estimate/);assert.equal(await q('show').count(),0);
  const displayed=await p.locator('#leads button span').allTextContents();
  assert.equal(displayed.length,3);
  for(const [i,h] of [7,14,30].entries()){
    await p.locator('[data-lead="'+h+'"]').click();
    const record=await download();
    assert.equal(record.lead,h);
    assert.equal(displayed[i],await p.locator('#reading .value').textContent());
    assert.equal(record.estimate.check.n,record.estimate.band.n);
    assert.match(await read('reading'),/Past accuracy/);
  }
  await p.locator('[data-lead="14"]').click();
  await q('archive').click();
  assert.equal(await p.locator('#leads button span').count(),0);
  await q('includeOcean').check();assert.match(await read('reading'),/HYCOM replay/);
  await p.getByText('Model accuracy',{exact:true}).click();
  assert.match(await read('view'),/Matched weeks only/);
  assert((await download()).estimate.gridDate);
  await p.selectOption('#station','pier');await q('includeOcean').click();
  assert.match(await read('oceanNote'),/Insufficient/);assert(!await q('includeOcean').isChecked());
  await p.selectOption('#station','freeport');assert(!await q('ocean').isVisible());
  assert.equal(await p.locator('#taxon option').count(),Object.keys(names).length);
  await q('taxon').locator('xpath=ancestor::details/summary').click();
  await p.selectOption('#taxon','M01');assert.match(await read('profile'),/Local presence is unknown/);
  await p.locator('#view details').evaluateAll(es=>es.forEach(e=>e.open=true));await fits();
  await p.goto(pageURL+'?upload=1');await q('localFile').waitFor();assert(!await q('reading').isVisible());
  await q('stationName').fill('Local <b>Station</b>');await q('report').fill('Operator log');await q('split').fill('2023-01-01');
  const csv=async rows=>{await q('localFile').setInputFiles({name:'AlgaDoc-local.csv',mimeType:'text/csv',buffer:Buffer.from(rows.join('\n'))});await p.locator('#uploadForm button').click()};
  // Load the faces used by species names and issue dates before checking for network calls during import.
  await p.evaluate(async()=>{await document.fonts.load('italic 500 21px Newsreader');await document.fonts.load('13px "IBM Plex Mono"');await document.fonts.ready});
  const n=calls.length;
  await csv(['date,available,bloom','2022-01-01,2021-02-02,0']);await p.locator('#feedback:not(:empty)').waitFor();
  const records=['date,available,bloom,water,F01,other'];
  for(let i=0;i<158;i++){
   const t=(n)=>new Date(Date.UTC(2021,0,4+n+i*7)).toISOString().slice(0,10);
   records.push([t(0),t(4),+(i%3===0),20+i%5,1,2].join(','));
  }
  await csv(records);await q('reading').waitFor();
  assert.match(await read('reading'),/Local <b>Station<\/b>/);
  assert.equal(await p.locator('#reading h2 b').count(),0);
  assert.deepEqual(calls.slice(n),[]);await fits();
  assert.deepEqual(errors,[]);console.log('AlgaDoc bloom interface passed, '+width+'px, '+new URL(base).protocol);
 }finally{await p.close()}
}
(async()=>{
 const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{for(const w of [1360,390])await check(b,w)}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
