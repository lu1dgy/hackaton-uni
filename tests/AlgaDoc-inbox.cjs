'use strict';
// Load the normal atlas with isolated storage. Inject notifications only in this tab.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'../design/globe');
const base='http://algadoc.test/';

async function serve(route){
  const url=new URL(route.request().url());
  if(url.origin!=='http://algadoc.test')return route.abort();
  if(url.pathname==='/observations/status')return route.fulfill({json:{enabled:false}});
  if(url.pathname==='/observations/outlook')return route.fulfill({status:204});
  const file=path.resolve(root,url.pathname==='/'?'index.html':'.'+decodeURIComponent(url.pathname));
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
  return route.fulfill({path:file});
}

async function main(){
  const browser=await chromium.launch({channel:process.env.BROWSER||'chrome',args:['--enable-unsafe-swiftshader']});
  try{
    const page=await browser.newPage({viewport:{width:320,height:780},reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',err=>errors.push(err.message));
    page.setDefaultTimeout(15000);
    await page.route('**/*',serve);
    const init=async()=>{
      await page.goto(base);
      await page.locator('#loading').waitFor({state:'hidden'});
    };
    const deliver=(...batch)=>page.evaluate(batch=>{
      const items=batch.map(([id,h,status,offset=0])=>{
        const site=streams.pack(data[0]);site.x+=offset;
        const asOf=new Date(Date.UTC(2026,11,27,h)).toISOString();
        return status?{id,site,asOf,live:true,status,reason:'Test '+id}:
          {id,site,asOf,sample:{observed_at:'2026-12-23T14:21:00Z',value:.12}};
      });
      const toast=document.getElementById('toast');
      toast.hidden=true;
      streams.state.updates.unshift(...items);
      streams.save();
      monitor.notify(items.length===1?items[0]:items);
      return toast.hidden?'':toast.textContent;
    },batch);
    const bell=page.locator('#bell');
    const summary=page.locator('#messages summary');
    const unread=()=>page.locator('#messages .event.unread').count();
    const fits=()=>page.locator('#inbox').evaluate(el=>
      el.scrollWidth<=el.clientWidth&&el.getBoundingClientRect().left>=0&&el.getBoundingClientRect().right<=innerWidth);
    await init();
    assert.equal(await unread(),0);
    assert.match(await deliver(['first',0,'watch']),/Watch/);
    assert.equal(await deliver(['second',6,'routine']),'');
    assert.match(await deliver(['urgent',12,'priority']),/Priority/);
    assert.equal(await deliver(['sample',18]),'');
    await bell.click();
    assert.match(await summary.innerText(),/4 updates · 24 h/);
    assert.match(await summary.innerText(),/4 unread · Priority/);
    await summary.press('Enter');
    assert.equal(await unread(),4);
    const sample=page.locator('[data-event-id=sample]');
    assert.match(await sample.innerText(),/18:00 UTC/);
    assert.match(await sample.innerText(),/14:21 UTC/);
    await sample.focus();
    assert.match(await deliver(['other',23,'watch',.002],['boundary',24,'routine']),/\+1$/);
    assert.equal(await page.locator('#messages > .event').count(),2);
    assert.equal(await page.locator('#messages details[open] .event').count(),4);
    assert.equal(await sample.evaluate(el=>el===document.activeElement),true);
    assert.equal(await fits(),true);
    assert.equal(await page.locator('#inbox .alert-study').getAttribute('href'),'AlgaDoc-operator.html#stationAlerts');
    await page.locator('[data-event-id=urgent]').click();
    await page.waitForFunction(()=>chosen&&streams.key(chosen)===streams.key(data[0]));
    assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('algadoc.monitor.v1')).read),['urgent']);
    await page.setViewportSize({width:1360,height:880});
    await init();
    await bell.click();
    assert.equal(await unread(),5);
    assert.match(await summary.innerText(),/3 unread/);
    assert.doesNotMatch(await summary.innerText(),/Priority/);
    assert.equal(await fits(),true);
    await page.locator('#dismissAll').click();
    assert.equal(await unread(),0);
    assert.equal(await deliver(['late',25,'watch']),'');
    assert.equal(await unread(),1);
    assert.equal(await bell.getAttribute('aria-label'),'Notifications, 1 unread');
    assert.equal(await page.locator('#messages .event').count(),7);
    assert.equal(await deliver(['tie',23,'routine',.002]),'');
    assert.equal(await deliver(['delayed',22,'watch',.002]),'');
    assert.equal(await page.locator('#messages > details').count(),3);
    assert.equal(await page.locator('#messages .event').count(),9);
    assert.deepEqual(errors,[]);
    console.log('AlgaDoc inbox: 9 messages in 3 cards, urgency, UTC boundary, delayed delivery, persisted reads and responsive layout passed.');
  }finally{
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1});
