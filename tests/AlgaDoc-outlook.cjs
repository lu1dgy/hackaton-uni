'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const base=process.argv[2]||'http://127.0.0.1:8124/';
const browserType=process.env.BROWSER||'chrome';
(async()=>{
 const browser=await chromium.launch({channel:browserType,args:['--enable-unsafe-swiftshader']});
 try{
  for(const size of [{width:1360,height:860},{width:390,height:844}]){
   const p=await browser.newPage({viewport:size});
   const errors=[];
   const shot=name=>process.env.ALGADOC_SHOTS?p.screenshot({path:path.join(process.env.ALGADOC_SHOTS,'AlgaDoc-'+size.width+'-'+name+'.png')}):null;
   p.on('pageerror',e=>errors.push(e.message));
   p.on('requestfailed',r=>console.log('request failed',r.url().split('?')[0].slice(0,125),r.failure()?.errorText));
   p.on('console',m=>{if(m.type()==='error')console.log('console',m.text().slice(0,175))});
   p.on('response',r=>{
     if(r.status()<400)return;
     const url=new URL(r.url());
     console.log('http',r.status(),url.pathname.slice(0,98));
     if(/\/(api|observations)\/outlook$/.test(url.pathname))errors.push('Outlook API HTTP '+r.status());
   });
   await p.goto(base+'#outlook/1414',{waitUntil:'domcontentloaded',timeout:50000});
   await p.locator('#ol-view article').first().waitFor({timeout:20000});
   assert.equal(await p.locator('#ol-view article').count(),2);
   assert.match(await p.locator('#ol-view').innerText(),/Kinneret/);
   const view=await p.locator('#ol-view').innerText();
   if(view.includes('Based on seasonal records'))assert.match(view,/Current accuracy is unknown/);
   if(view.includes('Second chlorophyll estimate')){
     assert.match(view,/GLCD250-MOD/);
     assert.match(view,/Added days/i);
   }
   assert.ok(await p.locator('#outlook').evaluate(e=>e.scrollWidth<=e.clientWidth+2));
   await shot('outlook');
   if(await p.locator('#ol-map').count()){
    await p.locator('#ol-imagery > summary').click();
    await p.locator('#ol-map').scrollIntoViewIfNeeded();
    await shot('satellite');
   }
   if(!base.startsWith('file:')){
    await p.locator('#ol-observations > summary').click();
    await p.locator('#ol-series').click();
    await p.locator('#ol-graph svg circle').first().waitFor({timeout:30000});
    assert.ok((await p.locator('#ol-param option').count())>=2);
    await p.locator('#ol-param').selectOption({index:1});
    await p.locator('#ol-graph').scrollIntoViewIfNeeded();
    await shot('series');
    await p.locator('#ol-archive > summary').click();
    await p.locator('#ol-replay').click();
    await p.locator('#ol-view').getByText(/Historical replay/i).first().waitFor({timeout:30000});
    assert.match(await p.locator('#ol-view').innerText(),/Observed/);
    await shot('replay');
   }
   await p.locator('#ol-search').fill('Titicaca');
   await p.locator('#ol-results button').first().click();
   await p.locator('#ol-view h2').getByText('Titicaca').or(p.locator('#ol-view h2').filter({hasText:'Titicaca'})).first().waitFor();
   await p.locator('#ol-close').click();
   assert.equal(await p.locator('#outlook').isVisible(),false);
   try{await p.waitForFunction(()=>typeof isReady!=='undefined'&&isReady,null,{timeout:40000})}
   catch(e){console.log(await p.locator('#loading').textContent(),errors);throw e}
   await shot('globe');
   await p.locator('#openForecasts').click();
   await p.locator('#ol-list').waitFor();
   assert.ok(await p.locator('#outlook').evaluate(e=>e.scrollWidth<=e.clientWidth+2));
   await shot('catalogue');
   const block=p.getByText('Data coverage and sources',{exact:true}).locator('..');
   await block.locator('summary').first().click();
   assert.equal(await block.locator('details').count(),13);
   await block.locator('details summary').first().click();
   assert.ok(await p.locator('#outlook').evaluate(e=>e.scrollWidth<=e.clientWidth+2));
   await block.locator('summary').first().click();
   await p.locator('#ol-list [data-lake="1414"]').click();
   assert.equal(await p.locator('#ol-view article').count(),2);
   await p.locator('#taxon-ref summary').click();
   const taxon=p.locator('#taxon-ref select');
   await taxon.waitFor();
   assert.ok((await taxon.locator('option').count())>=89);
   await p.locator('#taxon-ref [type=search]').fill('Microcystis aeruginosa');
   assert.match(await p.locator('.ol-profile').innerText(),/Microcystis aeruginosa/);
   await p.locator('#taxon-ref [type=number]').fill('50');
   assert.match(await p.locator('.ol-profile').innerText(),/vs opening/i);
   assert.ok(await p.locator('#outlook').evaluate(e=>e.scrollWidth<=e.clientWidth+2));
   await p.locator('#ol-close').click();
   await p.locator('#list button').first().click({timeout:7000});
   await p.locator('#openOutlook').click({timeout:7000});
   await p.locator('#ol-view h2').waitFor({timeout:20000});
   assert.match(await p.locator('#ol-view').innerText(),/Kinneret/);
   assert.deepEqual(errors,[]);
   console.log('passed',size.width);
   await p.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
