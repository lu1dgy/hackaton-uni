'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const {runInNewContext} = require('node:vm');
const script = readFileSync(join(__dirname, '../design/globe/report.js'), 'utf8');

async function report(options = {}) {
  let downloaded, filename;
  class LocalURL extends URL {
    static createObjectURL(blob) { downloaded = blob; return 'blob:report'; }
    static revokeObjectURL() {}
  }
  const window = {};
  const document = {
    head: {querySelectorAll: () => []}, body: {append() {}},
    createElement: () => ({click() {filename = this.download;}, remove() {}})
  };
  runInNewContext(script, {window, document, Blob, URL: LocalURL, setTimeout: fn => fn()});
  window.exportLakeReport({name: 'Lake Kinneret', lat: 32.82, lon: 35.59,
    assessment: {status: 'routine'}, ...options});
  assert.match(filename, /^AlgaDoc-Lake-Kinneret-.*\.html$/);
  return downloaded.text();
}

test('point details and dated log entries are escaped, newest first', async () => {
  const station = {name: 'Pump <A> & "B"', station: {role: 'intake', depth_m: 2.45,
    filter_um: 125, source_id: "point'1<test>"}};
  const actions = [
    {action: 'Requested a sample', at: '2026-12-27T09:17:42Z', note: '', status: null, asOf: null},
    {action: 'Inspected filter', at: '2026-12-27T11:45:08Z', note: 'Check & record\n<img src=x onerror=alert(1)>',
      status: 'watch', asOf: '2026-12-27T11:20:00Z'}
  ];
  const html = await report({station, actions});
  assert.ok(html.includes('Pump &lt;A&gt; &amp; &quot;B&quot;'));
  assert.ok(html.includes('Water intake · Depth 2.45 m · Filter opening 125 µm'));
  assert.ok(html.includes('Wind reference ID point&#39;1&lt;test&gt;'));
  assert.ok(html.includes('Action log'));
  assert.ok(html.includes('2026-12-27 11:45 UTC'));
  assert.ok(html.includes('2026-12-27 09:17 UTC'));
  assert.ok(html.includes('Status · watch · Assessed 2026-12-27 11:20 UTC'));
  assert.ok(html.includes('Check &amp; record\n&lt;img src=x onerror=alert(1)&gt;'));
  assert.doesNotMatch(html, /<img|<test>|<A>/);
  assert.ok(html.indexOf('Inspected filter') < html.indexOf('Requested a sample'));
  assert.equal(actions[0].action, 'Requested a sample');
});

test('optional fields and absent records are omitted, surface depth stays zero', async () => {
  const html = await report({station: {name: 'Pier', station: {role: 'observation', depth_m: 0,
    filter_um: null, source_id: null}}, actions: []});
  assert.ok(html.includes('Observation point · Depth 0 m'));
  assert.doesNotMatch(html, /Filter opening|Wind reference ID|Action log/);
  const original = await report();
  assert.doesNotMatch(original, /Saved point|Action log|undefined|null/);
  assert.match(original, /Water observations.*Weather forecast/s);
});

test('an independent note preserves its date without borrowing the current assessment', async () => {
  const html = await report({station: null, actions: [{at: '2026-12-27T19:10:00Z',
    action: 'Recorded a note', note: 'Pending visit', status: null, asOf: null}]});
  const log = html.split('<h2>Action log</h2>')[1];
  assert.match(log, /Recorded a note.*2026-12-27 19:10 UTC.*Pending visit/s);
  assert.doesNotMatch(log, /Routine|Status ·|Assessed|Unavailable/);
});

test('legacy provider notes print in English and operator text stays intact', async () => {
  const {weather,water} = JSON.parse(readFileSync(join(__dirname, '../tasks/real.json'),'utf8'))[0];
  weather.limitation = 'Прогноз Open-Meteo недоступен (Offline). Получено 23 из 24 часов прогноза. ' +
    'Отсутствуют значения (2); пропуски оставлены null.';
  water.limitation = 'NDCI рассчитан для участка 100 × 100 м. Не подтверждает цветение или наличие токсинов.';
  const html = await report({water,weather});
  assert.doesNotMatch(html, /\p{Script=Cyrillic}/u);
  assert.match(html, /23 of 24 forecast hours/);
  assert.match(html, /Open-Meteo was unavailable/);
  assert.equal(html.match(/100 × 100 m/g).length, 1);
  const archived = await report({
    water:{...water,observations:[],limitation:'За 45 дней не найден пригодный участок воды в доступных снимках.'},
    actions:[{action:'Recorded a note',note:'Проба <А>',at:'2026-12-27T09:17:42Z'}]
  });
  assert.match(archived, /45 days/);
  assert.match(archived, /Проба &lt;А&gt;/);
});
