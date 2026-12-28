// Check the rendered catalogue and the separate archived sample with a Russian browser locale.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');
const base = process.argv[2] || pathToFileURL(path.resolve(__dirname, '../design/AlgaDoc.html')).href;
const english = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../modules/outlook/AlgaDoc-taxa.en.json')));
const cyrillic = /\p{Script=Cyrillic}/u;

async function checkPage(page) {
  assert.equal(await page.locator('html').getAttribute('lang'), 'en');
  assert.equal(await page.locator('[lang|=ru]').count(), 0);
  const copy = await page.locator('body').evaluate(body => {
    const clone = body.cloneNode(true);
    clone.querySelectorAll('script,style').forEach(node => node.remove());
    const attributes = [...clone.querySelectorAll('[title],[aria-label],[placeholder],[alt]')]
      .flatMap(node => ['title','aria-label','placeholder','alt'].map(key => node.getAttribute(key)));
    return [clone.textContent, ...attributes].join(' ').match(/.{0,50}\p{Script=Cyrillic}.{0,50}/u)?.[0];
  });
  assert.equal(copy, undefined);
}

async function checkStaleCatalogue(browser) {
  const page = await browser.newPage({locale:'ru-RU'});
  page.setDefaultTimeout(5000);
  const rows = require('../design/globe/assets/AlgaDoc-taxa.json');
  const stale = {...rows, C01:{...rows.C01, regional:'Тайху, Китай', rank:'Исторические записи'}};
  const html = '<!doctype html><html lang="en"><body><script src="taxa.js"></script>'+
    '<script>document.body.insertAdjacentHTML("beforeend",taxonReference.panel());taxonReference.connect(null)</script>';
  let requests, staleCount;
  await page.route('**/*', route => {
    const {pathname} = new URL(route.request().url());
    if (pathname === '/') return route.fulfill({contentType:'text/html',body:html});
    if (pathname === '/taxa.js') return route.fulfill({path:path.resolve(__dirname,'../design/globe/taxa.js')});
    if (pathname === '/assets/AlgaDoc-taxa.json') return route.fulfill({json:++requests <= staleCount ? stale : rows});
    return route.abort();
  });
  const toggle = page.locator('#taxon-ref summary');
  for (staleCount of [1,2]) {
    requests = 0;
    await page.goto('https://algadoc.test/');
    await toggle.click();
    if (staleCount === 2) {
      await page.getByText(/reopen to retry/i).waitFor();
      assert.equal(requests, 2);
      await checkPage(page);
      await toggle.click();
      await toggle.click();
    }
    await page.locator('#taxon-ref select').selectOption('C01');
    const text = await page.locator('.ol-profile').innerText();
    assert.ok(text.includes(english.C01.regional) && text.includes(english.C01.rank));
    assert.equal(requests, staleCount + 1);
    await checkPage(page);
  }
  await page.close();
}

async function run(browser, width, height) {
  const page = await browser.newPage({viewport:{width,height}, locale:'ru-RU', reducedMotion:'reduce',
    isMobile:width < 600, hasTouch:width < 600});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(45000);
  if (base.startsWith('file:')) await page.context().setOffline(true);
  const shot = async name => {
    if (process.env.ALGADOC_SHOTS) await page.screenshot({
      path:path.join(process.env.ALGADOC_SHOTS, 'AlgaDoc-'+name+'-'+width+'.png')
    });
  };
  await page.goto(base+'#outlook', {waitUntil:'domcontentloaded'});
  await page.locator('#taxon-ref summary').click();
  const select = page.locator('#taxon-ref select');
  await select.waitFor();
  await page.evaluate(() => document.fonts.ready);
  const codes = await select.evaluate(s => [...s.options].map(o => o.value));
  assert.ok(codes.length >= 89);
  assert.deepEqual(codes, Object.keys(english));
  const profiles = await select.evaluate(s => [...s.options].map(o => {
    s.value = o.value;
    s.dispatchEvent(new Event('change'));
    const profile = document.querySelector('.ol-profile');
    return {code:o.value, text:profile.textContent, overflow:profile.scrollWidth-profile.clientWidth};
  }));
  for (const {code,text,overflow} of profiles) {
    assert.doesNotMatch(text, cyrillic, code);
    for (const [field,value] of Object.entries(english[code])) {
      assert.ok(text.includes(value),code+' missing '+field);
    }
    assert.ok(overflow <= 2,code+' overflows by '+overflow+'px');
  }
  await page.locator('#taxon-ref input[type=search]').fill('Cyanobacterium');
  assert.ok(await select.locator('option[value=C01]').count());
  await select.selectOption('C01');
  await page.locator('#taxon-ref input[type=number]').fill('50');
  await page.locator('.ol-profile .ol-label').first().evaluate(el=>el.scrollIntoView({block:'center'}));
  await checkPage(page);
  await shot('taxon');
  await page.locator('#ol-close').click();
  await page.locator('#loading').waitFor({state:'hidden'});
  if (width < 600) {
    await page.setViewportSize({width:320,height:480});
    await page.locator('#query').fill('כנרת');
    await page.locator('#clear').tap({timeout:5000});
    assert.equal(await page.locator('#query').inputValue(),'');
    await page.locator('#list button').first().tap({timeout:5000});
    await page.locator('#back').click();
    await page.setViewportSize({width,height});
  }
  await page.locator('#query').fill('Кинерет');
  await page.locator('#matches .site').first().waitFor();
  assert.match(await page.locator('#matches').innerText(),/Lake Kinneret/);
  await checkPage(page);
  await page.locator('#clear').click();
  assert.equal(await page.locator('#query').inputValue(),'');
  assert.ok(await page.locator('#list button').first().isVisible());
  assert.ok(await page.locator('#matches').isHidden());
  if (width < 600) {
    await page.locator('#query').fill('Кинерет');
    await page.locator('#matches .site').first().tap();
    assert.match(await page.locator('#name').innerText(),/Kinneret/);
  } else {
    await page.locator('#list button').first().click();
  }
  await page.locator('#stationLink').click();
  const name = page.locator('#pointName');
  await name.fill('');
  await page.locator('#pointSave').click();
  assert.equal(await name.evaluate(e=>e.validationMessage),'Enter a name.');
  await name.fill('Sample');
  assert.ok(await name.evaluate(e=>e.validity.valid));
  await page.selectOption('#pointRole','intake');
  const opening = page.locator('#filterSize');
  await opening.fill('-1');
  await page.locator('#pointSave').click();
  assert.match(await opening.evaluate(e=>e.validationMessage), /at least 0\.001/);
  await opening.fill('20');
  assert.ok(await opening.evaluate(e=>e.validity.valid));
  await page.locator('#pointClose').click();
  await page.locator('#back').click();
  await page.goto(base+'#satellite/kinneret-tal-a/2018-01-11',{waitUntil:'domcontentloaded'});
  await page.locator('#sh-sizes input').fill('20');
  const sample = await page.locator('#sh-sizes').innerText();
  assert.match(sample,/vs opening/i);
  assert.ok(sample.includes(english.C02.filter) && sample.includes(english.C02.analyte));
  await checkPage(page);
  await page.locator('#sh-sizes').evaluate(el=>el.scrollIntoView({block:'center'}));
  await shot('archived-sample');
  assert.deepEqual(errors,[]);
  console.log(width,profiles.length,'English profiles, search and archived C02 passed');
  await page.close();
}

(async () => {
  const browser = await chromium.launch({channel:process.env.BROWSER || 'chrome',args:['--lang=ru-RU','--enable-unsafe-swiftshader']});
  try {
    await checkStaleCatalogue(browser);
    await run(browser,1360,860);
    await run(browser,390,844);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode=1; });
