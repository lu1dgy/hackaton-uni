'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const {runInNewContext} = require('node:vm');

const script = readFileSync(join(__dirname, '../design/globe/intake-wind.js'), 'utf8');
const {project} = runInNewContext(script + '\nintakeWind');
const start = {x: 0, y: 0}, east = {x: 1, y: 0}, north = {x: 0, y: 1};
const wind = (direction, speed = 4) => ({wind_from_deg: direction, wind_m_s: speed});
const close = (actual, expected, tolerance = 1e-8) =>
  assert.ok(Math.abs(actual - expected) < tolerance, actual + ' vs ' + expected);

test('wind from the west points toward an eastern intake', () => {
  const result = project(start, east, wind(270));
  assert.equal(result.toward_m_s, 4);
  assert.equal(result.bearing_deg, 90);
  close(result.distance_m, 111195, 1);
  assert.equal(project(east, start, wind(270)).toward_m_s, -4);
  assert.equal(project(start, east, wind(90)).toward_m_s, -4);
  close(project(start, east, wind(225)).toward_m_s, Math.sqrt(8));
});

test('north, crosswind and calm work with a zero in any input', () => {
  assert.equal(project(start, north, wind(0)).bearing_deg, 0);
  assert.equal(project(start, north, wind(360)).toward_m_s, -4);
  assert.equal(project(start, north, wind(180)).toward_m_s, 4);
  assert.equal(project(start, north, wind(90)).toward_m_s, 0);
  assert.equal(project(start, north, wind(0, 0)).toward_m_s, 0);
});

test('distance and initial bearing follow the short arc at the date line', () => {
  const result = project({x: 179.9, y: 60}, {x: -179.9, y: 60}, wind(270));
  close(result.distance_m, 11119.5, 1);
  close(result.bearing_deg, 89.9134, 0.001);
  close(result.toward_m_s, 4, 0.001);
});

test('no projection for unknown weather or undefined bearings', () => {
  for (const row of [null, {}, wind(null), wind('90'), wind(-1), wind(361), wind(NaN),
                     wind(0, null), wind(0, -1), wind(0, Infinity)]) {
    assert.equal(project(start, north, row), null);
  }
  for (const point of [undefined, {}, start, {x: 0, y: '0'}, {x: 181, y: 0},
                       {x: 180, y: 0}, {x: 0, y: -91}, {x: NaN, y: 0}]) {
    assert.equal(project(start, point, wind(90)), null);
    assert.equal(project(point, start, wind(90)), null);
  }
  assert.equal(project({x: 180, y: 10}, {x: -180, y: 10}, wind(0)), null);
});

test('weekly directional proxy keeps ensemble members paired',()=>{
  const {outlook}=runInNewContext(script+'\nintakeWind');
  const samples=[...Array(12).fill([1,0]),...Array(4).fill([-1,0]),[undefined,1]];
  const v=outlook(start,east,samples);
  close(v.toward_fraction,.75);
  close(v.p10_p50_p90[1],1);
  close(outlook(start,north,samples).toward_fraction,0);
  close(outlook(east,start,samples).toward_fraction,.25);
  assert.equal(outlook(start,start,samples),null);
  assert.equal(outlook(start,east,samples.slice(0,9)),null);
});
