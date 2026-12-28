// Exercise catalogue, one-click source navigation and separation of plant and lake data.
'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const path=require('node:path');
const base=process.argv[2]||'http://127.0.0.1:8136/';
const centres=require('../tasks/AlgaDoc-occurrences/AlgaDoc-centres.json');
const ids=['99','157727',Object.keys(centres).find(k=>centres[k].country==='Uganda'),'110704'];
(async()=>{
 const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{
   for(const width of [390,1360]){
     for(const id of ids){
       const page=await browser.newPage({viewport:{width,height:844},reducedMotion:'reduce'});
       try{
         const errors=[];
         if(process.env.ALGADOC_LOCAL_JS){
           await page.route('**/outlook.js',r=>r.fulfill({path:path.resolve(__dirname,'../design/globe/outlook.js'),contentType:'application/javascript'}));
         }
         let release,earlyRequest=false;
         const paused=new Promise(resolve=>{release=resolve});
         if(id==='99')await page.route(/\/(observations|api)\/outlook\?lake_id=99$/,async route=>{
           earlyRequest=true;
           await paused;
           await route.continue();
         });
         page.on('pageerror',e=>errors.push(e.message));
         await page.goto(base+'#outlook/'+id,{waitUntil:'domcontentloaded'});
         if(id==='110704'){
           await page.getByText('Water supply connection',{exact:true}).waitFor();
           assert.match(await page.locator('#ol-view').innerText(),/Alderwood/);
           assert.equal(await page.locator('#ol-records').count(),0);
         }else{
           const records=page.getByRole('button',{name:'View dated records'});
           await records.waitFor();
           if(id==='157727')assert.match(await page.locator('#ol-view h2').first().innerText(),/Haugestadvannet \/ Vikevannet/);
           await records.click();
           await page.locator('#taxon-ref[open] .ol-occurrence').first().waitFor({timeout:10000});
           assert.equal(await page.locator('#taxon-ref').evaluate(e=>e.open),true);
           assert.ok(await page.locator('#taxon-ref a').count()>0);
           if(id==='99'){
             const sel=page.locator('#taxon-ref select[aria-label=Taxon]');
             const before=await sel.inputValue();
             assert.ok(before);
             assert.ok(earlyRequest,'Expected a full card request behind the summary');
             const ready=page.waitForResponse(/\/(observations|api)\/outlook\?lake_id=99$/);
             release();
             assert.ok((await ready).ok());
             await page.waitForFunction(()=>document.getElementById('taxon-ref')?.dataset.context&&document.querySelector('#ol-live')?.textContent.indexOf('Loading')===-1);
             await page.locator('#taxon-ref[open] .ol-occurrence').first().waitFor({timeout:5000});
             assert.equal(await sel.inputValue(),before);
           }
         }
         assert.ok(await page.locator('#outlook').evaluate(e=>e.scrollWidth<=e.clientWidth+2));
         assert.deepEqual(errors,[]);
         if(process.env.ALGADOC_SHOTS)await page.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-link-'+id+'-'+width+'.png')});
         console.log('passed',id,width);
       }finally{await page.close();}
     }
   }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
