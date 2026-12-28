'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const base=process.argv[2]||'http://127.0.0.1:8137/';
(async()=>{
 const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{
   for(const width of [390,1360]){
     const p=await browser.newPage({viewport:{width,height:860},reducedMotion:'reduce'});
     const errors=[];
     p.on('pageerror',e=>errors.push(e.message));
     await p.goto(base+'#outlook/1261',{waitUntil:'domcontentloaded'});
     await p.getByText('Alplakes satellite estimates',{exact:true}).waitFor({state:'attached'});
     const v=p.locator('#ol-view');
     await p.locator('#ol-observations > summary').click();
     const currents=v.getByText('Modelled currents and stratification',{exact:true});
     await currents.click();
     assert.match(await v.innerText(),/Grid cell at/);
     await p.locator('#ol-series').click();
     const select=p.locator('#ol-param');
     await select.waitFor({timeout:25000});
     const index=await select.locator('option').evaluateAll(a=>a.findIndex(o=>o.textContent.includes('OC3')));
     assert.ok(index>=0);
     await select.selectOption({index});
     assert.match(await p.locator('#ol-graph').innerText(),/dated values/);
     await select.scrollIntoViewIfNeeded();
     if(process.env.ALGADOC_SHOTS)await p.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-alpine-'+width+'.png')});
     assert.ok(await p.locator('#outlook').evaluate(e=>e.scrollWidth<=e.clientWidth+2));
     assert.deepEqual(errors,[]);
     await p.close();console.log('AlgaDoc alpine passed',width);
   }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
