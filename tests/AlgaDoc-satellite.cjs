// Verifies the packaged atlas, actual HTTP workers and a provider outage in a private cache.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {once} = require('node:events');
const {spawn} = require('node:child_process');
const {chromium} = require('playwright');
const root = path.resolve(__dirname, '..');
const python = process.env.PYTHON || path.join(os.homedir(), '.cache/algadoc/venv/bin/python3');

async function main() {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(),'AlgaDoc-satellite-'));
  const errors = [];
  const saved = JSON.parse(await fs.readFile(path.join(root, 'design/globe/assets/AlgaDoc-satellite-history.json'))).archives;
  const site = id => saved.find(a => a.site.site_id === id);
  const station = site('kinneret-tal-a');
  let chrome, server, url, page;
  const shot = async name => {
    if (process.env.ALGADOC_SHOTS) await page.screenshot({path:path.join(process.env.ALGADOC_SHOTS, 'AlgaDoc-satellite-'+name+'.png')});
  };
  async function start(outage) {
    const options = {ALGADOC_WATER_PROVIDER:'off',ALGADOC_WEATHER_PROVIDER:'off'};
    if (outage) Object.assign(options, {HTTPS_PROXY:'http://127.0.0.1:1',https_proxy:'http://127.0.0.1:1',NO_PROXY:''});
    server = spawn(python,['-B','design/globe/serve_depth.py','--port','0','--cache-dir',dir,'--monitor-interval','0'],
      {cwd:root,env:{...process.env,...options},stdio:['ignore','pipe','pipe']});
    server.stderr.on('data',buf=>{if (/Traceback|Exception/.test(buf)) errors.push(String(buf))});
    const [buf] = await once(server.stdout,'data',{signal:AbortSignal.timeout(15000)});
    url = String(buf).match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
  }
  async function stop() {
    if (server?.pid && server.exitCode === null) {
      const exit = once(server,'exit');
      server.kill('SIGINT');
      await exit;
    }
  }
  async function visit(base, mobile=false) {
    page = await chrome.newPage({viewport:mobile ? {width:390,height:844} : {width:1440,height:920}, reducedMotion:'reduce'});
    page.on('pageerror',err=>errors.push(String(err)));
    if (base.startsWith('file:')) await page.context().setOffline(true);
    await page.goto(base+'#satellite/kinneret-tal-a');
    await page.waitForSelector('#sh-plot circle');
    await page.locator('#loading').waitFor({state:'hidden'});
    assert.equal(await page.locator('#sh-date option').count(),station.days.length);
    assert.equal(await page.locator('#sh-plot circle').count(),station.days.length+1);
    assert.equal(await page.locator('#sh-scene').getAttribute('href'),station.days.at(-1).source);
    assert.ok(await page.locator('#satellite-history').evaluate(d=>d.scrollWidth<=d.clientWidth));
    assert.equal(await page.isVisible('#sh-load'),!base.startsWith('file:'));
  }
  const click = s => page.locator(s).click();
  async function select(id) {
    const index = saved => saved==='kinneret-tal-a' ? 0 : saved==='kinneret-control' ? 1 : 2;
    await page.selectOption('#sh-site',{index:index(id)});
    await page.waitForFunction(n=>document.querySelector('#sh-date').length===n,site(id).days.length);
    assert.equal(await page.locator('#sh-scene').getAttribute('href'),site(id).days.at(-1).source);
    assert.equal(await page.isVisible('#sh-weekly'),id==='kinneret-tal-a');
  }
  async function submit(first, last=first) {
    if (!await page.isVisible('#sh-start')) await click('#sh-load summary');
    await page.fill('#sh-start',first);
    await page.fill('#sh-end',last);
    const response = page.waitForResponse(r=>r.url().endsWith('/observations/satellite')&&r.request().method()==='POST');
    await click('#sh-submit');
    assert.equal((await response).status(),202);
    await page.waitForFunction(()=>!document.querySelector('#sh-submit').disabled, null, {timeout:120000});
  }
  try {
    chrome = await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
    const file = pathToFileURL(path.join(root,'design/AlgaDoc.html')).href;
    await visit(file);
    await shot('offline');
    await click('#sh-months summary');
    await page.fill('#sh-inspect','2026-12-15');
    assert.match(await page.textContent('#sh-results'),/Cloud or shadow/);
    await page.fill('#sh-inspect','2026-12-16');
    assert.match(await page.textContent('#sh-results'),/No scene/);
    await page.fill('#sh-inspect','2026-12-25');
    assert.match(await page.textContent('#sh-results'),/NDCI/);
    assert.match(await page.textContent('#sh-conditions'),/86\/168/);
    const [log] = await Promise.all([page.waitForEvent('download'),click('#sh-log')]);
    assert.equal((await fs.readFile(await log.path(),'utf8')).trim().split('\n').length,station.scenes.length+1);
    await click('#sh-months summary');
    await click('#sh-weekly > summary');
    assert.match(await page.textContent('#sh-overlap'),/55\/77/);
    await page.selectOption('#sh-event','2018-01-04');
    assert.equal(await page.textContent('#sh-biomass'),'0');
    assert.ok(await page.isVisible('#sh-gap'));
    await page.selectOption('#sh-event','2020-12-03');
    await click('#sh-pick');
    assert.match(await page.textContent('#sh-capture'),/1 Dec 2020/);
    assert.match(await page.textContent('#sh-conditions'),/Total precipitation/);
    await shot('comparison');
    await page.selectOption('#sh-year','2020');
    assert.equal(await page.locator('#sh-date option').count(),50);
    const [download] = await Promise.all([page.waitForEvent('download'),click('#sh-download')]);
    const csv = (await fs.readFile(await download.path(),'utf8')).trim().split(/\r?\n/);
    assert.equal(csv.length,51);
    assert.ok(csv[1].includes(station.days.find(r=>r.observed_at.startsWith('2020')).available_at));
    await select('kinneret-control');
    await select('tahoe');
    await shot('tahoe');
    await click('#sh-close');
    await page.fill('#query','32.82058, 35.58735');
    await page.getByRole('button',{name:/^Open coordinates/}).click();
    await click('[data-view=history]');
    await click('#satelliteArchive');
    await page.waitForSelector('#sh-plot circle');
    assert.equal(await page.locator('#sh-date option').count(),station.days.length);
    await page.close();
    console.log('Offline, weekly comparison, CSV, site switch and History navigation passed');
    await start(true);
    await visit(url,true);
    await shot('mobile');
    await click('#sh-months summary');
    assert.equal(await page.locator('#sh-breakdown tr').count(),station.months.length);
    await shot('gaps');
    await click('#sh-months summary');
    await submit('2018-03-12');
    assert.match(await page.textContent('#sh-status'),/retry/i);
    assert.equal(await page.locator('#sh-date option').count(),station.days.length);
    await shot('outage');
    await page.close();
    await stop();
    console.log('Mobile and source outage passed');
    await start(false);
    await visit(url);
    await submit('2018-03-12');
    assert.ok(!await page.isVisible('#sh-message'),await page.textContent('#sh-status'));
    const api = async q => (await fetch(url+'observations/satellite?'+q)).json();
    const response = await api('lat=32.82058&lon=35.58735');
    assert.equal(response.status,'ready');
    assert.deepEqual(response.archive.days,station.days);
    assert.deepEqual(response.archive.weekly.pilot,station.weekly.pilot);
    assert.equal((await api('lat=32.820581&lon=35.58735')).archive,null);
    assert.equal((await api('lat=31.25&lon=34.8')).archive.days.length,0);
    await click('#sh-close');
    await page.fill('#query','-12.04, 34.5');
    await page.getByRole('button',{name:/^Open coordinates/}).click();
    await click('[data-view=history]');
    await click('#satelliteArchive');
    await page.waitForSelector('#sh-area');
    assert.equal(await page.locator('#sh-date option').count(),site('malawi-open').days.length);
    await submit('2026-12-20');
    await page.waitForSelector('#sh-plot circle');
    const lake = (await api('lat=-12.04&lon=34.5')).archive;
    assert.deepEqual(lake.days,site('malawi-open').days);
    assert.equal(lake.days.at(-1).observed_at.slice(0,10),'2026-12-20');
    assert.equal(lake.weekly,undefined);
    await submit('2026-12-20');
    assert.deepEqual((await api('lat=-12.04&lon=34.5')).archive.days,lake.days);
    await shot('malawi');
    console.log('Recovery, coordinate isolation, saved point and repeat passed',lake.days.at(-1).scene_id);
    assert.deepEqual(errors,[]);
  } catch(e) {
    if(page && !page.isClosed()) {
      await shot('failure');
      console.log((await page.locator('#satellite-history').textContent().catch(()=>''))?.slice(0,500));
    }
    console.log(errors);
    throw e;
  } finally {
    await chrome?.close();
    await stop();
    await fs.rm(dir,{recursive:true,force:true});
  }
}
main().catch(error=>{console.error(error);process.exitCode=1});
