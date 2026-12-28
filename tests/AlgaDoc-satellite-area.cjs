// Both hash navigation and Point history must work without live observations.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');
const arg = process.argv[2];
const remote = arg?.startsWith('https://');
const portable = !remote && arg;
const root = path.resolve(__dirname,'../design/globe');
const base = remote ? arg : portable ? pathToFileURL(path.resolve(portable)).href : 'http://algadoc.test/';
const examples = [
  ['malawi',18,9,1,'0.22449','0.030120','71.3%','+0.194370'],
  ['titicaca',78,14,6,'−0.00605','−0.008895','85.0%','+0.002845'],
  ['garda',1282,7,3,'−0.18585','−0.169031','64.0%','−0.016819']
];

async function test(browser,width) {
  const page = await browser.newPage({viewport:{width,height:850},reducedMotion:'reduce'});
  const errors = [];
  page.on('pageerror',e => errors.push(e.message));
  page.setDefaultTimeout(remote?45000:8000);
  await page.clock.setFixedTime(new Date('2026-12-28T08:00:00Z'));
  if (portable) await page.context().setOffline(true);
  else if(!remote) await page.route('**/*', route=>{
    const url=new URL(route.request().url());
    if(url.origin!=='http://algadoc.test')return route.abort();
    if(url.pathname==='/observations/status')return route.fulfill({json:{enabled:false}});
    if(url.pathname.startsWith('/observations/'))return route.fulfill({status:204});
    const file=path.resolve(root,url.pathname==='/'?'index.html':'.'+decodeURIComponent(url.pathname));
    if(!file.startsWith(root+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
    return route.fulfill({path:file});
  });
  const text = id=>page.textContent('#sh-'+id);
  async function download(selector) {
    const [file] = await Promise.all([page.waitForEvent('download'),page.click(selector)]);
    const data = fs.readFileSync(await file.path(),'utf8');
    await file.delete();
    return data.trim().split(/\r?\n/);
  }
  for (const [name,id,n,m,point,median,cover,diff] of examples) {
    await page.goto(base+'#satellite/'+name+'-open',{waitUntil:'domcontentloaded'});
    await page.waitForSelector('#sh-area');
    assert.equal(await page.locator('#sh-date option').count(),n);
    assert.equal(await page.locator('#sh-plot path').count(),m);
    assert.equal(await text('area-point'),point);
    assert.equal(await text('area-lake'),median);
    assert.equal(await text('area-cover'),cover+' coverage');
    assert.equal(await text('area-diff'),diff);
    assert.ok((await text('area-note')).includes('HydroLAKES '+id));
    assert.ok(await page.locator('#satellite-history').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    if (process.env.ALGADOC_SHOTS && id===18)
      await page.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-area-'+width+'.png')});
    const csv = await download('#sh-download');
    assert.equal(csv.length,n+1);
    assert.match(csv[0],/area_ndci_median/);
    assert.ok(csv.at(-1).includes(String(Number(median.replace('−','-')))));
    if (id===18) {
      assert.equal(await text('delta'),'+0.200610 NDCI');
      await page.click('#sh-prev');
      assert.equal(await text('area-diff'),'—');
      assert.equal(await text('area-lake'),'—');
      assert.match(await text('area-note'),/No usable area median/);
      assert.equal(await text('delta'),'');
      await page.click('#sh-months > summary');
      assert.equal((await download('#sh-summary')).length,4);
    }
    await page.click('#sh-close');
    await page.goto(base+'#outlook/'+id,{waitUntil:'domcontentloaded'});
    await page.waitForFunction(name=>document.querySelector('#ol-view h2')?.textContent.toLowerCase().includes(name),name);
    await page.locator('#ol-view [data-station]').first().click();
    await page.waitForSelector('#sh-area');
    assert.equal(await text('area-diff'),diff);
    await page.click('#sh-close');
    await page.click('#ol-close');
  }
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('PASS · AlgaDoc area medians, station links, CSV, gaps at '+width+' px');
}
(async()=>{
  const browser = await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
  try {for(const width of [320,1360])await test(browser,width)}
  finally {await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
