// AlgaDoc. Verify that refreshed weekly estimates survive the move to an irrigation plan.
'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path'),fs=require('node:fs');
const root=path.resolve(__dirname,'../design/globe');
const base='http://localhost/';
const book=require('../design/globe/assets/AlgaDoc-outlook.json');
const card=structuredClone(book.examples[1414]);
const day=d=>new Date(Date.now()+d*86400000).toISOString().slice(0,10);
card.issued=day(0);
card.windows.forEach((w,i)=>Object.assign(w,{probability:i ? .234 : .123,mode:'olci',input_date:card.olci_comparison.screened.date,start:day(w.lead),end:day(w.lead+6)}));
async function test(browser,width){
 const p=await browser.newPage({viewport:{width,height:875},reducedMotion:'reduce'});
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 await p.route('**/*',route=>{
   const url=new URL(route.request().url());
   if(url.origin!=='http://localhost')return route.abort();
   if(url.pathname==='/observations/outlook')return route.fulfill({json:card});
   const file=path.resolve(root,url.pathname==='/'?'index.html':'.'+url.pathname);
   if(!file.startsWith(root+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
   return route.fulfill({path:file});
 });
 try{
   await p.goto(base+'#outlook/1414',{waitUntil:'domcontentloaded'});
   await p.waitForFunction(()=>document.querySelector('.ol-num')?.textContent==='12%');
   const linkToSamples=p.getByText('Compare Sentinel-3 readings',{exact:true});
   await p.locator('#ol-observations > summary').click();
   await linkToSamples.click();
   const body=await linkToSamples.locator('..').innerText();
   assert.match(body,/Spatial SD/);
   assert.match(body,/sampled cells can change/);
   assert.ok(body.includes(card.olci_comparison.screened.mean.toFixed(2)));
   assert.ok(await p.locator('#outlook').evaluate(n=>n.scrollWidth<=n.clientWidth+2));
   await p.locator('#ol-plan').click();
   await p.waitForFunction(()=>document.querySelector('#reservoir')?.value==='atlas');
   const text=await p.locator('#summary').innerText();
   assert.match(text,/From your atlas card/);
   assert.match(text,/12\.3%/);assert.match(text,/23\.4%/);
   assert.ok(text.includes(card.olci_comparison.screened.date));
   const link=new URL(p.url());
   assert.equal(link.searchParams.get('lake'),'1414');
   assert.deepEqual([...link.searchParams.keys()],['lake','card']);
   const saved=await p.evaluate(()=>JSON.parse(sessionStorage.getItem('AlgaDoc.weekly')));
   assert.deepEqual(Object.keys(saved),['time','id','issued','windows']);
   assert.ok(!JSON.stringify(saved).includes('latitude'));
   const summary=async()=>{
     await p.goto(link.href,{waitUntil:'domcontentloaded'});
     await p.waitForFunction(()=>document.querySelector('#reservoir')?.value==='atlas');
     return await p.locator('#summary').innerText();
   };
   link.searchParams.set('lake','805');
   assert.match(await summary(),/could not be restored/);
   assert.match(await p.locator('#summary').innerText(),/GLCD250-MOD/);
   link.searchParams.set('lake','1414');
   saved.time-=11*60000;
   await p.evaluate(obj=>sessionStorage.setItem('AlgaDoc.weekly',JSON.stringify(obj)),saved);
   link.searchParams.set('card',saved.time);
   assert.match(await summary(),/could not be restored/);
   assert.doesNotMatch(await p.locator('#summary').innerText(),/12\.3%/);
   assert.deepEqual(errors,[]);
   console.log('AlgaDoc plan handoff, wrong ID and expired card passed',width);
 }finally{await p.close()}
}
(async()=>{
 const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try{for(const width of [390,1360])await test(b,width)}
 finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
