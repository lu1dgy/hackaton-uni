'use strict';
// node tests/AlgaDoc-coastal.cjs [server root or file:///.../AlgaDoc.html]
// ALGADOC_COASTAL_LIVE=1 additionally requests one real Sentinel-3 check on desktop.
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {sites}=require('../design/globe/assets/AlgaDoc-coastal.json');
const lakeIds=new Set(require('../design/globe/assets/observations.json').map(s=>s.request.reservoir_id));
const base=new URL(process.argv[2]||'http://127.0.0.1:8123/');
const offline=base.protocol==='file:';
const sizes=[{width:1360,height:860},{width:390,height:844}];
const initial=sites.find(s=>s.id==='tel-aviv');
const stamp=date=>new Date(date).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});

async function run(browser,size){
 const mobile=size.width<600;
 const p=await browser.newPage({viewport:size,isMobile:mobile,hasTouch:mobile,acceptDownloads:true});
 p.setDefaultTimeout(12000);
 const errors=[],checks=[],risks=[];
 let reply='ok',lake=false;
 const el=id=>p.locator('#'+id), text=id=>el(id).textContent();
 const exact=async(id,s)=>el(id).filter({hasText:s}).waitFor({timeout:15000});
 const hash=()=>new URL(p.url()).hash;
 const fits=async()=>{
   for(const q of ['#coastal','.co-content','#co-layout']){
     const [client,scroll]=await p.locator(q).evaluate(e=>[e.clientWidth,e.scrollWidth]);
     assert.ok(client>0&&scroll<=client+2,q+' horizontal overflow '+scroll+'/'+client);
   }
 };
 const close=async()=>{
   await el('co-close').click();
   await p.waitForFunction(()=>!document.querySelector('#coastal').open&&!location.hash.startsWith('#coastal'));
 };
 p.on('pageerror',e=>errors.push(e.message));
 p.on('request',r=>{
   const u=new URL(r.url());
   if(u.pathname==='/observations/risk')risks.push(u.searchParams.get('reservoir_id'));
   if(!lake&&/\/(api|observations)\/outlook$/.test(u.pathname))errors.push('Lake forecast requested during coastal check');
 });
 if(offline)await p.context().setOffline(true);
 else await p.route('**/*',async route=>{
   const u=new URL(route.request().url()),q=u.searchParams;
   if(u.origin!==base.origin)return route.abort();
   if(u.pathname==='/workspace')return route.fulfill({json:{revision:1,state:{}}});
   if(u.pathname==='/monitoring')return route.fulfill({json:{checks:[],updates:[]}});
   if(!u.pathname.startsWith('/observations/'))return route.continue();
   if(u.pathname==='/observations/status')return route.fulfill({json:{enabled:true,risk:true}});
   const lat=Number(q.get('lat')),lon=Number(q.get('lon'));
   if(u.pathname==='/observations/coastal'){
     checks.push([lat,lon]);
     if(reply==='live')return route.continue();
     if(reply==='error')return route.fulfill({status:503,json:{status:'unavailable'}});
     // Local fixtures only. No live source is involved in these UI checks.
     const rows=reply==='empty'?[]:[{date:'2025-01-13',scene:'unit-test',chl:1.25,tsm:.125,valid:7,total:9}];
     return route.fulfill({json:{
       lat,lon:reply==='wrong'?lon+.1:lon,start:'2025-01-01',end:'2025-01-14',
       checked_at:'2025-01-14T23:00:00Z',scenes_found:3,scenes_checked:3,status:rows.length?'ok':'no_data',rows
     }});
   }
   // Allow regular background lake polling while catching accidental checks at sea.
   if(/\/(water|weather)$/.test(u.pathname))
     return route.fulfill({json:{lat,lon,mode:'live',available_at:new Date().toISOString(),observations:[],forecast:[]}});
   return route.fulfill({status:503,json:{}});
 });
 try{
   await p.goto(base.href.split('#')[0]+'#coastal/tel-aviv',{waitUntil:'domcontentloaded',timeout:50000});
   await exact('co-name','Tel Aviv');
   assert.equal(hash(),'#coastal/tel-aviv');
   assert.equal(await text('co-mode'),'Archive');
   assert.equal(await el('co-sites').locator('option:not(:disabled)').count(),sites.length);
   assert.equal(await el('co-form').isVisible(),!offline);
   assert.equal(await el('co-pick').isVisible(),!offline);
   await p.locator('#co-map [role=img]').waitFor();
   assert.equal(await p.locator('#co-map circle').count(),9);
   assert.equal(await p.locator('#co-plot > *').count(),14);
   assert.equal(await p.locator('#co-plot button').count(),initial.rows.length);
   assert.equal(await text('co-date'),stamp(initial.rows[0].date)+' · UTC');
   const oldest=initial.rows.at(-1);
   await p.locator('#co-plot button').first().click();
   assert.equal(await text('co-date'),stamp(oldest.date)+' · UTC');
   assert.equal(await text('co-valid'),oldest.valid+' / 9 pixels');
   await p.locator('#co-values [data-metric="tsm"]').click();
   assert.match(await text('co-legend'),/Suspended matter.*g\/m³/);
   assert.equal(await p.locator('#co-plot [aria-pressed=true]').getAttribute('data-date'),oldest.date);
   assert.ok((await el('co-scene').getAttribute('href')).endsWith('/'+oldest.scene));
   const [dl]=await Promise.all([p.waitForEvent('download'),el('co-csv').click()]);
   assert.equal(dl.suggestedFilename(),'AlgaDoc-coastal-'+initial.id+'-'+initial.end+'.csv');
   const chunks=[];
   for await(const chunk of await dl.createReadStream())chunks.push(chunk);
   const csv=Buffer.concat(chunks).toString('utf8').trim().split(/\r?\n/);
   assert.equal(csv[0],'latitude,longitude,date_utc,chlorophyll_a_mg_m3,suspended_matter_g_m3,usable_pixels,targets,scene_id');
   assert.deepEqual(csv.slice(1),initial.rows.map(r=>[initial.lat,initial.lon,r.date,r.chl,r.tsm,r.valid,r.total,r.scene].join(',')));
   await el('co-taxa').locator('summary').click();
   await p.locator('#co-taxa select').waitFor();
   assert.ok((await p.locator('#co-taxa option').count())>=89);
   assert.match(await text('co-taxa'),/No local species observations/);
   const climate=p.locator('#co-bottom details').filter({hasText:'Climate context'});
   assert.equal(await climate.evaluate(e=>e.open),false);
   await climate.locator('summary').click();
   assert.match(await climate.innerText(),/El Niño/);
   await p.locator('#co-bottom details summary').first().click();
   await fits();
   for(const s of sites.filter(s=>s.id!=='recife')){
     await el('co-sites').selectOption(s.id);
     await exact('co-name',s.name);
     await p.locator('#co-map [role=img]').waitFor();
     assert.equal(hash(),'#coastal/'+s.id);
     assert.equal(await p.locator('#co-plot button').count(),s.rows.length);
     assert.equal(await text('co-date'),stamp(s.rows[0].date)+' · UTC');
   }
   await el('co-sites').selectOption('recife');
   await exact('co-name','Recife');
   assert.match(await text('co-date'),/No usable marine readings/);
   for(const id of ['co-values','co-series','co-csv','co-scene'])assert.equal(await el(id).isVisible(),false,id);
   assert.equal(checks.length,0);
   await fits();
   await close();
   await el('loading').waitFor({state:'hidden',timeout:45000});
   await el('query').fill('Barcelona');
   await p.locator('#matches button').filter({hasText:/Barcelona.*Coastal waters/}).first().click();
   await exact('co-name','Barcelona');
   assert.equal(hash(),'#coastal/barcelona');
   await close();
   await el('query').fill('');
   await el('openCoast').click();
   await exact('co-name','Tel Aviv');
   if(!offline){
     const map=p.locator('#co-map [role=img]');
     await map.click({position:{x:65,y:55}});
     assert.notEqual(Number(await el('co-lon').inputValue()),initial.lon);
     assert.equal(await text('co-name'),'Tel Aviv');
     assert.equal(hash(),'#coastal/tel-aviv');
     await el('co-lat').fill('86');
     await el('co-check').click();
     assert.match(await text('co-form-note'),/latitude/i);
     assert.equal(checks.length,0);
     await el('co-lat').fill('32.075');await el('co-lon').fill('34.734');
     await el('co-check').click();
     await exact('co-mode','Source check');
     assert.deepEqual(checks,[[32.075,34.734]]);
     assert.equal(hash(),'');
     assert.equal(await text('co-chl'),'1.25');
     assert.equal(await text('co-tsm'),'0.125');
     await fits();
     for(const mode of ['empty','wrong','error']){
       const sent=checks.length;
       reply=mode;
       await el('co-check').click();
       await exact('co-notice','Keeping the dated results');
       await p.locator('#co-check:enabled').waitFor();
       assert.equal(checks.length,sent+1);
       assert.equal(await text('co-chl'),'1.25');
     }
     await el('co-lat').fill('32.078');
     await el('co-check').click();
     await exact('co-mode','Unavailable');
     assert.equal(await el('co-values').isVisible(),false);
     assert.equal(await el('co-csv').isVisible(),false);
     reply='ok';
     await el('co-pick').click();
     await el('co-picker').waitFor();
     await p.keyboard.press('Escape');
     await el('co-picker').waitFor({state:'hidden'});
     await el('openCoast').click();
     await el('co-pick').click();
     await el('co-picker').waitFor();
     const before=checks.length;
     if(mobile)await p.touchscreen.tap(size.width*.5,size.height*.288);
     else await p.mouse.click(size.width*.619,size.height*.5);
     await exact('co-mode','Source check');
     assert.equal(checks.length,before+1);
     assert.equal(await el('co-picker').isVisible(),false);
     assert.equal(await el('detail').isVisible(),false);
     if(!mobile&&process.env.ALGADOC_COASTAL_LIVE==='1'){
       reply='live';
       await el('co-lat').fill('32.075');await el('co-lon').fill('34.735');
       const response=p.waitForResponse(r=>r.url().includes('/observations/coastal?'),{timeout:58000});
       await el('co-check').click();
       const result=await (await response).json();
       assert.ok(['ok','partial','no_data'].includes(result.status));
       await exact('co-mode','Source check');
       assert.equal(await el('co-values').isVisible(),!!result.rows.length);
       console.log('Live coastal response',result.status,result.scenes_checked,result.rows.length);
     }
   }
   await close();
   assert.deepEqual(risks.filter(id=>!lakeIds.has(id)),[]);
   lake=true;
   await el('openForecasts').click();
   await p.locator('#ol-list [data-lake="1414"]').click();
   await p.locator('#ol-view article').first().waitFor();
   assert.equal(await p.locator('#ol-view article').count(),2);
   assert.match(await el('ol-view').innerText(),/Kinneret/);
   await el('ol-close').click();
   assert.deepEqual(errors,[]);
   console.log('AlgaDoc coastal passed',size.width,offline?'file':'HTTP',sites.length,'areas');
 }catch(e){
   console.error(size.width,hash(),errors,await el('co-notice').textContent({timeout:500}).catch(()=>''));
   throw e;
 }finally{await p.close()}
}

(async()=>{
 const browser=await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
 try{for(const size of sizes)await run(browser,size)}
 finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
