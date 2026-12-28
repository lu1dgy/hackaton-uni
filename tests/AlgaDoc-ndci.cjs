// Test the real offline atlas, including a lake outside the full example cards.
'use strict';
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {resolve} = require('node:path');
const {chromium} = require('playwright');
const book = require('../design/globe/assets/AlgaDoc-outlook.json');
const file = pathToFileURL(resolve(__dirname, '../design/AlgaDoc.html')).href;

(async()=>{
  const browser = await chromium.launch({channel:process.env.BROWSER || 'chrome',args:['--enable-unsafe-swiftshader']});
  try{
    for(const width of [320, 1280]){
      const page = await browser.newPage({viewport:{width,height:860}});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.context().setOffline(true);
      await page.clock.setFixedTime(new Date(book.issued+'T08:00:00Z'));
      await page.goto(file+'#outlook/1414',{waitUntil:'domcontentloaded'});
      await page.locator('#ol-imagery > summary').click();
      await page.waitForSelector('#ol-view .ol-ndci');
      const rows = page.locator('#ol-view .ol-ndci');
      assert.equal(await rows.count(),2);
      assert.match(await rows.first().innerText(),/Station A[\s\S]*\+0\.061585/);
      assert.match(await rows.last().innerText(),/Observed lake area[\s\S]*\+0\.052102/);
      assert.match(await page.locator('.ol-ndci-gap').innerText(),/Control point.*over 21 days/);
      assert.ok(await page.locator('#outlook').evaluate(el=>el.scrollWidth<=el.clientWidth));
      const checks = await page.locator('#ol-view').textContent();
      assert.match(checks,/Confirmed receipt times through .*0 test weeks/);
      assert.match(checks,/Simulation only · assumed 48 h delay/);
      await page.locator('[data-station]').first().click();
      await page.waitForSelector('#sh-change');
      assert.match(await page.locator('#sh-change').innerText(),/\+0\.061585/);
      await page.locator('#sh-close').click();
      await page.goto(file+'#outlook/66');
      await page.waitForFunction(()=>document.querySelector('#ol-view h2')?.textContent.includes('Saint Clair'));
      await page.locator('#ol-imagery > summary').click();
      assert.equal(await rows.count(),1);
      assert.match(await rows.innerText(),/Observed lake area/);
      assert.equal(await page.locator('[data-station]').count(),0);
      await page.goto(file+'#outlook/18');
      await page.waitForFunction(()=>document.querySelector('#ol-view h2')?.textContent.includes('Malawi'));
      await page.locator('#ol-imagery > summary').click();
      assert.match(await page.locator('#ol-view').innerText(),/NDCI change · insufficient data/);
      assert.equal(await rows.count(),0);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log('PASS · AlgaDoc offline NDCI, station history, summary and gaps at '+width+' px');
    }
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
