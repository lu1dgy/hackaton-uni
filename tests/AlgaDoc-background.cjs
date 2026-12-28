// Offline Chrome integration. Only the two upstream inputs are generated.
// The actual risk module, HTTP server, browser and SQLite store run unchanged.
'use strict';
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {setTimeout: pause} = require('node:timers/promises');
const {chromium} = require('playwright');

const python = process.env.PYTHON || path.join(os.homedir(), '.cache/algadoc/venv/bin/python3');
const site = {lat:32.82058, lon:35.58735, name:'AlgaDoc test station'};
const fixture = `
from datetime import UTC, datetime, timedelta

def stamp(t):
    return t.isoformat().replace("+00:00","Z")

def weather(req):
    now = datetime.now(UTC)
    start = now.replace(minute=0, second=0, microsecond=0)
    return dict(mode="live", source="AlgaDoc test", limitation="Synthetic weather",
                available_at=stamp(now), issued_at=None,
                forecast=[dict(for_time=stamp(start+timedelta(hours=i)), air_temp_c=20,
                         wind_m_s=1.2, wind_from_deg=120, precip_mm=0, shortwave_w_m2=45)
                         for i in range(1, 25)])

def water(req):
    rows = [dict(observed_at=t, value=value, metric="ndci", unit="1",
                 valid_pixels=25, total_pixels=25, area_m2=10000,
                 source="AlgaDoc test", scene_id="test-"+t[:10]) for t,value in SCENES]
    return dict(mode="live", source="AlgaDoc test", limitation="Synthetic water",
                available_at=stamp(datetime.now(UTC)), observations=rows)
`;

async function main() {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'AlgaDoc-background-'));
  const provider = path.join(dir,'AlgaDoc-fixture.py');
  const time = Date.now();
  const older = [new Date(time-3*86400000).toISOString(), -0.1];
  const earlier = [new Date(time-2*86400000).toISOString(), -0.09];
  const latest = [new Date(time-86400000).toISOString(), -0.01];
  const errors = [];
  let server, browser, page, url;
  async function setScenes(scenes){
    // Atomic fixture replacement changes the provider's mtime, just as an
    // upstream refresh would. Never edit the atlas cache or its event rows.
    const tmp = provider + '.tmp';
    await fs.writeFile(tmp, fixture + '\nSCENES = ' + JSON.stringify(scenes) + '\n');
    await fs.rename(tmp, provider);
  }
  async function start(){
    server = spawn(python, ['-B','design/globe/serve_depth.py','--port','0','--cache-dir',dir,
                           '--monitor-interval','1'], {
      cwd:path.join(__dirname, '..'), stdio:['ignore','pipe','pipe'],
      env:{...process.env, ALGADOC_CACHE_DIR:dir, ALGADOC_WATER_PROVIDER:provider+':water',
           ALGADOC_WEATHER_PROVIDER:provider+':weather', ALGADOC_RISK_PROVIDER:''},
    });
    server.stderr.on('data', b=>{if(/Traceback|Exception|Error:/.test(b))console.error(String(b))});
    const [chunk] = await once(server.stdout,'data',{signal:AbortSignal.timeout(15000)});
    url = chunk.toString().match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
    assert.notEqual(new URL(url).port,'8123');
  }
  async function stop(){
    if(server?.pid && server.exitCode===null && !server.signalCode){
      const done = once(server,'exit');
      server.kill('SIGINT');
      await done;
    }
    server = null;
  }
  async function reopen(){
    browser = await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
    page = await browser.newPage({viewport:{width:1440,height:920},reducedMotion:'reduce'});
    page.on('pageerror', e=>errors.push(e.message));
    await page.route('**/*', route=>route.request().url().startsWith(url)?route.continue():route.abort());
    await page.goto(url);
    await page.locator('#loading').waitFor({state:'hidden'});
    assert.equal(await page.textContent('#mode span'),'Live');
  }
  async function closeBrowser(){ await browser.close(); browser = null; }
  async function get(route){
    const response = await fetch(url+route,{signal:AbortSignal.timeout(3000)});
    assert.equal(response.status,200);
    return response.json();
  }
  async function waitForCheck(predicate){
    const end = Date.now()+20000;
    let info;
    while (Date.now()<end) {
      info = await get('monitoring');
      if (predicate(info)) return info;
      await pause(150);
    }
    assert.fail('Unexpected server checks '+JSON.stringify(info));
  }
  const badge = async n=>assert.equal(await page.getAttribute('#bell','aria-label'),'Notifications, '+n+' unread');
  const sync = ()=>page.waitForFunction(()=>!localStorage.getItem('algadoc.monitor.v1.outbox'));
  const model = status=>page.waitForFunction(s=>document.querySelector('#statusMode').textContent==='Model' &&
    document.querySelector('#status').getAttribute('data-state')===s,status,{timeout:20000});
  try {
    await setScenes([earlier, older]);
    await start();
    await reopen();
    await page.fill('#query',site.lat+', '+site.lon);
    await page.click('#matches button');
    await model('routine');
    await page.click('#stationLink');
    await page.fill('#pointName',site.name);
    await page.click('#pointSave');
    await sync();
    await badge(0);
    const before = await waitForCheck(m=>m.checks[0]?.status==='routine');
    assert.equal(before.updates.length,0);
    const key = before.checks[0].key;
    assert.ok(key.endsWith('@32.820580,35.587350'));
    await closeBrowser();
    const baseline = await get('workspace');
    assert.equal(baseline.state.following.length,1);
    assert.equal(baseline.state.saved[key].lastStatus,'routine');
    assert.equal(baseline.state.updates.length,0);
    const closed = Date.now();
    await setScenes([latest, earlier]);
    const journal = await waitForCheck(m=>m.history.filter(c=>c.status==='watch').length>=2);
    assert.equal(journal.updates.length,1);
    const [change] = journal.updates;
    const id = key+'/risk/routine/watch/'+latest[0];
    assert.equal(change.id,id);
    assert.equal(change.previous,'routine');
    assert.equal(change.status,'watch');
    assert.equal(change.live,true);
    assert.ok(Date.parse(change.asOf)>=closed);
    assert.deepEqual(await get('workspace'),baseline);
    console.log('AlgaDoc background: Chrome closed, two Watch checks, one transition',id);

    await reopen();
    await badge(1);
    await sync();
    assert.deepEqual((await get('workspace')).state.updates.map(e=>e.id),[id]);
    await closeBrowser();
    await stop();
    await start();
    await reopen();
    await badge(1);
    await page.click('#bell');
    const notification = page.locator('#messages .event');
    assert.equal(await notification.count(),1);
    assert.equal(await notification.locator('b').textContent(),site.name);
    assert.match(await notification.textContent(),/Routine → Watch/);
    await notification.click();
    await model('watch');
    assert.equal(await page.textContent('#coords'),'32.820580, 35.587350');
    await badge(0);
    await sync();
    const consumed = (await get('workspace')).state;
    assert.deepEqual(consumed.read,[id]);
    assert.deepEqual(consumed.updates.map(e=>e.id),[id]);
    assert.equal(consumed.saved[key].lastStatus,'watch');
    await closeBrowser();
    await reopen();
    await badge(0);
    await page.click('#bell');
    assert.equal(await page.locator('#messages .event').count(),1);
    assert.equal(await page.locator('#messages .event.unread').count(),0);
    assert.deepEqual((await get('monitoring')).updates.map(e=>e.id),[id]);
    assert.deepEqual(errors,[]);
    console.log('AlgaDoc passed: one alert across browser and server restarts, correct coordinates, read state retained');
  } finally {
    await browser?.close();
    await stop();
    await fs.rm(dir,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1});
