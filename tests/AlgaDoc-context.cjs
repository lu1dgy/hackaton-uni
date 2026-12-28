// AlgaDoc · exercise the station, exchange and pre-irrigation routes in Chromium.
'use strict';
const fs=require('node:fs'),path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const base=process.argv[2]||'http://localhost/';
const dir=path.resolve(__dirname,'../design/globe');
async function check(browser,width,id){
 const page=await browser.newPage({viewport:{width,height:860},reducedMotion:'reduce'});
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 if(!process.argv[2])await page.route('http://localhost/**',route=>{
   const u=new URL(route.request().url());
   if(u.pathname==='/observations/outlook'){
     if(!u.searchParams.get('lake_id')||u.searchParams.has('conditions')||u.searchParams.has('refresh'))return route.fulfill({status:503});
     const name=id+(u.searchParams.has('series')?'-series':'-view')+'.json';
     return route.fulfill({path:path.join(process.env.ALGADOC_SAMPLES,name)});
   }
   const file=path.resolve(dir,u.pathname==='/'?'index.html':'.'+u.pathname);
   if(!file.startsWith(dir+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
   return route.fulfill({path:file});
 });
 try{
   await page.goto(base+'#outlook/'+id,{waitUntil:'domcontentloaded'});
   await page.locator('#ol-observations > summary').click();
   const item=page.getByText('Nutrients and water exchange',{exact:true});
   await item.waitFor();
   const panel=item.locator('..');
   if(!await panel.evaluate(n=>n.open))await item.click();
   assert.match(await panel.innerText(),/1971–2000/);
   if(id!==5){
     if(id===75)assert.match(await panel.innerText(),/Inflow/);
     else assert.match(await panel.innerText(),/Total phosphorus/);
     await page.locator('#ol-water-records').click();
     const key=page.locator('#ol-water-key');
     await key.waitFor({timeout:18000});
     await key.selectOption({index:0});
     const body=page.locator('#ol-water-body');
     assert.match(await body.innerText(),/1–10 of/);
     await page.locator('#ol-water-older').click();
     assert.match(await body.innerText(),/11–/);
     await page.locator('#ol-water-newer').click();
     if(id!==75)assert.match(await body.innerText(),/Station & depth/i);
   }
   assert.ok(await page.locator('#outlook').evaluate(n=>n.scrollWidth<=n.clientWidth+2));
   await page.getByRole('link',{name:/Reservoir sampling plan/}).click();
   await page.waitForFunction(()=>document.getElementById('reservoir')?.value==='atlas');
   assert.ok((await page.locator('#archiveNote').innerText()).includes(String(id)));
   if(id===177138)assert.match(await page.locator('#summary').innerText(),/No 14-day/);
   if(id===5)assert.match(await page.locator('#summary').innerText(),/Sentinel-3 observation/);
   assert.equal(await page.locator('#samples').isVisible(),false);
   assert.ok(await page.locator('body').evaluate(n=>n.scrollWidth<=n.clientWidth+2));
   assert.deepEqual(errors,[]);
   console.log('PASS',id,width);
 }finally{await page.close()}
}
(async()=>{
 const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{for(const width of [390,1360])for(const id of [177138,75,1282,5])await check(b,width,id)}
 finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
