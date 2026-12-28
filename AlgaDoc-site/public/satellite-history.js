'use strict';
// Retrospective samples are deliberately isolated from streams, Live and alerts.
window.satelliteHistory = (() => {
  const file = 'assets/AlgaDoc-satellite-history.json';
  const api = '/observations/satellite';
  const local = !window.bundle && /^https?:$/.test(location.protocol) &&
    ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  const presets = [
    {id:'kinneret-tal-a', name:'Lake Kinneret · Station A', lat:32.82058, lon:35.58735},
    {id:'kinneret-control', name:'Lake Kinneret · C1 control', lat:32.82, lon:35.59},
    {id:'tahoe', name:'Lake Tahoe · USA', lat:39.095, lon:-120.04},
    {id:'malawi-open', name:'Lake Malawi · Open water', lat:-12.04, lon:34.5},
    {id:'titicaca-open', name:'Lake Titicaca · Open water', lat:-15.8815, lon:-69.3538},
    {id:'garda-open', name:'Lake Garda · Open water', lat:45.6032, lon:10.6713}
  ];
  const el = id => document.getElementById('sh-' + id);
  const same = (a,b) => a.lat === b.lat && a.lon === b.lon;
  const day = 86400000;
  const iso = time => new Date(time).toISOString().slice(0,10);
  const label = time => new Date(time).toLocaleDateString('en-GB', {
    day:'numeric', month:'short', year:'numeric', timeZone:'UTC'
  });
  const stamp = time => label(time) + ' · ' + new Date(time).toISOString().slice(11,16) + ' UTC';
  const signed = value => value.toFixed(5).replace('-', '−');
  const count = (n, label) => n.toLocaleString('en-US') + ' ' + label + (n === 1 ? '' : 's');
  let box, sites, point, archive, rows, coords, selected;
  let serial = 0, timer, bundled, apiReady, linked;

  function instant(value) {
    // An unzoned timestamp cannot establish what was known at a UTC cutoff.
    if (typeof value !== 'string' || !/T.*(?:Z|[+-]\d\d:\d\d)$/.test(value)) return NaN;
    // AlgaDoc logs microseconds. Date.parse alone truncates a receipt just after midnight.
    const extra = /\.\d{3}(\d{1,3})/.exec(value);
    return Date.parse(value) + (extra ? Number('0.' + extra[1]) : 0);
  }

  function median(values) {
    values.sort((a,b) => a-b);
    const middle = Math.floor(values.length / 2);
    return values.length % 2 ? values[middle] : (values[middle-1] + values[middle]) / 2;
  }

  function localChange(days, cutoff, selectedDay) {
    const grouped = new Map();
    for (const row of days) {
      if (row.area_m2 !== 10000 || row.total_pixels !== 25 ||
          !Number.isInteger(row.valid_pixels) || row.valid_pixels < 20 || row.valid_pixels > 25 ||
          !Number.isFinite(row.ndci) || Math.abs(row.ndci) > 1) continue;
      const observed = instant(row.observed_at), received = instant(row.available_at);
      if (!(observed < cutoff && observed <= received && received <= cutoff)) continue;
      const date = Math.floor(observed / day);
      if (!grouped.has(date)) grouped.set(date, []);
      grouped.get(date).push(row.ndci);
    }
    const latest = Math.max(...grouped.keys());
    if (selectedDay != null && latest !== selectedDay)
      return {gap:'No usable reading for the selected day had a confirmed receipt by this time.'};
    if (!grouped.size) return {gap:'No usable reading with a confirmed receipt time.'};
    if (Math.floor(cutoff / day) - latest > 21)
      return {gap:'The last usable reading on ' + label(latest*day) + ' is over 21 days old.'};
    const prior = [];
    for (const [date,values] of grouped) {
      if (date < latest && date >= latest-45) prior.push(median(values));
    }
    if (prior.length < 2)
      return {gap:'This comparison needs two earlier days of observations within 45 days. ' +
        (prior.length ? 'Only one is available.' : 'None are available.')};
    const value = median(grouped.get(latest)), reference = median(prior);
    return {date:latest*day, value, reference, n:prior.length, delta:Number((value-reference).toFixed(8))};
  }

  function showChange(row) {
    const now = Date.now(), selectedDay = Math.floor(instant(row.observed_at) / day);
    const past = selectedDay < Math.floor(instant(archive.days.at(-1).observed_at) / day) && (selectedDay+1)*day <= now;
    const cutoff = past ? (selectedDay+1)*day : now;
    // Use the whole point archive even if the chart starts in January.
    const change = localChange(archive.days, cutoff, past ? selectedDay : null);
    const review = !past && change.delta >= .05;
    el('change').classList.toggle('sh-review',review);
    el('basis').textContent = past ? 'Archive at 00:00 UTC on ' + label(cutoff) : 'Latest local change · ' + label(now) + ' UTC';
    el('delta').textContent = change.gap ? '' : (change.delta > 0 ? '+' : '') +
      change.delta.toFixed(6).replace('-', '−') + ' NDCI';
    el('baseline').textContent = change.gap ||
      ('On ' + label(change.date) + ' the daily NDCI was ' + signed(change.value) +
       '. The median over ' + count(change.n,'earlier day') + ' in the preceding 45 days was ' +
       change.reference.toFixed(6).replace('-', '−') + '.');
    el('review').textContent = review ? 'Review this point. NDCI rose by at least 0.05.' : '';
  }

  // This is a retrospective spatial contrast, independent of the as-of trend below.
  function sameDay(row) {
    const lake = archive.lake_context, now = Date.now();
    const observed = instant(row.observed_at), received = instant(row.available_at);
    if (!lake || !(observed <= received && received <= now && lake.as_of <= iso(now))) return;
    return lake.matches[iso(observed)];
  }

  function showArea(row) {
    const lake = archive.lake_context, sample = sameDay(row);
    el('area').hidden = !lake;
    if (!lake) return;
    el('area-date').textContent = label(row.observed_at) + ' · UTC';
    el('area-point').textContent = signed(row.ndci);
    el('area-lake').textContent = sample ? sample.ndci_median.toFixed(6).replace('-', '−') : '—';
    el('area-cover').textContent = sample ? (100*sample.coverage).toFixed(1) + '% coverage' : 'No match';
    el('area-diff').textContent = sample ? (row.ndci > sample.ndci_median ? '+' : '') +
      (row.ndci-sample.ndci_median).toFixed(6).replace('-', '−') : '—';
    el('area-note').textContent = sample ?
      lake.source + ' · ' + count(sample.cells,'water cell') + ' · ' +
      (sample.scenes.includes(row.scene_id) ? 'Shared scene' : 'Same UTC date') + ' · HydroLAKES ' + lake.lake_id :
      'No usable area median paired with this point on this UTC date. Other dates are excluded.';
    el('area-scenes').textContent = sample ? 'Area scenes · ' + sample.scenes.join(' · ') : '';
  }

  function create() {
    box = document.createElement('dialog');
    box.id = 'satellite-history';
    box.setAttribute('aria-labelledby','sh-title');
    box.innerHTML = `
      <div class="sh-top"><span>Copernicus · Sentinel-2 L2A</span>
        <button id="sh-close" aria-label="Close satellite archive" autofocus>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M5 19 19 5"/></svg>
        </button>
      </div>
      <h3 id="sh-title">Satellite archive</h3>
      <div class="sh-site">
        <select id="sh-site" aria-label="Archive site"></select>
        <span id="sh-coords"></span>
      </div>
      <div id="sh-message"><span id="sh-status" role="status"></span> <button id="sh-retry" hidden>Retry</button></div>
      <div id="sh-body" hidden>
        <div class="sh-row">
          <strong id="sh-span"></strong>
          <select id="sh-year" aria-label="Archive year"></select>
          <button id="sh-download" aria-label="Download displayed observations as CSV">Download CSV</button>
        </div>
        <p id="sh-count"></p>
        <p id="sh-missing"></p>
        <div id="sh-series">
          <div class="sh-reading">
            <strong id="sh-value"></strong>
            <span>NDCI</span>
            <div class="sh-step">
              <button id="sh-prev" aria-label="Previous observation"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5 8 12l7 7"/></svg></button>
              <select id="sh-date" aria-label="Observation date, UTC"></select>
              <button id="sh-next" aria-label="Next observation"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>
            </div>
          </div>
          <div class="sh-graph">
            <div id="sh-axis"></div>
            <svg id="sh-plot" role="img"></svg>
            <div id="sh-ticks" aria-hidden="true"></div>
          </div>
          <div class="sh-meta" aria-live="polite">
            <span id="sh-capture"></span> <a id="sh-scene" target="_blank" rel="noopener">Scene ↗</a>
            <span id="sh-first"></span>
          </div>
          <section id="sh-area" aria-label="Point and observed lake area on the same day" aria-live="polite" hidden>
            <div class="sh-row"><strong>Same-day NDCI · point vs observed lake area</strong><span id="sh-area-date"></span></div>
            <div class="sh-values">
              <div><span>● Point</span><b id="sh-area-point"></b><small>100 × 100 m</small></div>
              <div><span>◆ Area median</span><b id="sh-area-lake"></b><small id="sh-area-cover"></small></div>
              <div><span>Difference</span><b id="sh-area-diff"></b><small>Point − area</small></div>
            </div>
            <p id="sh-area-note"></p>
          </section>
          <section id="sh-change" aria-live="polite" aria-labelledby="sh-basis">
            <div class="sh-row"><strong id="sh-basis"></strong><span id="sh-delta"></span></div>
            <p id="sh-baseline"></p>
            <p id="sh-review"></p>
          </section>
        </div>
        <details id="sh-months">
          <summary>Monthly coverage &amp; gaps</summary>
          <div class="sh-row" id="sh-check">
            <label>Date (UTC) <input type="date" id="sh-inspect"></label>
            <button id="sh-log" aria-label="Download scene log as CSV">Scene log (CSV)</button>
          </div>
          <div id="sh-results" aria-live="polite"></div>
          <p id="sh-extent"></p>
          <p id="sh-quality"></p>
          <button id="sh-summary" hidden>Three open-water sites · Nov–Dec 2026 (CSV)</button>
          <div class="sh-table">
            <table>
              <thead><tr><th>Month</th><th>Days<br>checked</th><th>Usable<br>days</th><th>Scenes</th><th>Filtered</th><th>Read<br>errors</th></tr></thead>
              <tbody id="sh-breakdown"></tbody>
            </table>
          </div>
        </details>
        <details id="sh-weekly" hidden>
          <summary>Station A · IOLR &amp; weather</summary>
          <p id="sh-conditions"></p>
          <div id="sh-week">
            <label>IOLR date · 00:00 UTC <select id="sh-event"></select></label>
            <div aria-live="polite">
              <div><span>M. flos-aquae · normalized biomass</span><b id="sh-biomass"></b></div>
              <div><span>ERA5 · preceding 168 h</span><b id="sh-complete"></b></div>
              <div><span>Sentinel-2</span><button id="sh-pick" title="Show on chart"></button><b id="sh-gap"></b></div>
              <div id="sh-paired"><span>NDCI · age at cutoff</span><b id="sh-age"></b></div>
            </div>
          </div>
          <section id="sh-taxon" hidden aria-label="Archived laboratory observation">
            <strong>Microcystis flos-aquae · C02</strong>
            <p id="sh-record"></p>
            <details id="sh-compare">
              <summary>Compare cell and colony sizes with a filter</summary>
              <div id="sh-sizes"></div>
            </details>
          </section>
          <p id="sh-overlap"></p>
          <p id="sh-shared"></p>
          <p id="sh-weather"></p>
          <p>Each week uses the last usable scene in the 168 hours before 00:00 UTC. IOLR gives no exact sampling or result time. Zero is a valid normalized biomass value. ERA5 is a reanalysis.</p>
          <p><a href="https://doi.org/10.1002/ece3.11475" target="_blank" rel="noopener">Tal et al.</a> ·
            <a href="https://doi.org/10.5281/zenodo.11207098" target="_blank" rel="noopener">IOLR weekly data</a> ·
            <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener">CC BY-SA 4.0</a> ·
            <button id="sh-era" aria-haspopup="dialog">ERA5 weather archive</button>
          </p>
        </details>
      </div>
      <details id="sh-load" hidden>
        <summary>Load a date range</summary>
        <form id="sh-form">
          <label>From <input id="sh-start" type="date" min="2015-01-01" required></label>
          <label>Through <input id="sh-end" type="date" min="2015-01-01" required></label>
          <button id="sh-submit">Load dates</button>
        </form>
        <p>Both dates are included (UTC). AlgaDoc sends the coordinates to satellite catalogues. Loading continues if you close this window.</p>
      </details>
      <p class="sh-note">NDCI measures an optical signal over 100 × 100 m. It cannot confirm a bloom or toxins.</p>
      <details>
        <summary>Method &amp; sources</summary>
        <p id="sh-origin"></p>
        <p id="sh-area-method"></p>
        <p id="sh-area-scenes"></p>
        <p>Each dot marks the last usable scene of a UTC day. Gaps indicate missing readings. The archive is separate from Live assessments.</p>
        <p>Contains modified Copernicus Sentinel-2 data. The water mask must cover 7 × 7 pixels. At least 20 of the central 25 pixels must yield a valid index.</p>
        <p>Each rejected scene counts once. Land or vegetation takes priority over cloud or shadow.</p>
        <p>“First received” is when AlgaDoc obtained the sample. The year filter applies to the chart and CSV downloads.</p>
        <p>The latest comparison uses readings received by now. Select an earlier date to see what AlgaDoc had received by the next UTC midnight. Each day carries equal weight, including days outside the year filter.</p>
        <p>A local NDCI increase of 0.05 prompts a review here only. It does not change forecasts or send alerts.</p>
      </details>`;
    document.body.append(box);
    el('close').onclick = () => box.close();
    box.onclick = event => {
      if (event.target !== box) return;
      const b = box.getBoundingClientRect();
      if (event.clientX < b.left || event.clientX > b.right || event.clientY < b.top || event.clientY > b.bottom) box.close();
    };
    box.onclose = () => {
      if (box.open) return;
      serial++;
      clearTimeout(timer);
      if (linked && location.hash.startsWith('#satellite/')) history.replaceState(null,'',location.pathname + location.search);
    };
    el('site').onchange = () => {
      const next = sites[el('site').selectedIndex];
      if (linked) history.replaceState(null,'','#satellite/' + next.id);
      choose(next);
    };
    el('year').onchange = () => {
      if(linked&&location.hash.split('/').length===3){
        history.replaceState(null,'','#satellite/'+point.id);
      }
      draw();
    };
    el('prev').onclick = () => show(selected-1);
    el('next').onclick = () => show(selected+1);
    el('date').onchange = () => show(el('date').selectedIndex);
    el('plot').onpointerdown = pick;
    el('plot').onpointermove = event => { if (event.buttons === 1) pick(event); };
    el('download').onclick = () => download(false);
    el('log').onclick = () => download(true);
    el('summary').onclick = () => saveCsv('AlgaDoc-summary.csv', '\ufeff'+archive.survey_csv);
    el('inspect').onchange = () => {
      const date = el('inspect').value;
      const i = rows.findIndex(r => r.observed_at.startsWith(date + 'T'));
      if (i >= 0) show(i);
      else inspect(date);
    };
    el('era').onclick = () => weatherHistory.open();
    el('compare').ontoggle=()=>{
      if(el('compare').open&&!el('sizes').querySelector('input')){
        taxonReference.compareSample(el('sizes'),'C02','Microcystis flos-aquae');
      }
    };
    el('retry').onclick = () => choose(point);
    el('start').onchange = () => { el('end').min = el('start').value; };
    el('form').onsubmit = event => {
      event.preventDefault();
      if (!apiReady || el('submit').disabled) return;
      message('Requesting scenes…', true);
      query(serial, {start:el('start').value, end:el('end').value});
    };
  }

  // These are independent of the current globe pin. Never match by lake name.
  function open(site, preset) {
    if (!box) create();
    linked = !!preset;
    sites = presets.slice();
    if (site) {
      const pin = {lat:+site.y.toFixed(6), lon:+site.x.toFixed(6), name:site.name};
      const saved = presets.find(p => same(p,pin));
      sites = [{...pin, name:'Map point · ' + (saved?.name || pin.name)}, ...presets.filter(p => p !== saved)];
    }
    el('site').replaceChildren(...sites.map(p => new Option(p.name)));
    el('site').selectedIndex = preset ? sites.indexOf(preset) : 0;
    if (!box.open) box.showModal();
    choose(sites[el('site').selectedIndex]);
  }

  function message(text, busy = false, retry = false) {
    el('message').hidden = !text;
    el('status').textContent = text;
    el('retry').hidden = !retry;
    for (const input of el('form').elements) input.disabled = busy;
  }

  async function choose(site) {
    const ticket = ++serial;
    clearTimeout(timer);
    point = site;
    archive = null;
    el('sizes').replaceChildren();
    apiReady = false;
    clearSeries();
    el('body').hidden = el('load').hidden = true;
    el('origin').textContent = '';
    for (const details of box.querySelectorAll('details')) details.open = false;
    el('coords').textContent = formatPoint(site.lon, site.lat, 6);
    const now = Date.now();
    el('start').max = el('end').max = el('end').value = iso(now);
    el('end').min = el('start').value = iso(now-29*day);
    box.scrollTop = 0;
    message('Loading archive…', true);
    if (local) {
      try {
        const flags = await fetch('/observations/status', {cache:'no-store',signal:AbortSignal.timeout(3000)});
        const enabled = flags.ok && (await flags.json()).satellite_history === true;
        if (ticket !== serial) return;
        if (enabled) {
          apiReady = true;
          return query(ticket);
        }
      } catch { /* An older server can still serve the packaged data. */ }
    }
    await fallback(ticket);
  }

  async function fallback(ticket, failed = false) {
    try {
      if (!bundled) {
        let data = window.atlasFiles?.[file];
        if (!data) {
          const response = await fetch(file,{priority:'high',signal:AbortSignal.timeout(45000)});
          if (!response.ok) throw Error();
          data = await response.json();
        }
        bundled = data.archives;
      }
      if (ticket !== serial) return;
      const saved = bundled.find(a => same(a.site,point));
      if (saved && !archive) display(saved);
      const missing = archive ? '' : 'No archive at this point. Choose a saved site.';
      const hint = !archive && location.protocol === 'file:' ? ' Open AlgaDoc-history.command on a Mac to load dates.' : '';
      message((failed ? 'Local server unavailable. ' : '') + missing + hint, false, local);
    } catch {
      if (ticket === serial) message('Could not read the saved archive.', false, true);
    }
  }

  async function query(ticket, range) {
    const {lat,lon} = point;
    try {
      const url = api + (range ? '' : '?' + new URLSearchParams({lat,lon}));
      const response = await fetch(url,{
        cache:'no-store', signal:AbortSignal.timeout(12000),
        ...(range && {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lat,lon,...range})})
      });
      if (ticket !== serial) return;
      if (response.status === 409) {
        message('Another date range is loading for this point…', true);
        timer = setTimeout(() => query(ticket), 2000);
        return;
      }
      if (response.status === 429) return message('Server busy. Try again shortly.');
      if (!response.ok && ![400,503].includes(response.status)) throw Error();
      const result = await response.json();
      if (ticket !== serial) return;
      if (response.status === 503 && !archive) throw Error();
      if (result.archive && !same(result.archive.site,point)) throw Error();
      if (result.start && result.end) {
        el('end').min = el('start').value = result.start;
        el('end').value = result.end;
      }
      el('load').hidden = false;
      if (result.archive && (!archive || result.status !== 'running')) display(result.archive);
      if (result.status === 'running') {
        const progress = result.total ? ' · ' + result.done + '/' + result.total + ' scenes' : '';
        const dates = result.start && result.end ? ' · ' + result.start + ' – ' + result.end : '';
        message('Loading' + dates + progress + '…', true);
        timer = setTimeout(() => query(ticket), 2500);
      } else {
        const error = result.error || (result.status === 'error' ? 'Source unavailable. Retry the date range.' : '');
        message(error || (archive ? '' : 'No archive at this point. Load dates or choose a saved site.'));
        el('load').open = !archive || !!error;
      }
    } catch {
      if (ticket !== serial) return;
      apiReady = false;
      el('load').hidden = true;
      await fallback(ticket,true);
    }
  }

  function display(data) {
    archive = data;
    const years = Array.from(new Set(data.months.map(m => m.month.slice(0,4))));
    el('year').replaceChildren(new Option('All years',''), ...years.reverse().map(y => new Option(y,y)));
    el('year').hidden = years.length < 2;
    el('origin').textContent = data.source + ' · ' + data.algorithm +
      (data.checked_at ? ' · Checked ' + stamp(data.checked_at) : '');
    el('summary').hidden = !data.survey_csv;
    el('area-method').textContent = data.lake_context ?
      'Diamonds show the median over the observed part of this lake on the same UTC day. At least 20 water cells and 10% coverage are required. The point may share a scene with the area estimate. This retrospective comparison uses the archive dated ' +
      data.lake_context.as_of + '. It does not measure a change over time.' : '';
    el('body').hidden = false;
    draw();
    const requested=linked&&location.hash.match(/^#satellite\/kinneret-tal-a\/(\d{4}-\d{2}-\d{2})$/);
    if(requested&&data.site.site_id==='kinneret-tal-a'&&data.weekly){
      const menu=el('event');
      if([...menu.options].some(o=>o.value===requested[1])){
        menu.value=requested[1];
        menu.onchange();
        el('weekly').open=true;
        el('compare').open=!el('compare').hidden;
        el('week').scrollIntoView({block:'start'});
      }else{
        el('conditions').textContent='No IOLR record for the requested date.';
        el('weekly').open=true;
        el('conditions').scrollIntoView({block:'center'});
      }
    }
  }

  function draw() {
    const year = el('year').value;
    const months = archive.months.filter(m => m.month.startsWith(year));
    rows = archive.days.filter(r => r.observed_at.startsWith(year));
    const start = year && archive.start < year + '-01-01' ? year + '-01-01' : archive.start;
    const end = year && archive.end > year + '-12-31' ? year + '-12-31' : archive.end;
    const sum = key => months.reduce((total,m) => total + m[key], 0);
    const checked = sum('checked_days');
    const days = (Date.parse(end) - Date.parse(start))/day + 1;
    const unchecked = days - checked;
    el('span').textContent = start === end ? label(start) : label(start) + ' – ' + label(end);
    el('download').disabled = !rows.length;
    const errors = sum('read_error');
    el('count').textContent = (days === 1 ? (rows.length ? 'Reading available' : 'No usable reading') :
      'Readings on ' + rows.length.toLocaleString('en-US') + ' of ' + count(days,'day')) +
      (errors ? ' · ' + count(errors,'read error') : '');
    const gaps = [];
    if (archive.lake_context && rows.length) {
      const pairs = rows.filter(sameDay).length;
      gaps.push(pairs + ' of ' + rows.length + ' dates with an area median');
      if (archive.scenes && !unchecked && !errors) {
        const seen = new Set(archive.scenes.filter(r=>r.observed_at.startsWith(year)).map(r=>r.observed_at.slice(0,10)));
        gaps.push(count(days-seen.size,'day') + ' without a scene', count(seen.size-rows.length,'day') + ' filtered out');
      }
    }
    if (unchecked > 0) gaps.push(count(checked,'day') + ' checked · ' + count(unchecked,'day') + ' with partial or no coverage');
    const failures = archive.errors.filter(e => e.start <= end && e.end >= start);
    if (failures.length) gaps.push('Catalogue unavailable · ' + failures.map(e =>
      e.start === e.end ? label(e.start) : label(e.start) + ' – ' + label(e.end)).join(', '));
    el('missing').textContent = gaps.join(' · ');
    el('missing').hidden = !gaps.length;
    el('series').hidden = !rows.length;
    el('inspect').min = start;
    el('inspect').max = end;
    el('check').hidden = !archive.scenes;
    el('log').disabled = !sum('candidates');
    el('conditions').textContent = '';
    if (rows.length) plot(start,end);
    else {
      clearSeries();
      inspect(archive.scenes?.find(r => r.observed_at.startsWith(year))?.observed_at.slice(0,10) || start);
    }
    el('extent').textContent = rows.length ? 'Readings · ' + label(rows[0].observed_at) +
      (rows.length > 1 ? ' – ' + label(rows.at(-1).observed_at) : '') : 'No usable readings in this range.';
    const exclusions = {cloud:'Cloud or shadow',land:'Land or vegetation',other:'Other masks',insufficient_pixels:'Too few pixels'};
    const reasons = Object.entries(exclusions).flatMap(([key,name]) => {
      const n = sum(key);
      return n ? [name + ' ' + n] : [];
    });
    el('quality').textContent = count(sum('candidates'),'scene') + ' · ' + sum('filtered') + ' filtered' +
      (reasons.length ? ' (' + reasons.join(', ') + ')' : '');
    el('breakdown').replaceChildren(...months.map(m => {
      const tr = document.createElement('tr');
      for (const v of [m.month, m.checked_days + '/' + m.calendar_days, m.usable_days, m.candidates, m.filtered, m.read_error])
        tr.insertCell().textContent = v;
      return tr;
    }));
    const weekly = archive.weekly;
    el('weekly').hidden = !weekly;
    pairedDates(weekly?.rows?.filter(r => r.event.startsWith(year)) || []);
    if (!weekly) return;
    const matches = year ? weekly.by_year[year] : weekly.pilot;
    el('overlap').textContent = 'No paired weekly records for ' + year + '.';
    if (matches) {
      el('overlap').textContent = (year || 'Historical study · 2018–2020') + ' · ' + matches.satellite_dates + '/' + matches.iolr_dates +
        ' weeks have a satellite reading and ' + matches.weather_complete + ' have complete weather. ' +
        matches.matched_dates + '/' + matches.biomass_dates + ' biomass dates have both. ' +
        'Confirmed available by 00:00 UTC on the sampling date · ' + matches.matched_as_of_dates + '.' +
        (matches.matched_verified_dates < matches.matched_dates ?
          ' The latest scene could only be verified for ' + matches.matched_verified_dates + ' matches.' : '');
    }
    const shared = weekly.overlap;
    el('shared').textContent = shared && !year ? label(shared.start) + ' – ' + label(shared.end) +
      ' · ' + shared.matched_dates + '/' + shared.biomass_dates +
      ' biomass dates have both satellite and weather data.' : '';
    const w = weekly.weather_at_scenes;
    el('weather').textContent = w && !year ? 'Complete 168 h ERA5 windows for ' +
      w.weather_complete + '/' + w.satellite_dates + ' satellite dates' +
      (w.start && w.end ? ' · ' + label(w.start) + ' – ' + label(w.end) : '') + '.' : '';
  }

  function pairedDates(weeks) {
    const menu = el('event');
    el('taxon').hidden=true;
    el('week').hidden = !weeks.length;
    menu.replaceChildren(...weeks.map(w => new Option(label(w.event),w.event)));
    if (!weeks.length) return;
    const reasons = {
      catalogue_error:'Catalogue unavailable', outside_archive:'Outside archive', partial_window:'Partial window',
      read_error:'Scene read failed', filtered:'Failed quality checks', no_scene:'No scene in 168 h'
    };
    const latest = weeks.findLast(w => w.biomass_normalized != null && w.observed_at && w.weather_complete);
    menu.value = (latest || weeks.at(-1)).event;
    menu.onchange = event => {
      const w = weeks[menu.selectedIndex];
      el('biomass').textContent = w.biomass_normalized ?? 'Missing';
      // Only the IOLR Station A series has a verified taxon for this field.
      const known=archive.site.site_id==='kinneret-tal-a';
      el('taxon').hidden=!known;
      const v=w.biomass_normalized;
      el('compare').hidden=!known||!Number.isFinite(v)||v<=0;
      if(el('compare').hidden)el('compare').open=false;
      el('record').textContent='Lake Kinneret · Station A · IOLR · '+label(w.event)+' · '+
        (!Number.isFinite(v)?'No biomass result for this date.':
          v===0?'Zero normalized biomass was recorded. This does not establish absence.':
          'Archived biomass measurement. Current presence and toxin levels are unknown.');
      if(event&&linked&&known&&location.hash.split('/').length===3){
        history.replaceState(null,'','#satellite/kinneret-tal-a/'+w.event);
      }
      el('complete').textContent = w.weather_complete ? 'Complete' : 'Incomplete';
      const pick = el('pick');
      pick.hidden = el('paired').hidden = !w.observed_at;
      el('gap').hidden = !!w.observed_at;
      el('gap').textContent = reasons[w.gap_reason] || 'No reading';
      const i = rows.findIndex(r => r.observed_at === w.observed_at);
      pick.disabled = i < 0;
      pick.textContent = w.observed_at ? label(w.observed_at) : '';
      el('age').textContent = w.observed_at ? signed(w.ndci) + ' · ' + w.age_hours.toFixed(1) + ' h' : '';
      pick.onclick = () => {
        show(i);
        el('date').focus({preventScroll:true});
        el('series').scrollIntoView({block:'nearest'});
      };
    };
    menu.onchange();
  }

  function clearSeries() {
    rows = coords = [];
    for (const id of ['date','axis','plot','ticks','capture','first','value','area-scenes']) el(id).replaceChildren();
    el('plot').removeAttribute('aria-label');
    el('scene').removeAttribute('href');
    el('scene').removeAttribute('title');
  }

  function plot(start,end) {
    const times = rows.map(r => Date.parse(r.observed_at));
    const medians = rows.map(r => sameDay(r)?.ndci_median);
    const values = rows.map(r => r.ndci).concat(medians.filter(Number.isFinite));
    const first = Date.parse(start), span = Date.parse(end) + day - first;
    const lo = Math.floor(Math.min(...values)*100)/100;
    const hi = Math.max(lo+.01, Math.ceil(Math.max(...values)*100)/100);
    const yFor = v => 100*(hi-v)/(hi-lo);
    coords = times.map((t,i) => [100*(t-first)/span, yFor(values[i]),
      Number.isFinite(medians[i]) ? yFor(medians[i]) : null]);
    el('axis').innerHTML = [hi,(hi+lo)/2,lo].map(v => '<span>' + v.toFixed(3).replace('-', '−') + '</span>').join('');
    const ticks = new Set([first, first+(span-day)/2, first+span-day].map(label));
    el('ticks').innerHTML = Array.from(ticks,t => '<span>' + t + '</span>').join('');
    const radius = rows.length > 200 ? 2 : 3;
    const graph = el('plot');
    graph.setAttribute('aria-label', 'NDCI by UTC date. ' + rows.length + ' observations between ' +
      label(times[0]) + ' and ' + label(times.at(-1)) + '. Use the date menu to read each value.');
    graph.innerHTML = [0,50,100].map(y => `<line x1="0" y1="${y}%" x2="100%" y2="${y}%"/>`).join('') +
      coords.map(([x,y]) => `<circle cx="${x}%" cy="${y}%" r="${radius}"/>`).join('') +
      coords.map(([x,,y]) => y == null ? '' : '<svg x="'+x+'%" y="'+y+'%" width="1" height="1" overflow="visible"><path d="M0 -5 5 0 0 5 -5 0Z"/></svg>').join('') +
      '<line id="sh-guide" y1="0" y2="100%"/><circle id="sh-dot" r="5"/>';
    el('date').replaceChildren(...times.map((t,i) => new Option(label(t),i)));
    show(rows.length-1);
  }

  function pick(event) {
    const b = el('plot').getBoundingClientRect();
    let nearest = Infinity, index;
    coords.forEach(([x,y,area],i) => {
      const distance = v => Math.hypot(event.clientX-b.left-x*b.width/100, event.clientY-b.top-v*b.height/100);
      const d = area == null ? distance(y) : Math.min(distance(y),distance(area));
      if (d < nearest) {nearest = d; index = i;}
    });
    show(index);
  }

  function show(i) {
    const row = rows[i];
    if (!row) return;
    selected = i;
    el('date').selectedIndex = i;
    el('prev').disabled = i === 0;
    el('next').disabled = i === rows.length-1;
    const [x,y] = coords[i];
    el('guide').setAttribute('x1',x+'%');
    el('guide').setAttribute('x2',x+'%');
    el('dot').setAttribute('cx',x+'%');
    el('dot').setAttribute('cy',y+'%');
    el('value').textContent = signed(row.ndci);
    el('capture').textContent = stamp(row.observed_at) + ' · ' + row.valid_pixels + '/' + row.total_pixels + ' pixels';
    el('first').textContent = instant(row.available_at) >= instant(row.observed_at) && instant(row.available_at) <= Date.now()
      ? 'First received ' + stamp(row.available_at) : 'Receipt time unconfirmed';
    showArea(row);
    showChange(row);
    el('scene').hidden = !/^https:\/\//.test(row.source);
    el('scene').href = el('scene').hidden ? '' : row.source;
    el('scene').title = row.scene_id;
    inspect(row.observed_at.slice(0,10));
    const w = archive.weekly?.weather?.[row.observed_at];
    if (w) {
      const prefix = 'Before ' + label(row.observed_at) + ' · ';
      el('conditions').textContent = prefix + (w.min_hours < 168 ?
        'Partial ERA5 data · minimum coverage ' + w.min_hours + '/168 h.' :
        '168 h means · Air ' + w.mean_air_temp_c.toFixed(1) + ' °C · Wind ' +
        w.mean_wind_m_s.toFixed(1) + ' m/s · Solar radiation ' + w.mean_shortwave_w_m2.toFixed(1) +
        ' W/m² · Total precipitation ' + w.sum_precip_mm.toFixed(1) + ' mm.');
    }
  }

  function inspect(date) {
    const panel = el('results'), input = el('inspect');
    panel.replaceChildren();
    if (!archive.scenes || !date || date < input.min || date > input.max) {
      panel.textContent = 'Pick a date in the displayed range.';
      return;
    }
    input.value = date;
    const items = archive.scenes.filter(r => r.observed_at.startsWith(date));
    const includes = r => r.start <= date && date <= r.end;
    if (archive.errors.some(includes)) panel.textContent = 'Catalogue request failed. Saved results may be incomplete.';
    else if (!archive.coverage.some(includes)) panel.textContent = 'Catalogue coverage is incomplete for this date.';
    else if (!items.length) panel.textContent = 'No scene found for this date.';
    const labels = {cloud:'Cloud or shadow',land:'Land or vegetation',other:'Other mask',
      insufficient_pixels:'Too few pixels',masked_pixels:'Masked pixels',incomplete_window:'Incomplete sample area'};
    for (const scene of items) {
      const p = document.createElement('p'), a = document.createElement('a');
      a.textContent = scene.observed_at.slice(11,19) + ' UTC ↗';
      a.title = scene.scene_id;
      if (/^https:\/\//.test(scene.source)) a.href = scene.source;
      a.target = '_blank';
      a.rel = 'noopener';
      const info = scene.status === 'usable' ? 'NDCI ' + signed(scene.ndci) + ' · ' + scene.valid_pixels + '/25 pixels' :
        scene.status === 'read_error' ? 'Could not read this scene' :
        (labels[scene.reason] || labels[scene.exclusion] || 'Filtered') +
        (scene.valid_pixels != null ? ' · ' + scene.valid_pixels + '/25 pixels' : '');
      p.append(a, ' · ', info);
      panel.append(p);
    }
  }

  function download(log) {
    const fields = ['reservoir_id','site_id','lat','lon','observed_at','available_at','scene_id','ndci',
                    'valid_pixels','total_pixels','area_m2','source'];
    if (log) fields.push('algorithm','status','reason','scl_classes');
    const data = log ? archive.scenes.filter(r => r.observed_at.startsWith(el('year').value)) : rows;
    const quote = value => '"' + String(value ?? '').replaceAll('"','""') + '"';
    const lake = !log && archive.lake_context;
    if (lake) fields.push('hydrolakes_id','area_ndci_median','area_coverage','area_cells','area_scenes','area_archive_date','point_minus_area');
    const csv = data.map(r => {
      const match = lake && sameDay(r);
      const extra = lake ? {hydrolakes_id:lake.lake_id, area_ndci_median:match?.ndci_median, area_coverage:match?.coverage,
        area_cells:match?.cells, area_scenes:match?.scenes.join('|'), area_archive_date:lake.as_of,
        point_minus_area:match ? (r.ndci-match.ndci_median).toFixed(6) : ''} : {};
      return fields.map(k => quote(archive.site[k] ?? r[k] ?? extra[k])).join(',');
    });
    const name = 'AlgaDoc-' + (log ? 'scenes-' : 'water-') + archive.site.site_id + (el('year').value ? '-' + el('year').value : '') + '.csv';
    saveCsv(name,[fields.join(','),...csv,''].join('\r\n'));
  }

  function saveCsv(name,contents) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([contents],{type:'text/csv;charset=utf-8'}));
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href),1000);
  }

  // Open the data sheet even while the globe is loading, or without WebGL.
  function route() {
    const path=location.hash.replace(/^(#satellite\/kinneret-tal-a)\/\d{4}-\d{2}-\d{2}$/,'$1');
    const preset = presets.find(p => path === '#satellite/' + p.id);
    if (preset) open(null,preset);
    else if (box?.open) box.close();
  }
  window.addEventListener('hashchange',route);
  document.addEventListener('DOMContentLoaded',route);
  return {open};
})();
