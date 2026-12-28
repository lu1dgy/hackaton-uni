'use strict';
// Exercise the offline atlas or a hosted release with synthetic, browser-only samples.
const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path');
const {pathToFileURL}=require('node:url');
const target=process.argv[2]||'design/AlgaDoc.html';
const base=/^https?:\/\//.test(target)?new URL(target).href.split('#')[0]:pathToFileURL(path.resolve(target)).href;
const offline=base.startsWith('file:');
const today=new Date().toISOString().slice(0,10);
const shots=process.env.ALGADOC_SHOTS;
async function run(browser,width){
  const page=await browser.newPage({viewport:{width,height:850},acceptDownloads:true});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(offline?8500:30000);
  if(offline)await page.context().setOffline(true);
  else await page.route('**/assets/AlgaDoc-transit-observations.json',async route=>{
    // Export immediately after submission, before the observation archive can arrive.
    await new Promise(resolve=>setTimeout(resolve,500));
    await route.continue();
  });
  const el=q=>page.locator(q);
  const fill=async(panel,values)=>{
    for(const [k,v] of Object.entries(values)){
      const f=panel.locator('[name="'+k+'"]');
      if(await f.evaluate(n=>n.tagName==='SELECT'))await f.selectOption(String(v));
      else await f.fill(String(v));
    }
  };
  const submit=async panel=>panel.locator('[type=submit]').click();
  const json=async button=>{
    const [dl]=await Promise.all([page.waitForEvent('download'),button.click()]);
    try{return JSON.parse(fs.readFileSync(await dl.path(),'utf8'))}finally{await dl.delete()}
  };
  const fits=async root=>assert.ok(await root.evaluate(a=>a.scrollWidth<=a.clientWidth+1));
  const shot=async name=>{
    if(shots)await page.screenshot({path:path.join(shots,'AlgaDoc-'+name+'-'+width+'.png')});
  };
  const open=async hash=>page.goto(base+hash,{waitUntil:'domcontentloaded',timeout:40000});
  const closeOutlook=async()=>{
    await el('#ol-close').click();
    await page.waitForFunction(()=>!document.querySelector('#outlook').open&&!location.hash.startsWith('#outlook'));
  };
  try{
    await open('#outlook/transport');
    const river=el('#ol-river [data-tool=transport]'),route=river.locator('[name=route]');
    await route.selectOption('route0');
    assert.match(await river.locator('.ai-archive').innerText(),/hours/);
    await route.selectOption('route1');
    await fits(river);
    await fill(river,{sample_source:'Station fixture',observed:today,mg_l:4,baseline_mg_l:1,flow_m3s:10});
    await submit(river);
    assert.match(await river.locator('.ai-answer').innerText(),/Cincinnati/);
    await shot('river');
    const ohio=await json(river.locator('[data-download]'));
    assert.equal(ohio.result.stops.length,4);
    assert.equal(ohio.result.week_2,true);
    assert.equal(ohio.result.weeks.length,0);
    await route.selectOption('hydro');
    const data={start:10000001,end:10000002,rows:[10000002,10000001].map(id=>({
      HYRIV_ID:id,NEXT_DOWN:id===10000001?10000002:0,LENGTH_KM:86.4,
      kind:'river',min_ms:0.5,max_ms:1,date:today,source:'Fixture'
    }))};
    await river.locator('[name=network]').setInputFiles({name:'AlgaDoc-test.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))});
    await river.locator('[data-loaded]').filter({hasText:'2 reaches'}).waitFor();
    await fill(river,{sample_source:'Test record',observed:today,mg_l:3});
    await submit(river);
    assert.equal((await json(river.locator('[data-download]'))).result.days_min,2);
    await fits(river);
    await closeOutlook();
    await open('#outlook/1414/intake');
    const intake=el('#ol-intake [data-tool=intake]');
    await intake.locator('.ai-sample summary').click();
    await intake.locator('[name=taxon] option[value=C01]').waitFor({state:'attached'});
    assert.ok(await intake.locator('[name=taxon] option').count()>=90);
    const common={intake:'A-1 <b>fixture</b>',date:today,source:'Shift fixture',procedure:'Procedure fixture'};
    await fill(intake,{...common,taxon:'C01',opening:30,cell50:4,colony50:120,colony90:290,water_c:22,drop_kpa:32,drop_trigger:30,flow_m3h:100});
    await intake.locator('[name=comparable]').check();
    await submit(intake);
    const answer=intake.locator('.ai-answer');
    assert.match(await answer.innerText(),/Review cartridge replacement now/);
    assert.equal(await answer.locator('b').count(),0);
    assert.match(await answer.innerText(),/120 \(above opening\)/);
    await fits(intake);await shot('intake');
    const lake=el('#ol-intake [data-tool=transport]');
    await intake.locator('> summary').click();
    await lake.locator('> summary').click();
    await fill(lake,{from:'Station A',to:'Junction',kind:'river',km:86.4,min_ms:1,max_ms:1,date:today,source:'Gauge 1'});
    await lake.locator('[data-add]').click();
    const last=lake.locator('fieldset').last();
    assert.equal(await last.locator('[name=from]').inputValue(),'Junction');
    await fill(last,{to:'Test inlet',kind:'river',km:518.4,min_ms:.45,max_ms:1,date:today,source:'Gauge 2'});
    await fill(lake,{sample_source:'Test',observed:today,mg_l:3,baseline_mg_l:1});
    await submit(lake);
    assert.match(await lake.locator('.ai-answer').innerText(),/Confirm/);
    await lake.locator('[name=connected]').check();
    await submit(lake);await fits(lake);
    const full=await json(el('#ol-save'));
    assert.equal(full.intake.inputs.taxon,'C01');
    assert.equal(full.transport.result.stops.length,2);
    assert.equal(full.transport.result.week_2,true);
    assert.equal(full.transport.result.probability_adjusted,false);
    assert.equal(full.transport.result.weeks.length,full.issued===today?2:0);
    await last.locator('[name=kind]').selectOption('barrier');
    assert.equal(await lake.locator('.ai-answer').innerText(),'');
    assert.equal(await lake.locator('[name=connected]').isChecked(),false);
    await lake.locator('[name=connected]').check();
    await submit(lake);
    assert.match(await lake.locator('.ai-answer').innerText(),/unavailable/);
    await lake.locator('[type=reset]').click();
    assert.equal(await lake.locator('fieldset').count(),1);
    await closeOutlook();
    await open('#coastal/tel-aviv');
    const coast=el('#co-intake');
    await coast.locator('summary').first().click();
    assert.equal(await coast.locator('[name=plant]').inputValue(),'ro');
    await fill(coast,{...common,raw_ntu:3,post_ntu:.5,post_trigger:1,sdi15:4,sdi_trigger:3});
    await submit(coast);
    assert.match(await coast.locator('.ai-answer').innerText(),/Check pretreatment/);
    await fits(coast);await shot('ro');
    const sea=await json(coast.locator('[data-download]'));
    assert.equal(sea.site.type,'sea');assert.equal(sea.result.flags.ro_feed,true);
    await el('#co-sites').selectOption('recife');
    await el('#co-name').filter({hasText:'Recife'}).waitFor();
    assert.equal(await coast.locator('[name=intake]').inputValue(),'');
    assert.deepEqual(errors,[]);
    console.log('AlgaDoc intake, route and export passed',width);
  }catch(e){console.error(errors);await shot('failure');throw e}
  finally{await page.close()}
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome'});
  try{for(const width of [1280,360])await run(browser,width)}
  finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
