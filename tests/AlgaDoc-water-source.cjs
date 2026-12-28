// Runs the real serve_depth.py, selected water.py:refresh_water, raster reader,
// risk engine, SQLite and Chrome. Only weather and the Earth Search feed are fixtures.
// Optional argument: path to an unmodified, standalone checkout of Robert's water.py.
'use strict';
const {chromium}=require('playwright');
const {spawn,execFileSync}=require('node:child_process');
const fs=require('node:fs/promises');
const assert=require('node:assert/strict');
const path=require('node:path');
const os=require('node:os');
const {once}=require('node:events');
const {setTimeout:pause}=require('node:timers/promises');
const project=path.resolve(__dirname,'..');
const python=process.env.PYTHON||path.join(os.homedir(),'.cache/algadoc/venv/bin/python3');

async function run(){
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'AlgaDoc-water-test-'));
 const provider=path.join(dir,'water.py'),fixtures=path.join(dir,'upstream.py');
 const source=process.argv[2]||path.join(project,'modules/water/water.py');
 const errors=[];
 let browser,server,page;
 try{
   await fs.copyFile(source,provider);
   await fs.copyFile(path.join(__dirname,'AlgaDoc-water-fixture.py'),fixtures);
   execFileSync(python,['-B',fixtures],{cwd:dir});
   await fs.writeFile(path.join(dir,'sitecustomize.py'),'import sys\nif sys.argv[-1:] == ["water"]:\n    import upstream\n');
   const mode=key=>fs.writeFile(path.join(dir,'case'),key);
   await mode('down');
   const env={...process.env,ALGADOC_SOURCE_TEST:dir,PYTHONPATH:dir,
     ALGADOC_WATER_PROVIDER:provider+':refresh_water',ALGADOC_WEATHER_PROVIDER:fixtures+':weather',
     ALGADOC_RISK_PROVIDER:''};
   server=spawn(python,['-B','design/globe/serve_depth.py','--port','0','--cache-dir',dir],
     {cwd:project,env,stdio:['ignore','pipe','pipe']});
   server.stderr.on('data',buf=>{if(/Traceback|Exception/.test(buf))console.error(String(buf))});
   const [chunk]=await once(server.stdout,'data',{signal:AbortSignal.timeout(15000)});
   const url=chunk.toString().match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
   const qs=lat=>'?lat='+lat+'&lon=35.59&reservoir_id=kinneret';
   async function get(endpoint,lat,status){
     const res=await fetch(url+'observations/'+endpoint+qs(lat));
     const body=await res.json();
     assert.equal(res.status,status,JSON.stringify(body));
     return body;
   }
   browser=await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
   page=await browser.newPage({viewport:{width:1440,height:920},reducedMotion:'reduce'});
   page.on('pageerror',e=>errors.push(e.message));
   const click=sel=>page.locator(sel).click();
   const shot=async name=>{if(process.env.ALGADOC_SHOTS)await page.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-water-'+name+'.png')})};
   async function open(lat){
     if(await page.locator('#back').isVisible())await click('#back');
     await page.fill('#query',lat+', 35.59');
     await page.getByRole('button',{name:/^Open coordinates/}).click();
     await page.waitForFunction(lat=>chosen?.y===lat&&chosen?.x===35.59,lat);
   }
   async function check(lat,status,state,reason,stage,number,pattern){
     const w=await get('water',lat,status);
     assert.equal(w.source_status,state);
     assert.equal(w.empty_reason,reason);
     assert.equal(w.errors[0]?.stage,stage);
     assert.equal(w.observations.length,number);
     const r=await get('risk',lat,status);
     if(status===502){
       assert.equal(r.status,undefined);
       assert.equal(r.source_status,state);
       assert.equal(r.errors[0]?.stage,stage);
       assert.equal((await get('history',lat,200)).observations.length,0);
     }else{
       assert.equal(r.status,number===2?'routine':'unknown');
       if(pattern)assert.match(r.summary,pattern);
     }
     console.log(lat,status,state,reason||'-',stage||'-',number,r.status||'unassessed');
   }
   await page.goto(url);
   await page.locator('#loading').waitFor({state:'hidden'});
   await open(32.82);
   await page.getByText(/Earth Search is unavailable/).first().waitFor();
   assert.equal(await page.textContent('#status'),'Unassessed');
   const failedAt=Date.now();
   await check(32.82,502,'unavailable',undefined,'search',0);
   await click('#views [data-view=water]');
   assert.match(await page.innerText('#readings'),/Earth Search is unavailable/);
   assert.doesNotMatch(await page.innerText('#readings'),/No suitable water sample/);
   await shot('outage');
   for(const [lat,scenario,code,state,reason,stage,n,pattern] of [
     [32.823,'rejected',200,'available','filtered_out',undefined,0,/none passed the water and quality checks/],
     [32.824,'empty',200,'available','no_scenes',undefined,0,/found no scenes/],
     [32.825,'read',502,'degraded','read_errors','scene',0,/reading failed/],
     [32.826,'partial',200,'degraded',undefined,'scene',1,/Some satellite scenes could not be read/]
   ]){
     await mode(scenario);
     await check(lat,code,state,reason,stage,n,n?undefined:pattern);
     await open(lat);
     if(code===200)await page.waitForFunction(()=>document.querySelector('#statusMode').textContent==='Model');
     else await page.locator('#reason').filter({hasText:pattern}).waitFor();
     if(!n)assert.match(await page.textContent('#reason'),pattern);
     await click('#views [data-view=water]');
     assert.match(await page.innerText('#readings'),pattern);
     if(n)assert.match(await page.innerText('#readings'),/Partial/i);
     await shot(scenario);
   }
   await mode('good');
   // Retry the same coordinates after expiry of the server's 15 s failure cache.
   await pause(Math.max(0,failedAt+15500-Date.now()));
   await open(32.82);
   await click('#views [data-view=water]');
   await click('[data-refresh=water]');
   await page.locator('#readings .sourcebar').filter({hasText:'Updated'}).waitFor();
   await click('#views [data-view=overview]');
   await page.waitForFunction(()=>document.querySelector('#statusMode').textContent==='Model');
   await check(32.82,200,'available',undefined,undefined,2);
   assert.doesNotMatch(await page.textContent('#reason'),/unavailable|failed/);
   assert.deepEqual(errors,[]);
   console.log('AlgaDoc full server + browser checks passed for '+source);
 }catch(error){
   if(page)console.error((await page.locator('#detail').innerText({timeout:1400}).catch(()=>'' )).slice(0,500));
   throw error;
 }finally{
   await browser?.close();
   if(server?.pid&&server.exitCode===null){
     const stopped=once(server,'exit');server.kill('SIGINT');await stopped;
   }
   await fs.rm(dir,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1});
