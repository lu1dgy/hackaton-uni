// Two real Kinneret coordinates. Any user-entered equipment details are test
// fixtures in a disposable database. No records are written to the local atlas.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const {chromium}=require('playwright');
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function main(){
  const python=process.env.PYTHON||path.join(os.homedir(),'.cache/algadoc/venv/bin/python3');
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'AlgaDoc-night-'));
  const errors=[];
  let server,browser,page,url;
  async function start(){
    server=spawn(python,['-B','design/globe/serve_depth.py','--cache-dir',dir,'--monitor-interval','3','--port','0'],
      {cwd:path.join(__dirname,'..'),stdio:['ignore','pipe','pipe']});
    server.stderr.on('data',buf=>{if(/observations\/(risk|water|weather) [45]|Traceback|Exception/.test(buf))console.error(String(buf))});
    const [buf]=await once(server.stdout,'data',{signal:AbortSignal.timeout(15000)});
    url=buf.toString().match(/http:\/\/127.0.0.1:\d+\//)[0];
  }
  async function stop(){
    if(server?.pid&&server.exitCode===null){
      const wait=once(server,'exit');
      server.kill('SIGINT');await wait;
    }
  }
  async function visit(){
    page=await browser.newPage({viewport:{width:1440,height:920},reducedMotion:'reduce'});
    page.on('pageerror',e=>{errors.push(e.message);console.error(e)});
    await page.goto(url);
    await page.locator('#loading').waitFor({state:'hidden'});
    assert.equal(await page.locator('#mode span').textContent(),'Live');
  }
  const api=async route=>(await fetch(url+route)).json();
  const saved=async()=>(await api('workspace')).state;
  const synced=async()=>page.waitForFunction(()=>!localStorage.getItem('algadoc.monitor.v1.outbox'));
  const click=s=>page.locator(s).click();
  async function point(lat,lon){
    await page.fill('#query',lat+', '+lon);
    await page.getByRole('button',{name:/^Open coordinates/}).click();
    await page.waitForFunction(([lat,lon])=>chosen?.y===lat&&chosen?.x===lon,[lat,lon]);
    await page.waitForFunction(()=>document.querySelector('#statusMode').textContent==='Model',null,{timeout:120000});
    const info=await page.evaluate(()=>{
      const r=streams.get(chosen);
      return {x:chosen.x,y:chosen.y,status:r.risk.status,hours:r.weather.forecast.length,
        dates:r.water.observations.map(o=>o.observed_at),wind:r.weather.forecast[0].wind_from_deg,
        inputs:[r.water,r.weather,r.risk].map(v=>[v.lat,v.lon])};
    });
    console.log('Inputs',info);
    assert.deepEqual(info.inputs,Array(3).fill([lat,lon]));
    assert.equal(info.hours,24);assert.ok(info.dates.length>=1);
    await click('#stationLink');
  }
  const shot=async n=>{if(process.env.ALGADOC_SHOTS)await page.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-'+n+'.png')})};
  try{
    await start();
    browser=await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
    await visit();
    await point(32.82058,35.58735);
    await page.fill('#pointName','Open water');
    await click('#pointSave');await synced();
    await click('#back');
    await point(32.833,35.583);
    await page.fill('#pointName','Test intake');
    await page.selectOption('#pointRole','intake');
    await page.fill('#intakeDepth','7.5');await page.fill('#filterSize','45');
    await page.selectOption('#pointReference',{index:1});
    await shot('setup');
    assert.match(await page.textContent('#pointWind'),/m\/s/);
    await click('#pointSave');await synced();
    const before=await saved();
    assert.equal(before.following.length,2);
    assert.deepEqual(before.following.map(s=>[s.y,s.x]),[[32.82058,35.58735],[32.833,35.583]]);
    assert.equal(before.marks[0].station.source_id,before.marks[1].id);
    assert.equal(Object.keys(before.saved).length,2);
    await click('#stationLink');
    await page.selectOption('#actionKind','Reviewed observations');
    await page.fill('#actionNote','Check <b>notes</b> & timestamps');
    await click('#addAction');await synced();
    assert.equal((await saved()).actions.length,1);
    assert.equal(await page.locator('#pointEntries p b').count(),0);
    await shot('log');
    await click('#pointClose');
    await click('[data-view=history]');await click('#weatherArchive');
    await page.locator('#wh-year option').first().waitFor({state:'attached'});
    assert.equal(await page.locator('#wh-year option').count(),21);
    await shot('archive');
    await page.keyboard.press('Escape');
    await page.locator('#weather-history').waitFor({state:'hidden'});
    const [download]=await Promise.all([page.waitForEvent('download'),click('#downloadReport')]);
    const html=await fs.readFile(await download.path(),'utf8');
    assert.ok(html.includes('Test intake')&&html.includes('Check &lt;b&gt;notes&lt;/b&gt;')&&html.includes('7.5'));
    await page.close();
    const closed=Date.now();let info;
    for(let i=0;i<35;i++){
      await pause(1000);
      info=await api('monitoring');
      if(info.checks.length===2&&info.checks.every(c=>Date.parse(c.checked_at)>closed&&!c.error))break;
    }
    console.log('Server, tab closed',info.checks);
    assert.equal(info.checks.length,2);
    assert.ok(info.checks.every(c=>Date.parse(c.checked_at)>closed&&!c.error));
    await stop();await start();await visit();
    await click('#mine');
    await page.locator('#following .site').filter({hasText:'Test intake'}).click();
    await page.waitForFunction(()=>chosen?.y===32.833&&chosen?.x===35.583);
    await page.waitForFunction(()=>document.querySelector('#statusMode').textContent==='Model');
    await shot('overview');
    await click('#stationLink');
    assert.match(await page.textContent('#pointEntries'),/Check <b>notes<\/b> & timestamps/);
    assert.equal(await page.inputValue('#intakeDepth'),'7.5');
    assert.equal(await page.inputValue('#filterSize'),'45');
    assert.ok(await page.locator('#checkRows li').count()>0);
    await click('#pointChecks summary');
    await shot('checks');
    await click('#pointClose');await click('#back');
    await page.locator('#following .site').filter({hasText:'Open water'}).click();
    await click('#stationLink');
    assert.equal(await page.locator('#pointEntries li').count(),0);
    assert.equal(await page.inputValue('#pointRole'),'observation');
    await click('#pointClose');await synced();
    // A click on the relief must subscribe at the tapped pixel, even if the
    // active lake already has two other stations and uses a built-in mesh.
    await click('#fieldBar [data-tool=point]');
    const tap=await page.evaluate(()=>fieldTools.project({x:35.61,y:32.8}));
    await page.mouse.click(...tap);
    await click('#trackPoint');
    await page.fill('#pointName','Map selection');
    await click('#pointSave');await synced();
    const third=(await saved()).following.find(s=>s.name==='Map selection');
    assert.ok(Math.abs(third.y-32.8)<.002&&Math.abs(third.x-35.61)<.002);
    await page.waitForFunction(([y,x])=>chosen?.y===y&&chosen?.x===x,[third.y,third.x]);
    await click('#stationLink');
    await click('#pointDelete');await click('#pointDelete');await synced();
    const remaining=await saved();
    assert.equal(remaining.following.length,2);
    assert.equal(remaining.marks.length,2);
    assert.equal(remaining.actions.length,1);
    console.log('Map click, follow and removal passed at',third.y,third.x);
    assert.deepEqual(errors,[]);
    console.log('AlgaDoc passed two points, archive, wind, action log, report, closed tab and server restart.');
  }catch(e){
    if(page&&!page.isClosed()){
      console.error(await page.locator('#detail').innerText({timeout:2000}).catch(()=>''));await shot('failure');
    }
    throw e;
  }finally{
    await browser?.close();await stop();await fs.rm(dir,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1});
