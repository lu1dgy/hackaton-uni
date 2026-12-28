// node tests/AlgaDoc-marine-weather.cjs. Optional ALGADOC_MARINE_LIVE=1 checks one public point.
'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(__dirname,'../design/globe');
const live=process.env.ALGADOC_MARINE_LIVE==='1';
const base='https://algadoc.test/';
const units={
  sea_surface_temperature:'°C',ocean_current_velocity:'m/s',ocean_current_direction:'°',
  temperature_2m:'°C',wind_speed_10m:'m/s',wind_direction_10m:'°',precipitation:'mm',
  shortwave_radiation:'W/m²',cloud_cover:'%',relative_humidity_2m:'%'
};
const samples={
  sea_surface_temperature:17.4,ocean_current_velocity:.22,ocean_current_direction:90,
  temperature_2m:12.5,wind_speed_10m:6.1,wind_direction_10m:270,precipitation:0,
  shortwave_radiation:240,cloud_cover:20,relative_humidity_2m:76
};
const html='<!DOCTYPE html><meta charset="utf-8"><link rel="stylesheet" href="style.css">'+
  '<link rel="stylesheet" href="AlgaDoc-coastal.css"><body><div id="atlas"></div>'+
  '<button id="openCoast"></button><button id="coastHere"></button>'+
  '<script>window.AlgaDocCoastalMap={show(){},clear(){}};'+
  'window.AlgaDocIntake={mount(el,site){el.textContent=JSON.stringify(site)}};</script>'+
  '<script src="taxa.js"></script><script src="AlgaDoc-coastal.js"></script>';

async function run(browser,width){
  const page=await browser.newPage({viewport:{width,height:850},acceptDownloads:true});
  page.setDefaultTimeout(22000);
  const errors=[],requests=[];
  const el=id=>page.locator('#co-'+id);
  const metrics=()=>el('wx-metrics').locator('dd').allTextContents();
  let mode='ok',release;
  page.on('pageerror',err=>errors.push(err.message));
  await page.route('**/*',async route=>{
    const url=new URL(route.request().url()),p=url.searchParams;
    if(url.origin===new URL(base).origin){
      if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:html});
      return route.fulfill({path:path.join(root,url.pathname)});
    }
    if(!['api.open-meteo.com','marine-api.open-meteo.com'].includes(url.hostname))return route.abort();
    requests.push(url);
    const sea=url.hostname==='marine-api.open-meteo.com';
    if(mode==='live')return route.continue();
    if(mode==='offline'||(mode==='ocean-only'&&!sea))return route.fulfill({status:503,json:{}});
    if(mode==='pending')await new Promise(resolve=>{(release??=[]).push(resolve)});
    const latitude=Number(p.get('latitude')),longitude=Number(p.get('longitude'));
    const horizon=Number(p.get('forecast_hours'));
    const start=Math.floor(Date.now()/3600000)*3600000;
    const time=Array.from({length:horizon},(_,i)=>new Date(start+i*3600000).toISOString().slice(0,16));
    const hourly={time},hourly_units={time:'iso8601'};
    for(const key of p.get('hourly').split(',')){
      hourly_units[key]=units[key];
      hourly[key]=Array(horizon).fill(samples[key]);
    }
    if(sea){
      hourly.ocean_current_velocity[24]=0;
      hourly.sea_surface_temperature[72]=null;
      hourly.ocean_current_direction[168]=361;
      if(mode==='unit')hourly_units.ocean_current_velocity='km/h';
      if(mode==='stale')time[0]='2020-01-01T00:00';
    }
    if(!sea&&mode==='missing-hour'){
      for(const v of Object.values(hourly))v.splice(24,1);
    }
    return route.fulfill({json:{latitude,longitude:longitude+((sea&&mode==='far')?2:.01),
      utc_offset_seconds:0,hourly_units,hourly}});
  });
  try{
    await page.goto(base+'#coastal/tel-aviv');
    await el('wx-load').waitFor({state:'attached'});
    await page.locator('#co-weather summary').click();
    assert.equal(requests.length,0);
    const load=async setting=>{
      mode=setting;
      await el('wx-load').click();
      await page.locator('#co-wx-load:enabled').waitFor();
    };
    await load('ok');
    assert.equal(requests.length,2);
    for(const url of requests){
      const p=url.searchParams;
      assert.equal(p.get('wind_speed_unit'),'ms');
      assert.equal(p.get('cell_selection'),'sea');
      assert.equal(p.get('latitude'),'32.075');
      assert.equal(p.get('longitude'),'34.735');
      assert.equal(p.get('timezone'),'GMT');
      if(url.hostname==='api.open-meteo.com')assert.equal(p.get('models'),'ecmwf_ifs');
    }
    assert.deepEqual(await metrics(),['17.4 °C','12.5 °C','0.22 m/s to 90°','6.10 m/s from 270°','0.00 mm','240 W/m²','20 %','76 %']);
    assert.match(await el('wx-grid').textContent(),/167\/169 complete hours.*337\/337 complete hours/s);
    assert.equal(await el('wx-hour').locator('option').count(),5);
    for(const [h,k,v] of [[24,2,'0.00 m/s'],[72,0,'—'],[168,2,'0.22 m/s to —'],[336,0,'—'],[336,2,'—'],[336,1,'12.5 °C']]){
      await el('wx-hour').selectOption(String(h));
      assert.equal((await metrics())[k],v);
    }
    assert.match(await el('wx-note').innerText(),/through day 7/);
    const [file]=await Promise.all([page.waitForEvent('download'),el('wx-csv').click()]);
    const chunks=[];
    for await(const c of await file.createReadStream())chunks.push(c);
    const csv=Buffer.concat(chunks).toString().trim().split(/\r?\n/).map(line=>line.split(','));
    assert.equal(csv.length,338);
    assert.ok(csv.every(row=>row.length===csv[0].length));
    const column=(hour,key)=>csv[hour+1][csv[0].indexOf(key)];
    assert.equal(column(0,'current_to_deg'),'90');
    assert.equal(column(24,'current_to_deg'),'');
    assert.equal(column(72,'sst_c'),'');
    assert.equal(column(168,'current_to_deg'),'');
    assert.equal(column(336,'air_2m_c'),'12.5');
    assert.equal(column(336,'sst_c'),'');
    assert.ok(await page.locator('#coastal').evaluate(node=>node.scrollWidth<=node.clientWidth+1));
    assert.equal(requests.length,2);
    await load('missing-hour');
    await el('wx-hour').selectOption('24');
    assert.equal((await metrics())[1],'—');
    assert.equal((await metrics())[0],'17.4 °C');
    await load('unit');
    assert.equal((await metrics())[2],'—');
    for(const issue of ['far','stale']){
      await load(issue);
      assert.match(await el('wx-status').innerText(),/Marine model unavailable/);
      assert.equal((await metrics())[2],'—');
      assert.equal((await metrics())[3],'6.10 m/s from 270°');
    }
    await load('ocean-only');
    assert.match(await el('wx-status').innerText(),/Weather model unavailable/);
    assert.equal(await el('wx-hour').locator('option').count(),4);
    await load('offline');
    assert.equal(await el('wx-results').isVisible(),false);
    assert.match(await el('wx-status').innerText(),/No usable model data/);
    if(live&&width>700){
      await load('live');
      assert.match(await el('wx-grid').textContent(),/Ocean grid.*Air grid/s);
      console.log('Open-Meteo',await el('wx-status').innerText(),await el('wx-grid').innerText(),await metrics());
    }
    mode='pending';
    const request=page.waitForRequest(/marine-api.open-meteo.com/);
    await el('wx-load').click();
    await request;
    await el('sites').selectOption('recife');
    await el('name').filter({hasText:'Recife'}).waitFor();
    for(const resolve of release||[])resolve();
    assert.equal(JSON.parse(await el('intake').textContent()).type,'sea');
    assert.equal(JSON.parse(await el('intake').textContent()).id,'recife');
    assert.equal(await el('wx-results').isVisible(),false);
    assert.equal(await el('wx-status').textContent(),'');
    await load('ok');
    assert.equal(await el('wx-results').isVisible(),true);
    assert.equal(await el('values').isVisible(),false);
    await page.locator('#co-taxa summary').click();
    const opening=page.locator('#co-taxa input');
    await opening.fill('15');
    const rows=await page.locator('#co-taxa select').evaluate(select=>[...select.options].map(o=>{
      select.value=o.value;
      select.dispatchEvent(new Event('change'));
      const root=document.querySelector('#co-taxa');
      return [root.querySelectorAll('th').length,root.scrollWidth-root.clientWidth];
    }));
    assert.ok(rows.length>=89);
    assert.ok(rows.every(([cols,overflow])=>cols===3&&overflow<2));
    await opening.fill('-12');
    assert.equal(await opening.getAttribute('aria-invalid'),'true');
    await el('sites').selectOption('barcelona');
    await el('name').filter({hasText:'Barcelona'}).waitFor();
    assert.equal(await opening.inputValue(),'');
    await el('close').click();
    await page.waitForFunction(()=>!document.querySelector('#co-intake').hasChildNodes());
    assert.deepEqual(errors,[]);
    console.log('AlgaDoc marine weather passed',width);
  }finally{await page.close()}
}
(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER||'chrome'});
  try{for(const width of [1360,360])await run(browser,width)}
  finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
