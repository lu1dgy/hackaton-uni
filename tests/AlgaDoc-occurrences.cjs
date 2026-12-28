// Cross-check the observation-to-filter route at two widths and in a portable offline build.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const records=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../design/globe/assets/AlgaDoc-occurrences.json')));
const file=process.argv[2]||path.resolve(__dirname,'../design/AlgaDoc.html');
const site=/^https?:/.test(file)?file:pathToFileURL(file).href;
const offline=site.startsWith('file:');
async function test(browser,width,id){
  const page=await browser.newPage({viewport:{width,height:844},locale:'ru-RU',reducedMotion:'reduce'});
  page.setDefaultTimeout(45000);
  const errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  if(offline)await page.context().setOffline(true);
  try{
    await page.goto(site+'#outlook/'+id,{waitUntil:'domcontentloaded'});
    const panel=page.locator('#taxon-ref');
    if(!offline)await page.waitForLoadState('networkidle',{timeout:15000}).catch(()=>{});
    await panel.locator('summary').click();
    const choice=panel.locator('select[aria-label=Taxon]'),profile=panel.locator('.ol-profile');
    await choice.waitFor();
    const codes=[...new Set(records.lakes[id].map(x=>x[1]))];
    assert.deepEqual(await choice.locator('option').evaluateAll(options=>options.map(o=>o.value)),codes);
    const c=codes.find(c=>c==='C02')||codes[0];
    await choice.selectOption(c);
    const rows=records.lakes[id].filter(x=>x[1]===c);
    const event=panel.locator('select[aria-label="Observation record"]');
    assert.equal(await event.locator('option').count(),rows.length);
    const index=rows.length-1;
    await event.selectOption(String(index));
    const [date,code,key,record,method,sample]=rows[index];
    const source=records.sources[key],stamp=panel.locator('.ol-occurrence');
    assert.ok((await stamp.innerText()).includes(date));
    assert.ok((await stamp.innerText()).includes(records.methods[method]));
    assert.ok((await profile.innerText()).includes(records.names[code]));
    assert.equal(await stamp.locator('a').first().getAttribute('href'),source.record.replace('{id}',encodeURIComponent(record)));
    if(source.event)assert.equal(await stamp.locator('a').nth(1).getAttribute('href'),source.event.replace('{event}',encodeURIComponent(sample)));
    await panel.locator('input[type=number]').fill('20');
    assert.equal(await event.inputValue(),String(index));
    assert.ok((await profile.innerText()).includes('vs opening'));
    assert.match(await stamp.innerText(),/does not establish current presence/);
    await stamp.evaluate(e=>e.scrollIntoView({block:'center'}));
    if(process.env.ALGADOC_SHOTS)await page.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-records-'+id+'-'+width+'.png')});
    assert.ok(await page.locator('#outlook').evaluate(e=>e.scrollWidth<=e.clientWidth+2));
    await panel.locator('input[type=checkbox]').uncheck();
    assert.ok(await choice.locator('option').count()>=89);
    const absent=await choice.evaluate((e,codes)=>Array.from(e.options).find(o=>!codes.includes(o.value)).value,codes);
    await choice.selectOption(absent);
    assert.match(await stamp.innerText(),/No dated record/);
    assert.equal(await stamp.locator('a').count(),0);
    await panel.locator('input[type=checkbox]').check();
    assert.ok(codes.includes(await choice.inputValue()));
    assert.deepEqual(errors,[]);
    console.log('PASS',id,width,codes.length,code,date,key,rows.length);
  } finally {await page.close();}
}
(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
  try{
    for(const width of [390,1360])await test(browser,width,'99');
    if(process.env.ALGADOC_ALL_SOURCES)for(const key of ['NO','UG']){
      const id=Object.keys(records.lakes).find(i=>records.lakes[i].some(v=>v[2]===key));
      await test(browser,390,id);
    }
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
