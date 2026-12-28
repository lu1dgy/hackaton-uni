// Live browser smoke test. All writes go to a new, temporary workspace.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {chromium} = require('playwright');

async function verify(page,url) {
  const errors = [], received = [];
  page.on('pageerror',error => errors.push(error.message));
  page.on('response',async response => {
    const u = new URL(response.url());
    if (u.pathname.startsWith('/observations/') && u.searchParams.get('reservoir_id') === 'baikal' && response.ok())
      received.push({type:u.pathname.split('/').pop(),value:await response.json()});
  });
  const get = type => received.filter(r=>r.type===type).at(-1)?.value;
  const lake = name => page.locator('#list button').filter({hasText:name}).click();
  const click = selector => page.locator(selector).click();
  const model = () => page.waitForFunction(()=>document.querySelector('#statusMode').textContent==='Model',null,{timeout:125000});
  const badge = () => page.locator('#bell').getAttribute('aria-label');
  const workspace = async () => (await (await page.request.get(url+'workspace')).json()).state;
  await page.goto(url);
  await page.locator('#loading').waitFor({state:'hidden'});
  assert.equal(await page.locator('#mode span').textContent(),'Live');
  await lake('Baikal');
  await model();
  const risk = get('risk'), water = get('water'), weather = get('weather');
  for (const block of [weather,water,risk]) {
    assert.equal(block.mode,'live');
    assert.deepEqual([block.lat,block.lon],[53.5,108]);
  }
  assert.equal(risk.input_times.water,water.available_at);
  assert.equal(risk.input_times.weather,weather.available_at);
  assert.equal(await page.locator('#status').getAttribute('data-state'),risk.status);
  assert.equal(await page.locator('#reason').textContent(),risk.summary);
  assert.ok((await page.locator('#evidence').textContent()).includes(risk.data_quality.level));
  if (risk.status==='unknown') {
    assert.equal(risk.as_of,risk.valid_until);
    assert.ok(Date.parse(risk.recheck_at)>Date.parse(risk.as_of));
  }
  await click('#follow');
  const expected = ['watch','priority'].includes(risk.status)?1:0;
  assert.equal(await badge(),'Notifications, '+expected+' unread');
  await click('#views [data-view=weather]');
  assert.equal(await page.locator('#forecastHour').getAttribute('max'),String(weather.forecast.length-1));
  await page.locator('#forecastHour').press('End');
  assert.ok((await page.locator('#valid').textContent()).includes(weather.forecast.at(-1).for_time.slice(11,16)));
  await click('#views [data-view=history]');
  assert.ok(await page.locator('.historical[data-sample]').count()>=11);
  await page.locator('.historical[data-sample]').last().click();
  assert.match(await page.locator('.reading a').getAttribute('href'),/^https:\/\/earth-search\./);
  const [file] = await Promise.all([page.waitForEvent('download'),click('#downloadReport')]);
  const report = await fs.readFile(await file.path(),'utf8');
  assert.ok(report.includes('Data quality') && report.includes('Open-Meteo'));
  await click('#back');
  await lake('Kinneret');
  await click('#bell');
  assert.equal(await page.locator('#messages .event').count(),expected);
  if (expected) {
    await click('#messages .event');
    await page.waitForFunction(()=>document.querySelector('#name').textContent==='Lake Baikal');
    await model();
  }
  assert.equal(await badge(),'Notifications, 0 unread');
  await page.waitForFunction(()=>!localStorage.getItem('algadoc.monitor.v1.outbox'));
  assert.equal((await workspace()).following.length,1);
  await page.reload();
  await page.locator('#loading').waitFor({state:'hidden'});
  await click('#mine');
  await click('#following button');
  await model();
  await page.context().setOffline(true);
  await page.waitForFunction(()=>document.querySelector('#mode span').textContent==='Archive');
  await click('#views [data-view=weather]');
  assert.match(await page.locator('.sourcebar').textContent(),/Archive/);
  await page.context().setOffline(false);
  await click('#views [data-view=overview]');
  await model();
  assert.equal(await badge(),'Notifications, 0 unread');
  await click('#bell');
  assert.equal(await page.locator('#messages .event').count(),expected);
  assert.deepEqual(errors,[]);
  console.log('AlgaDoc passed',risk.status,weather.forecast.length,'forecast hours,',expected,'notification(s)');
}

async function main(){
  const dir = await fs.mkdtemp(path.join(os.tmpdir(),'AlgaDoc-browser-'));
  const python = process.env.PYTHON || path.join(os.homedir(),'.cache/algadoc/venv/bin/python3');
  const server=spawn(python,['-B','design/globe/serve_depth.py','--port','0','--cache-dir',dir],
    {cwd:path.join(__dirname,'..'),stdio:['ignore','pipe','inherit']});
  let browser;
  try{
    const [chunk]=await once(server.stdout,'data',{signal:AbortSignal.timeout(15000)});
    const url=chunk.toString().match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
    browser=await chromium.launch({channel:process.env.BROWSER || 'chrome',args:['--enable-unsafe-swiftshader']});
    await verify(await browser.newPage({viewport:{width:1440,height:920},reducedMotion:'reduce'}),url);
  }finally{
    await browser?.close();
    if (server.exitCode===null && server.pid) {
      const done=once(server,'exit');
      server.kill('SIGINT');
      await done;
    }
    await fs.rm(dir,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1});
