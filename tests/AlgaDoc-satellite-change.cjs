// Exercise the native archive panel with the bundled snapshot and a local API fixture.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('playwright');
const root = path.join(__dirname,'../design/globe');
const asset = 'assets/AlgaDoc-satellite-history.json';
const saved = require(path.join(root,asset));

async function main() {
  const browser = await chromium.launch({channel:process.env.BROWSER || 'chrome'});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844},timezoneId:'Pacific/Auckland'});
    const errors = [];
    page.on('pageerror',err => errors.push(err.message));
    let archive;
    await page.route('http://localhost/**',route => {
      const url = new URL(route.request().url());
      if (url.pathname === '/') return route.fulfill({contentType:'text/html',body:'<!doctype html><body></body>'});
      if (url.pathname === '/observations/status') return route.fulfill({json:{satellite_history:true}});
      assert.equal(url.pathname,'/observations/satellite');
      assert.equal(Number(url.searchParams.get('lat')),archive.site.lat);
      assert.equal(Number(url.searchParams.get('lon')),archive.site.lon);
      return route.fulfill({json:{status:'ready',archive}});
    });
    await page.goto('http://localhost/');
    await page.addStyleTag({path:path.join(root,'satellite-history.css')});
    await page.evaluate(({asset,saved}) => {
      window.atlasFiles = {[asset]:saved};
      window.formatPoint = (x,y) => y + ', ' + x;
      window.bundle = true;
      Date.now = () => Date.parse('2026-12-28T00:00:00Z');
    },{asset,saved});
    const open = async (site) => {
      await page.evaluate(site => window.satelliteHistory.open(site),site);
      await page.waitForSelector('#sh-change');
    };
    const text = id => page.textContent('#sh-'+id);
    await page.addScriptTag({path:path.join(root,'satellite-history.js')});
    await open(null);
    assert.equal(await text('delta'),'+0.061585 NDCI');
    assert.match(await text('baseline'),/12 earlier days.*−0.095185/);
    assert.match(await text('review'),/Review this point/);
    assert.ok(await page.locator('#satellite-history').evaluate(el => el.scrollWidth <= el.clientWidth));
    await page.selectOption('#sh-year','2020');
    assert.equal(await text('delta'),'');
    assert.match(await text('basis'),/Archive at 00:00 UTC/);
    assert.match(await text('baseline'),/confirmed receipt/);
    assert.equal(await text('review'),'');
    await page.selectOption('#sh-site',{index:1});
    assert.match(await text('baseline'),/over 21 days old/);
    await page.selectOption('#sh-site',{index:2});
    assert.match(await text('baseline'),/24 Dec 2026/);

    // Reload with local requests enabled. The synthetic point has two prior UTC
    // days across a year boundary. One was sampled twice and counts only once.
    await page.reload();
    await page.evaluate(() => {
      window.formatPoint = (x,y) => y + ', ' + x;
      Date.now = () => Date.parse('2027-01-22T00:00:00Z');
    });
    await page.addScriptTag({path:path.join(root,'satellite-history.js')});
    const sample = (date,ndci,props={}) => ({observed_at:date+'T08:00:00Z',available_at:date+'T08:15:00Z',
      ndci,valid_pixels:20,total_pixels:25,area_m2:10000,...props});
    const rows = [
      sample('2026-11-16',.9), // 46 days before the latest reading
      sample('2026-11-17',.1),
      sample('2026-11-17',.3,{observed_at:'2026-11-17T10:00:00+01:00',available_at:'2026-11-17T09:30:00Z'}),
      sample('2026-12-20',.9,{available_at:'2027-01-22T00:00:00.000001Z'}),
      sample('2026-12-21',.9,{available_at:'2027-01-01T12:00:00'}),
      sample('2026-12-22',.9,{available_at:'2026-12-22T07:59:59Z'}),
      sample('2026-12-23',.9,{area_m2:5000}),
      sample('2026-12-24',.9,{valid_pixels:19}),
      sample('2026-12-31',.4),
      sample('2027-01-01',.35,{available_at:'2027-01-22T00:00:00Z'})
    ];
    const point = {x:34.5,y:-12.04,name:'Test point'};
    archive = {site:{lat:point.y,lon:point.x},days:rows,start:'2026-11-01',end:'2027-01-01',errors:[],
      months:['2026-11','2026-12','2027-01'].map(month => ({month,checked_days:1}))};
    await open(point);
    await page.selectOption('#sh-year','2027');
    assert.equal(await text('delta'),'+0.050000 NDCI');
    assert.match(await text('baseline'),/2 earlier days.*0.300000/);
    assert.match(await text('review'),/Review this point/);
    await page.selectOption('#sh-year','2026');
    assert.match(await text('basis'),/1 Jan 2027/);
    assert.match(await text('baseline'),/2 earlier days.*0.550000/);
    assert.equal(await text('delta'),'−0.150000 NDCI');
    await page.selectOption('#sh-date',{index:1});
    assert.match(await text('baseline'),/Only one/);
    assert.equal(await text('review'),'');
    await page.evaluate(() => {Date.now = () => Date.parse('2027-01-23T00:00:00Z')});
    await page.selectOption('#sh-year','2027');
    assert.match(await text('baseline'),/over 21 days old/);
    assert.deepEqual(errors,[]);
    console.log('PASS · AlgaDoc station comparisons, UTC receipt cutoffs, year boundaries and coverage');
  } finally {
    await browser.close();
  }
}
main().catch(error => {console.error(error); process.exitCode=1});
