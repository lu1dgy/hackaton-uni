// Run with no argument, a site directory (or its public folder), or a portable AlgaDoc.html.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {fileURLToPath,pathToFileURL}=require('node:url');
const {chromium}=require('playwright');

const source=path.resolve(__dirname,'../design/globe');
const arg=process.argv[2]||source;
const input=arg.startsWith('file:')?fileURLToPath(arg):path.resolve(arg);
const portable=input.endsWith('.html');
const root=portable?source:fs.existsSync(path.join(input,'public/index.html'))?path.join(input,'public'):input;
const base=portable?pathToFileURL(input).href:'http://algadoc.test/';
const asset=name=>JSON.parse(fs.readFileSync(path.join(root,'assets','AlgaDoc-'+name+'.json'),'utf8'));
const book=asset('outlook');
const [date,flow]=asset('solutions').lakes['77'].inflow.latest;

async function serve(route){
  const url=new URL(route.request().url());
  if(url.origin!=='http://algadoc.test')return route.abort();
  // Exercise the saved lake cards with no live observation service or third-party requests.
  if(url.pathname==='/observations/outlook')return route.fulfill({status:204});
  if(url.pathname==='/observations/status')return route.fulfill({json:{enabled:false}});
  const file=path.resolve(root,url.pathname==='/'?'index.html':'.'+decodeURIComponent(url.pathname));
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
  return route.fulfill({path:file});
}

async function localReview(section,page){
  const field=name=>section.locator('[name="'+name+'"]');
  await section.locator('.sol-editor > summary').click();
  await field('source').fill('<b>Test report</b>');
  const submit=section.locator('[type=submit]');
  const applied=async (input,expected)=>{
    for(const [name,answer] of Object.entries(input))await field(name).selectOption(answer);
    await submit.click();
    const candidates=await section.locator('[data-status=candidate]').evaluateAll(rows=>rows.map(row=>row.dataset.option));
    assert.deepEqual(candidates,expected);
    assert.ok(await section.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  };
  await field('date').fill(new Date(Date.parse(book.issued)-31*86400000).toISOString().slice(0,10));
  await applied({bloom:'yes',edible:'yes',constraint:'fish',habitat:'yes'},[]);
  assert.ok(await field('date').evaluate(e=>e.validity.rangeUnderflow));
  await field('date').fill(book.issued);
  await applied({},['fish']);
  assert.equal(await section.locator('.sol-context b').count(),0);
  assert.match(await section.locator('.sol-context').innerText(),/<b>Test report/);
  await applied({constraint:'scarce'},['zoo']);
  await applied({load:'yes',feasible:'yes'},['inflow','zoo']);
  await applied({edible:'no'},['inflow']);
  await applied({bloom:'no'},[]);
  await section.locator('[type=reset]').click();
  assert.equal(await field('source').inputValue(),'');
  assert.equal(await field('constraint').inputValue(),'unknown');
  await field('source').fill('Local field survey');
  await field('date').fill(book.issued);
  await applied({bloom:'yes',edible:'yes',constraint:'scarce'},['zoo']);
  const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#ol-save').click()]);
  const result=JSON.parse(fs.readFileSync(await download.path(),'utf8')).solutions;
  assert.deepEqual(result.candidate,['zoo']);
  assert.equal(result.local.source,'Local field survey');
  await download.delete();
}

async function test(browser,width){
  const page=await browser.newPage({viewport:{width,height:860},reducedMotion:'reduce',locale:'en-GB'});
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())});
  try{
    if(portable)await page.context().setOffline(true);
    else await page.route('**/*',serve);
    await page.clock.setFixedTime(new Date(book.issued+'T08:00:00Z'));
    // Keep the tab alive across hash changes so stale evidence cannot hide behind a reload.
    for(const id of ['77','1414','1144','1282','77']){
      const label='Lake '+id+' at '+width+' px';
      const linked=id==='1144';
      await page.goto(base+'#outlook/'+id+(linked?'/solutions':''),{waitUntil:'domcontentloaded'});
      await page.waitForFunction(name=>document.querySelector('#ol-view h2')?.textContent===name,book.catalogue[id][0]);
      const section=page.locator('details#ol-solutions[data-ready="true"]');
      await section.waitFor();
      if(linked)assert.ok(await section.evaluate(el=>el.open));
      if(!await section.evaluate(el=>el.open))await section.locator(':scope > summary').click();
      assert.ok(await section.evaluate(el=>el.open),label+' did not open');
      const options=section.locator('[data-option]');
      assert.deepEqual(await options.evaluateAll(rows=>rows.map(row=>row.dataset.option).sort()),
        ['fish','inflow','zoo'],label);
      assert.equal(await section.locator('[data-option]:visible').count(),3,label);
      const text=await section.innerText();
      assert.ok(text.includes(book.catalogue[id][0]),label+' missing lake name');
      if(id==='1144'){
        assert.match(text,/Microcystis aeruginosa/);
        assert.match(text,/colonies|filaments/);
      }
      if(id==='1282')assert.match(text,/orthophosphate <0\.005 mg P\/L/);
      const review=await section.evaluate(el=>el.matches('[data-review~="inflow"]'));
      assert.equal(review,id==='77',label+' inflow review');
      if(id==='77'){
        assert.ok(text.includes(date),label+' missing inflow date '+date);
        assert.ok(text.includes(String(flow)),label+' missing flow '+flow);
        assert.ok(text.includes('m³/s'),label+' missing flow unit');
      }else{
        const inflow=await section.locator('[data-option="inflow"]').innerText();
        assert.ok(!inflow.includes(date),label+' retained the previous inflow date');
        assert.ok(!inflow.includes(String(flow)),label+' retained the previous flow');
      }
      await page.evaluate(()=>document.fonts.ready);
      const overflow=await page.locator('#outlook, #ol-solutions, #ol-solutions [data-option]').evaluateAll(
        nodes=>nodes.filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.id||el.dataset.option));
      assert.deepEqual(overflow,[],label+' horizontal overflow');
      const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#ol-save').click()]);
      const report=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
      assert.equal(String(report.solutions.lake_id),id,label+' exported lake');
      assert.ok(Array.isArray(report.solutions.options),label+' exported options');
      assert.equal(report.solutions.options.length,3,label);
      assert.equal(report.solutions.local,null,label+' local report must not cross lakes');
      await download.delete();
      if(id==='1414')await localReview(section,page);
      assert.deepEqual(errors,[],label+' browser errors');
    }
    console.log('PASS · AlgaDoc solutions, lake changes and JSON export at '+width+' px');
  }finally{await page.close()}
}

(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
  try{for(const width of [320,1360])await test(browser,width)}
  finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
