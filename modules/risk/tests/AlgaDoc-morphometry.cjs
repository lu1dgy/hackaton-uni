// Read-only panel test. The one edited sample is confined to the in-memory simulation.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {chromium} = require('playwright');
const rows = require('../species.json');
const fields = ['cell_diameter','cell_length','cell_width','colony_diameter','filament_width','filament_length'];

async function verify(page, url) {
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()); });
  await page.goto(url);
  await page.locator('#operator .sizes').waitFor();
  const response = () => page.locator('#uiResponse').textContent();
  const before = await response();
  assert.equal(JSON.parse(before).risk.mode, 'simulation');
  await page.click('#atlasOpen');
  await page.locator('#atlas[open]').waitFor();
  const select = page.locator('#taxon');
  assert.equal(await select.locator('option').count(), rows.length);
  let reviewed = 0, missing = 0, applicable = 0;
  for (const ref of rows) {
    await select.selectOption(ref.taxon_id);
    const shown = await page.locator('#atlasCard .dimension').evaluateAll(nodes =>
      Object.fromEntries(nodes.map(e => [e.dataset.field, {
        value: e.querySelector('b').innerText, text: e.innerText,
        urls: [...e.querySelectorAll('a')].map(a => a.getAttribute('href'))
      }])));
    for (const key of fields) {
      const status = ref[key+'_status'], row = shown[key];
      if (status === 'not_applicable') { assert.ok(!row); continue; }
      applicable++;
      if (status === 'no_data') missing++;
      assert.equal(row.value, status === 'no_data' ? 'Нет данных' : ref[key+'_um']+' мкм', ref.code+key);
      const note = ref.morphometry_review?.[key];
      if (note) {
        reviewed++;
        assert.ok(row.text.includes(note.note_ru), ref.code+key);
        assert.ok(row.text.includes(note.reviewed_on));
        assert.deepEqual(row.urls, note.sources.map(s => s.url));
        for (const item of note.sources) assert.ok(row.text.includes(item.locator), ref.code+key);
      } else {
        assert.ok(row.urls.includes(ref.source_urls[ref[key+'_source_id']]), ref.code+key);
      }
    }
  }
  assert.deepEqual([rows.length, applicable, reviewed, missing], [89,253,73,35]);
  for (const [code,width,height] of [['C19',1240,970],['M48',390,844]]) {
    await page.keyboard.press('Escape');
    await page.setViewportSize({width,height});
    await page.click('#atlasOpen');
    await select.selectOption(code);
    const dialog = page.locator('#atlas');
    if (code==='M48') {
      for (const key of ['cell_diameter','cell_length'])
        await dialog.locator('[data-field='+key+'] summary').click();
    }
    await dialog.evaluate(d => d.scrollTop=0);
    assert.ok(await dialog.evaluate(d => d.scrollWidth <= d.clientWidth));
    if (process.argv[2]) {
      fs.mkdirSync(process.argv[2], {recursive:true});
      await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
      await page.screenshot({path:path.join(process.argv[2], 'AlgaDoc-'+code+'.png')});
    }
  }
  await page.keyboard.press('Escape');
  assert.equal(await response(), before);
  await page.setViewportSize({width:1280,height:900});
  await page.click('#edit');
  const data = JSON.parse(await page.inputValue('#json'));
  const ref = rows.find(r => r.code==='M48');
  Object.assign(data.operator.samples[0], {taxon_id:ref.legacy_id, original_name:ref.scientific_name});
  await page.fill('#json', JSON.stringify(data));
  await page.click('#inputForm button.accent');
  await page.locator('#operator .dimension.gap').waitFor();
  const after = JSON.parse(await response());
  assert.deepEqual(after.operator_checks.species.reference, ref);
  assert.deepEqual(after.risk, JSON.parse(before).risk);
  assert.equal(after.operator_checks.species.sample.mode, 'simulation');
  await page.click('#operator [data-field=cell_width] summary');
  assert.ok((await page.locator('#operator [data-field=cell_width]').innerText()).includes(
    ref.morphometry_review.cell_width.note_ru));
  await page.click('#reset');
  assert.equal(await response(), before);
  await page.locator('#places button').filter({hasText:'Бива'}).first().click();
  assert.equal(await page.locator('#operator .sizes').count(), 0);
  const archive = await response();
  assert.equal(JSON.parse(archive).operator_checks.species.status, 'unknown');
  await page.click('#atlasOpen');
  await select.selectOption('C19');
  await page.keyboard.press('Escape');
  assert.equal(await response(), archive);
  await page.goto(url+'#taxon=C19');
  await page.reload();
  await page.locator('#atlas[open]').waitFor();
  assert.equal(await select.inputValue(), 'C19');
  assert.equal(await response(), before);
  assert.deepEqual(errors, []);
  console.log({taxa:rows.length, applicable, reviewed, missing, errors});
}

(async () => {
  const server = spawn(process.env.PYTHON || 'python3', ['-B','-m','modules.risk.dashboard','--no-browser'],
    {cwd:path.resolve(__dirname,'../../..'), stdio:['ignore','pipe','inherit']});
  let browser;
  try {
    const line = await Promise.race([once(server.stdout,'data'),
      once(server,'exit').then(() => {throw Error('Dashboard stopped')})]);
    const url = String(line[0]).match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
    browser = await chromium.launch({channel:process.env.BROWSER || 'chrome'});
    await verify(await browser.newPage(),url);
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
})().catch(e => {console.error(e);process.exitCode=1});
