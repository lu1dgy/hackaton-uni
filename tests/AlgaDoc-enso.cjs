// Exercise the actual lake card against deterministic API responses, including an automatic refresh.
'use strict';
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
const root=resolve(__dirname,'../design/globe');
const book=require(root+'/assets/AlgaDoc-outlook.json');
const url='https://algadoc.test/';
const source='https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/';

function fixture(){
  const row=structuredClone(book.examples[1414]);
  row.enso={source,retrieved:row.issued,month:'2026-07',value:1.4,latest:{month:'2026-10',value:2.2}};
  row.windows.forEach((w,i)=>{
    const baseline=i ? .4 : .3,candidate=i ? .39 : .31;
    const validation={weeks:40,years:2,baseline_brier:.11,brier:.1};
    w.enso={applied:!i,status:i?'experimental':'applied',baseline,candidate,
      scenarios:{neutral:baseline,warm:i ? null : .33,cold:i ? .41 : .27},validation,
      support:{years:10,weeks:85,min:-1.2,max:i ? 1.7 : 2.2},
      weather:{start_year:1999,end_year:2025,target_month:1,warm_years:6,neutral_years:11,air_delta_c:-.4,rain_delta_mm:1.5,
        bands:{warm:{years:6,air_c:13.2,rain_mm:25.1},neutral:{years:11,air_c:13.6,rain_mm:23.6},cold:{years:10,air_c:12.5,rain_mm:24.7}}}};
    w.probability=i?baseline:candidate;
    if(!i)Object.assign(w,{mode:'enso',validation,benchmark:validation});
  });
  return row;
}

async function check(browser,width){
  const page=await browser.newPage({viewport:{width,height:900}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const first=fixture();
  let fresh=structuredClone(first),release;
  const wait=new Promise(resolve=>{release=resolve});
  fresh.enso.latest.value=2.3;
  fresh.windows[0].enso.scenarios.warm=.34;
  const markup='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+
    '<link rel="stylesheet" href="fonts/latin.css"><link rel="stylesheet" href="style.css">'+
    '<link rel="stylesheet" href="outlook.css"><body><button id="openForecasts"></button><button id="openOutlook"></button>'+
    '<script src="taxa.js"></script><script src="outlook.js"></script>';
  await page.clock.setFixedTime(new Date(first.issued+'T08:00:00Z'));
  await page.route('**/*',async route=>{
    const request=new URL(route.request().url());
    if(request.origin+'/'!==url)return route.abort();
    if(request.pathname==='/')return route.fulfill({body:markup,contentType:'text/html'});
    if(request.pathname==='/assets/AlgaDoc-outlook.json')return route.fulfill({json:{
      issued:first.issued,examples:{1414:first},catalogue:{1414:book.catalogue[1414]},counts:{enso_groups_worse:4}}});
    if(request.pathname==='/observations/outlook'){
      await wait;
      return route.fulfill({json:fresh});
    }
    return route.fulfill({path:root+request.pathname});
  });
  await page.goto(url+'#outlook/1414');
  const panel=page.locator('#ol-enso'),result=panel.locator('#ol-enso-results');
  const primary=page.locator('.ol-pair .ol-num');
  const warm=panel.locator('[data-enso=warm]');
  await page.locator('#ol-climate > summary').click();
  await panel.locator(':scope > summary').click();
  assert.match(await panel.innerText(),/Jun.*Aug 2026.*\+1\.4 °C/);
  assert.match(await panel.innerText(),/Sept?.*Nov 2026.*\+2\.2 °C/);
  assert.match(await result.innerText(),/\+1\.0\s+-1\.0/);
  assert.match(await result.innerText(),/In forecast\s+Experimental only/);
  assert.match(await result.innerText(),/warm years[\s\S]*13\.2/);
  assert.equal(await panel.locator('a').first().getAttribute('href'),source);
  await panel.locator('details summary').click();
  assert.match(await panel.innerText(),/Seasonal model test/);
  assert.match(await panel.innerText(),/NASA POWER/);
  await warm.click();
  assert.match(await result.innerText(),/33\.0%/);
  assert.match(await result.innerText(),/Outside range/);
  assert.deepEqual(await primary.allInnerTexts(),['31%','40%']);
  release();
  await result.getByText('34.0%').waitFor();
  assert.equal(await warm.getAttribute('aria-pressed'),'true');
  assert.equal(await panel.locator('details').evaluate(d=>d.open),true);
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.enso),'warm');
  assert.ok(await panel.evaluate(p=>[p,...p.querySelectorAll('.ol-table')].every(n=>n.scrollWidth<=n.clientWidth)));
  assert.deepEqual(await primary.allInnerTexts(),['31%','40%']);
  await panel.locator('[data-enso=neutral]').click();
  assert.match(await result.innerText(),/30\.0%\s+40\.0%/);
  assert.match(await result.innerText(),/neutral years[\s\S]*13\.6/);
  await panel.locator('[data-enso=cold]').click();
  assert.match(await result.innerText(),/27\.0%\s+41\.0%/);
  assert.match(await result.innerText(),/cold years[\s\S]*12\.5/);
  fresh.windows[0].enso.applied=false;
  fresh.windows[0].enso.status='experimental';
  fresh.windows[0].mode='season';
  fresh.windows[0].probability=.30;
  await page.locator('#ol-refresh').click();
  await panel.getByText(/adding RONI increased/).waitFor();
  assert.deepEqual(await primary.allInnerTexts(),['30%','40%']);
  assert.equal(await panel.locator('[data-enso=cold]').getAttribute('aria-pressed'),'true');
  if(process.env.ALGADOC_ENSO_SHOTS){
    await panel.locator('details summary').click();
    await panel.locator('[data-enso=observed]').click();
    await page.setViewportSize({width,height:1450});
    await panel.screenshot({path:'/tmp/AlgaDoc-enso-'+width+'.png'});
  }
  fresh=structuredClone(first);
  for(const w of fresh.windows){
    w.enso={status:'no_forecast',applied:false,baseline:null,candidate:null,support:null,weather:w.enso.weather};
    w.status='no_history';
    w.probability=null;
  }
  await page.locator('#ol-refresh').click();
  await panel.getByText(/No chlorophyll forecast/).waitFor();
  await panel.locator('[data-enso=neutral]').click();
  assert.match(await result.innerText(),/neutral years[\s\S]*13\.6/);
  assert.doesNotMatch(await result.innerText(),/%/);
  fresh.enso.value=null;
  fresh.enso.latest=null;
  for(const w of fresh.windows)w.enso.weather=null;
  await page.locator('#ol-refresh').click();
  await panel.locator(':scope > summary').filter({hasText:'Unavailable'}).waitFor();
  if(!(await panel.locator('details').evaluate(d=>d.open)))await panel.locator('details summary').click();
  assert.equal(await panel.locator('[data-enso]').count(),0);
  assert.match(await panel.innerText(),/No local weather comparison/);
  assert.doesNotMatch(await panel.innerText(),/NaN|undefined|0\.0%/);
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER||'chrome'});
  try{
    for(const width of [320,1280]){
      await check(browser,width);
      console.log('PASS · AlgaDoc ENSO forecast, scenarios, refresh and gaps at '+width+' px');
    }
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
