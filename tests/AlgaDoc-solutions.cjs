// Run with node --test tests/AlgaDoc-solutions.cjs. No browser or live services required.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {assess} = require('../design/globe/AlgaDoc-solutions.js');
const book = require('../design/globe/assets/AlgaDoc-outlook.json');
const index = require('../design/globe/assets/AlgaDoc-solutions.json');
const reference = require('../design/globe/assets/AlgaDoc-taxa.json');

// Cross a leap day so that the 30-day cutoff cannot be approximated by a calendar month.
const issued = '2024-03-30', cutoff = '2024-02-29', old = '2024-02-28', future = '2024-03-31';
const card = {lake_id: 42, scope: 'lake', issued, windows: []};
const survey = {lake_id: 42, date: issued, source: 'Local survey', bloom: 'yes'};
const inlet = {load: 'yes', feasible: 'yes'};
const grazers = {constraint: 'scarce', edible: 'yes'};
const predators = {constraint: 'fish', edible: 'yes', habitat: 'yes'};
const flow = (day = issued, amount = 10) => ({
  kind: 'inflow', unit: 'm3/s', latest: [day, amount], method: 'operator_reported',
  source: 'Test gauge', url: 'https://example.org/gauge'
});
const sample = (date = issued, value = 0.02, bound = null) => ({
  station: 'A', source: 'lab', date, analyte: 'total_phosphorus', unit: 'mg P/L', value, bound
});
const archive = row => ({version: 1, issued, lakes: {42: row}});
const run = (row = {}, entry, extra = {}) => assess({...card, ...extra}, archive(row), reference, entry);
const manual = answers => run({}, {...survey, ...answers});
const status = result => Object.fromEntries(result.options.map(o => [o.id, o.status]));
const gaps = {inflow: 'gap', fish: 'gap', zoo: 'gap'};

test('the entire atlas keeps observations local and never promotes archive data to a candidate', t => {
  assert.equal(index.issued, book.issued);
  const size = Object.keys(reference).length;
  assert.ok(size >= 89);
  const start = new Date(Date.parse(book.issued) - 30 * 86400000).toISOString().slice(0, 10);
  const fresh = day => day >= start && day <= book.issued;
  const counts = {lakes: 0, inflow: 0, zoo: 0, noLead: 0, historicalOnly: 0, opticalRise: 0};
  for (const [id, row] of Object.entries(book.catalogue)) {
    const input = book.examples[id] || {
      lake_id: Number(id), issued: book.issued, scope: 'lake', summaryOnly: true,
      ndci_review: book.ndci_reviews?.[id],
      windows: [14, 30].map((lead, j) => ({
        lead, status: row[9+j], probability: row[7+j], mode: row[12+2*j], product: row[16+j]
      }))
    };
    const result = assess(input, index, reference);
    const local = index.lakes[id] || {};
    const d = result.evidence;
    assert.equal(result.lake_id, Number(id), id);
    assert.equal(result.issued, book.issued, id);
    assert.equal(result.local, null, id);
    assert.deepEqual(result.candidate, [], id);
    assert.equal(d.reference_size, size, id);
    assert.deepEqual(d.flow, local.inflow || null, id);
    assert.deepEqual(d.nutrients, local.nutrients || [], id);
    assert.equal(d.residence_days, local.residence ?? null, id);
    const taxa = local.taxa || [];
    assert.equal(d.taxon_dates, new Set(taxa.map(r => r[0])).size, id);
    assert.equal(d.species.length, new Set(taxa.map(r => r[1])).size, id);
    for (const item of d.species) {
      const record = taxa.find(r => r[1] === item.code);
      assert.deepEqual([item.day, item.code, item.source], record, id);
      assert.equal(item.name, reference[item.code].name, id);
    }
    const checkFlow = (local.inflow?.latest[1] > 0 && fresh(local.inflow.latest[0])) ||
      local.nutrients?.some(n => n.value > 0 && fresh(n.date));
    const checkGrazing = taxa.some(r => fresh(r[0]));
    assert.equal(result.options.length, 3, id);
    const state = status(result);
    const oldSamples = local.nutrients?.length && local.nutrients.every(n => n.date < start);
    assert.deepEqual(state, {
      inflow: checkFlow ? 'investigate' : oldSamples ? 'history' : 'gap',
      zoo: checkGrazing ? 'investigate' : taxa.length ? 'history' : 'gap',
      fish: 'gap'
    }, id);
    const expected = [checkFlow && 'inflow', checkGrazing && 'zoo'].filter(Boolean);
    assert.deepEqual(result.review, expected, id);
    counts.lakes++;
    if (!expected.length) counts.noLead++;
    if (!expected.length && Object.values(state).includes('history')) counts.historicalOnly++;
    if (d.optical?.flag) counts.opticalRise++;
    for (const key of expected) counts[key]++;
  }
  t.diagnostic(JSON.stringify(counts));
});

test('the reference can grow without inventing occurrences, dates or current dominance', () => {
  const extended = {...reference, TEST: {name: 'Additional test taxon'}};
  const taxa = Object.keys(extended).map(code => [old, code, 'lab']);
  taxa.push([issued, 'TEST', 'lab'], [issued, 'TEST', 'lab'], [future, 'C01', 'lab']);
  const data = archive({taxa});
  const before = structuredClone(data);
  const result = assess(card, data, extended);
  assert.equal(result.evidence.reference_size, Object.keys(extended).length);
  assert.equal(result.evidence.species.length, Object.keys(extended).length);
  assert.equal(result.evidence.taxon_dates, 2);
  assert.equal(result.evidence.species[0].name, extended.TEST.name);
  assert.deepEqual(result.review, ['zoo']);
  assert.deepEqual(result.candidate, []);
  assert.deepEqual(data, before);
  assert.deepEqual(assess({...card, lake_id: 43}, data, extended).evidence.species, []);
});

test('each candidate requires its own conditions and a confirmed bloom', () => {
  for (const [id, answers] of Object.entries({inflow: inlet, zoo: grazers, fish: predators})) {
    const result = manual(answers);
    assert.deepEqual(result.candidate, [id]);
    assert.match(result.heading, /^For expert review/);
    if (id === 'fish') {
      assert.match(result.heading, /local food web/i);
      assert.doesNotMatch(result.heading, /stocking/i);
      assert.match(result.options.find(o => o.id === id).next, /fisheries specialist/i);
    }
    assert.deepEqual(result.review, [id]);
    assert.equal(status(result)[id], 'candidate');
    for (const key of ['bloom', ...Object.keys(answers)]) {
      const partial = manual({...answers, [key]: 'unknown'});
      assert.deepEqual(partial.candidate, [], id + ' without ' + key);
      if (key === 'bloom') assert.equal(status(partial)[id], 'investigate');
    }
  }
});

test('negative findings override other evidence and explain the hold', () => {
  const strong = {inflow: flow(), taxa: [[issued, 'C01', 'lab']]};
  for (const [id, override, reason] of [
    ['inflow', {load: 'no'}, /load/i],
    ['inflow', {feasible: 'no'}, /intercept|throughflow|exchange/i],
    ['zoo', {edible: 'no'}, /consume|diet/i],
    ['zoo', {constraint: 'none'}, /no grazing deficit/i],
    ['zoo', {constraint: 'fish'}, /fish/i],
    ['fish', {edible: 'no'}, /consume|diet/i],
    ['fish', {constraint: 'none'}, /no grazing deficit/i],
    ['fish', {constraint: 'scarce'}, /other than fish/i],
    ['fish', {habitat: 'no'}, /habitat/i]
  ]) {
    const result = run(strong, {...survey, ...inlet, ...predators, ...override});
    const option = result.options.find(o => o.id === id);
    assert.equal(option.status, 'hold', id);
    assert.match(option.reason, reason);
    assert.ok(option.next.length > 0);
    assert.doesNotMatch(option.next, /compare filters|filter compatibility|considering any introduction|stocking/i);
    assert.ok(!result.review.includes(id));
  }
  const negative = run(strong, {...survey, ...inlet, ...predators, bloom: 'no'});
  assert.deepEqual(negative.review, []);
  assert.deepEqual(negative.candidate, []);
  for (const option of negative.options) {
    assert.equal(option.status, 'hold');
    assert.match(option.reason, /bloom/i);
    assert.match(option.next, /newer observations/i);
  }
});

test('only a later, usable lake rise prompts another field check after a negative survey', () => {
  const date = '2024-03-26';
  const entry = {...survey, date, ...inlet, ...predators, bloom: 'no'};
  const rising = {status: 'ok', day: '2024-03-27', delta: 0.08, flag: true};
  const check = lake => run({inflow: flow()}, entry, {ndci_review: {
    issued, max_age_days: 10, lake, stations: [{comparison: rising}]
  }});
  const result = check(rising);
  assert.match(result.heading, /newer satellite/i);
  assert.ok(result.why.includes(date) && result.why.includes(rising.day));
  assert.match(result.why, /locations/i);
  assert.deepEqual(result.candidate, []);
  assert.deepEqual(result.review, []);
  for (const o of result.options) {
    assert.equal(o.status, 'hold');
    assert.match(o.next, /field check/i);
  }
  for (const patch of [{day: date}, {day: '2024-03-25', held_by_date: issued},
    {day: future}, {held_by_date: future}, {lake_id: 43}, {status: 'stale'}, {flag: false}]) {
    const unchanged = check({...rising, ...patch});
    assert.equal(unchanged.heading, check(null).heading);
    assert.deepEqual(unchanged.options, check(null).options);
  }
});

test('an observed negative diet finding is specific to this survey and differs from unknown', () => {
  for (const [id, answers] of [['fish', predators], ['zoo', grazers]]) {
    const negative = manual({...answers, edible: 'no'});
    const unknown = manual({...answers, edible: 'unknown'});
    const option = negative.options.find(o => o.id === id);
    assert.equal(option.status, 'hold');
    assert.match(option.reason, /survey.*observed conditions/i);
    assert.doesNotMatch(option.reason, /cannot consume/i);
    assert.equal(status(unknown)[id], 'investigate');
    assert.deepEqual(unknown.candidate, []);
  }
});

test('ties remain ties and a weaker lead does not displace a candidate', () => {
  for (const [id, answers] of [['zoo', grazers], ['fish', predators]]) {
    const tied = manual({...inlet, ...answers});
    assert.deepEqual(tied.candidate, ['inflow', id]);
    assert.deepEqual(tied.review, tied.candidate);
    const pending = manual({...inlet, ...answers, bloom: 'unknown'});
    assert.deepEqual(pending.candidate, []);
    assert.deepEqual(pending.review, ['inflow', id]);
    const mixed = run({inflow: flow()}, {...survey, ...answers});
    assert.equal(status(mixed).inflow, 'investigate');
    assert.deepEqual(mixed.review, [id]);
  }
});

test('local surveys expire after day 30 and never cross lake or issue boundaries', () => {
  const report = {...survey, ...inlet, ...predators};
  for (const date of [issued, cutoff]) assert.deepEqual(manual({...report, date}).candidate, ['inflow', 'fish']);
  for (const patch of [{lake_id: 43}, {date: old}, {date: future}, {date: '2024-02-30'},
    {date: null}, {source: '   '}, {source: null}, {source: false}, {source: 7}, {source: {}}]) {
    const result = manual({...report, ...patch});
    assert.equal(result.local, null);
    assert.deepEqual(status(result), gaps);
  }
  const unknown = manual({source: '  Visit  ', bloom: true, load: 1, constraint: 'maybe'});
  assert.equal(unknown.local.source, 'Visit');
  for (const key of ['bloom','load','feasible','edible','constraint','habitat']) assert.equal(unknown.local[key], 'unknown');
  assert.deepEqual(status(unknown), gaps);
});

test('no archive, unrecognised archive, missing lake, replay and invalid card', () => {
  const data = archive({inflow: flow(), nutrients: [sample()], taxa: [[issued, 'C01', 'lab']]});
  for (const bad of [undefined, {...data, version: 2}, {...data, issued: future}, {...data, issued: 'invalid'}]) {
    const result = assess(card, bad, reference);
    assert.equal(result.evidence.archive, null);
    assert.deepEqual(status(result), gaps);
  }
  assert.deepEqual(status(assess({...card, lake_id: 43}, data, reference)), gaps);
  for (const extra of [{replay: true}, {scope: 'point'}, {issued: '2025-02-29'}, {issued: null},
    {lake_id: 0}, {lake_id: -1}, {lake_id: '42'}, {lake_id: 3.5}, {lake_id: 2 ** 53}]) {
    assert.equal(assess({...card, ...extra}, data, reference, {...survey, ...inlet}), null);
  }
});

test('explicit lake mismatches are rejected at the archive, card and record levels', () => {
  const mismatch = {lake_id: 43};
  const row = {...mismatch, inflow: flow(), nutrients: [sample()], taxa: [[issued, 'C01', 'lab']]};
  assert.deepEqual(run(row), run());
  const water_exchange = {...mismatch, status: 'estimated', residence_days: 50, records: [flow()]};
  const windows = [{...mismatch, status: 'ok', lead: 14, probability: 0.95}];
  const inflow = {...flow(), ...mismatch};
  const nutrients = [{...sample(), ...mismatch}];
  assert.deepEqual(run({inflow, nutrients}, undefined, {water_exchange, windows}), run());
});

test('archive timing distinguishes fresh leads, historical context and future observations', () => {
  const row = day => ({inflow: flow(day), nutrients: [sample(day)], taxa: [[day, 'C01', 'lab']]});
  for (const day of [issued, cutoff]) {
    const result = run(row(day));
    assert.deepEqual(result.review, ['inflow', 'zoo']);
    assert.deepEqual(result.candidate, []);
    assert.deepEqual(run({nutrients: [sample(day)]}).review, ['inflow']);
  }
  const history = run(row(old));
  assert.equal(status(history).inflow, 'history');
  assert.equal(status(history).zoo, 'history');
  assert.deepEqual(history.review, []);
  assert.deepEqual(history.candidate, []);
  assert.equal(history.evidence.flow.latest[0], old);
  assert.equal(history.evidence.taxon_dates, 1);
  for (const day of [future, '2024-02-30']) assert.deepEqual(run(row(day)), run());
});

test('only positive, dated inflow in the expected units counts and the latest valid reading wins', () => {
  for (const invalid of [{...flow(), kind: 'outflow'}, {...flow(), kind: 'irrigation_withdrawal'},
    {...flow(), unit: 'L/s'}, flow(issued, -1), flow(issued, Infinity), flow(issued, '30')]) {
    assert.equal(run({inflow: invalid}).evidence.flow, null);
  }
  const foreign = {...flow(), lake_id: 43};
  const other = run({}, undefined, {water_exchange: {records: [foreign]}});
  assert.equal(other.evidence.flow, null);
  assert.deepEqual(other.review, []);
  const records = [flow(future, 30), flow(issued, 0), flow(old, 50)];
  for (const order of [records, [...records].reverse()]) {
    const result = run({inflow: flow(cutoff)}, undefined, {water_exchange: {records: order}});
    assert.equal(result.evidence.flow.latest[1], 0);
    assert.deepEqual(result.review, []);
  }
});

test('a reporting limit or zero is not a measured positive concentration', () => {
  for (const reading of [sample(issued, null, 0.01), sample(issued, 0)]) {
    const result = run({nutrients: [reading]});
    assert.deepEqual(result.evidence.nutrients, [reading]);
    assert.deepEqual(result.review, []);
  }
  for (const invalid of [sample(issued, null), sample(issued, 1, 2), sample(issued, -1),
    sample(issued, NaN), {...sample(), unit: 'unknown'}]) {
    assert.deepEqual(run({nutrients: [invalid]}).evidence.nutrients, []);
  }
});

test('a station signal never becomes lake-wide evidence, even alongside a valid lake comparison', () => {
  const rise = {status: 'ok', day: '2024-03-09', flag: true, delta: 0.05};
  const review = {issued, source: 'Sentinel-2', max_age_days: 21, threshold: 0.05,
    stations: [{comparison: {...rise, day: issued, delta: 0.9}}]};
  const screen = (lake, patch) => run({}, undefined, {ndci_review: {...review, lake, ...patch}});
  for (const bad of [undefined, {...rise, day: '2024-03-08'}, {...rise, day: future},
    {...rise, held_by_date: future}, {...rise, lake_id: 43},
    {...rise, status: 'stale'}, {...rise, delta: NaN}, {...rise, flag: 'true'}]) {
    assert.equal(screen(bad).evidence.optical, null);
  }
  assert.equal(screen(rise, {issued: old}).evidence.optical, null);
  assert.equal(screen(rise, {lake_id: 43}).evidence.optical, null);
  const positive = screen(rise);
  assert.equal(positive.evidence.optical.delta, 0.05);
  assert.deepEqual(status(positive), gaps);
  assert.deepEqual(positive.review, []);
  const negative = screen({...rise, flag: false, delta: 0.049});
  assert.equal(negative.evidence.optical.flag, false);
  assert.notEqual(negative.heading, positive.heading);
});

test('even extreme valid weekly probabilities cannot identify a cause', () => {
  const week = (lead, probability, status = 'ok') => ({lead, probability, status, mode: 'season', product: 'Lakes_cci'});
  const windows = [week(14, 0), week(30, 1), week(7, 1), week(14, NaN),
    {...week(14, 0.85), input_date: future},
    week(14, -0.01), week(30, 1.01), week(14, 1, 'no_history')];
  const result = run({}, undefined, {windows});
  assert.deepEqual(result.evidence.weeks.map(w => [w.lead, w.probability]), [[14, 0], [30, 1]]);
  assert.deepEqual(status(result), gaps);
  assert.deepEqual(result.review, []);
});
