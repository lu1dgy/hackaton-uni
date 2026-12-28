'use strict';
// The IOLR time series has its own sample location. It never writes into
// the selected lake, live forecast or risk calculation.
window.weatherHistory = (() => {
  const file = 'assets/AlgaDoc-weather-history.json';
  const metrics = ['Air temperature', 'Wind speed', 'Precipitation', 'Solar radiation'];
  const units = ['°C', 'm/s', 'mm', 'W/m²'];
  const label = (iso, withYear = true) => new Date(iso + 'T00:00:00Z').toLocaleDateString('en-GB', {
    day: 'numeric', month: 'short', year: withYear ? 'numeric' : undefined, timeZone: 'UTC'
  });
  const format = (n, sign = false) => {
    if (!Number.isFinite(n)) return '—';
    if (n === 0) return '0';
    const abs = Math.abs(n);
    const number = abs < 0.01 ? abs.toPrecision(1) : abs.toFixed(abs < 100 ? 2 : 1);
    return (n < 0 ? '−' : sign ? '+' : '') + number;
  };
  const compass = deg => ['N','NE','E','SE','S','SW','W','NW'][Math.round(deg / 45) % 8];
  let dialog, archive, dates, selected, period = 1, metric = 0;
  const el = id => dialog.querySelector('#wh-' + id);

  function create() {
    dialog = document.createElement('dialog');
    dialog.id = 'weather-history';
    dialog.setAttribute('aria-labelledby', 'wh-title');
    dialog.innerHTML = `
      <div class="wh-top">
        <span>Lake Kinneret · ERA5 reanalysis</span>
        <button id="wh-close" aria-label="Close weather archive" autofocus><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M5 19 19 5"/></svg></button>
      </div>
      <h3 id="wh-title">Weather archive</h3>
      <p id="wh-state" role="status">Loading the archive…</p>
      <div id="wh-body" hidden>
        <p class="wh-site"><strong>Station A (Tal et al.)</strong> <span>32.82058° N · 35.58735° E</span></p>
        <div class="wh-tools">
          <div class="wh-dates">
            <button id="wh-earlier" aria-label="Previous date"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5 8 12l7 7"/></svg></button>
            <select id="wh-day" aria-label="Weekly archive date"></select>
            <select id="wh-year" aria-label="Archive year"></select>
            <button id="wh-later" aria-label="Next date"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>
          </div>
          <div id="wh-windows" role="group" aria-label="Hours before selected date">
            <button value="0">24 h</button><button value="1">72 h</button><button value="2">168 h</button>
          </div>
        </div>
        <div id="wh-range"></div>
        <div class="wh-legend">
          <select id="wh-metric" aria-label="Chart metric"></select>
          <span id="wh-reference">Prior median</span>
        </div>
        <div class="wh-chart">
          <div id="wh-axis" aria-hidden="true"></div>
          <div class="wh-trace">
            <svg id="wh-plot" viewBox="0 0 600 108" preserveAspectRatio="none" aria-hidden="true"></svg>
            <input type="range" min="0" id="wh-scrub" aria-label="Browse weekly dates">
          </div>
        </div>
        <div class="wh-ticks" aria-hidden="true"><span>Jan</span><span>Apr</span><span>Jul</span><span>Oct</span><span>Dec</span></div>
        <div aria-live="polite" aria-atomic="true">
          <table>
            <thead><tr><th scope="col">Weather</th><th id="wh-date" scope="col"></th><th scope="col">Median</th><th scope="col">Change</th></tr></thead>
            <tbody id="wh-values"></tbody>
          </table>
          <p id="wh-coverage"></p>
          <p id="wh-note"></p>
        </div>
        <details>
          <summary>Station, method &amp; sources</summary>
          <p>This series uses station A from <a href="https://doi.org/10.1002/ece3.11475" target="_blank" rel="noopener">Tal et al.</a> in Lake Kinneret, separate from the live map point. ERA5 estimates weather on the nearest model grid cell at <span id="wh-cell"></span>.</p>
          <p id="wh-provenance"></p>
          <p>Each window ends just before 00:00 UTC on the selected date. Precipitation is a total. Air temperature, wind speed and shortwave radiation are means. Wind direction is the speed-weighted direction the wind came from.</p>
          <p>For each earlier year, we take the median of all daily windows ending in the same month. Only complete months count. The reference is the median across those years. A dash marks an unavailable value.</p>
          <p>ECMWF ERA5 via <a href="https://open-meteo.com/en/docs/historical-weather-api" target="_blank" rel="noopener">Open-Meteo</a> (<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a>). Dates from <a href="https://doi.org/10.5281/zenodo.11207098" target="_blank" rel="noopener">IOLR, Kinneret Limnological Laboratory</a> (2024). AlgaDoc adaptation under <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener">CC BY-SA 4.0</a>.</p>
        </details>
      </div>`;
    document.body.append(dialog);
    el('close').onclick = () => dialog.close();
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const b = dialog.getBoundingClientRect();
      if (event.clientX < b.left || event.clientX > b.right || event.clientY < b.top || event.clientY > b.bottom)
        dialog.close();
    });
    el('earlier').onclick = () => show(dates[dates.indexOf(selected) - 1]);
    el('later').onclick = () => show(dates[dates.indexOf(selected) + 1]);
    el('day').onchange = e => show(e.target.value);
    el('year').onchange = e => {
      const target = Date.parse(e.target.value + selected.slice(4));
      const distance = day => Math.abs(Date.parse(day) - target);
      show(dates.filter(day => day.startsWith(e.target.value)).reduce((a,b) => distance(a) <= distance(b) ? a : b));
    };
    el('scrub').oninput = e => show(el('day').options[e.target.value].value);
    el('metric').onchange = e => { metric = +e.target.value; show(selected); };
    metrics.forEach((name,i) => el('metric').add(new Option(name + ' · ' + units[i], i)));
    for (const button of el('windows').children) button.onclick = () => {
      period = +button.value;
      show(selected);
    };
  }

  function plot(yearDates) {
    const values = yearDates.map(day => archive.rows[day][period][metric]);
    const reference = yearDates.map(day => archive.references[day.slice(0,7)][period][4+metric]);
    const all = values.concat(reference).filter(Number.isFinite);
    const low = all.length ? Math.floor(Math.min(...all)) : 0;
    const high = all.length ? Math.max(low + 1, Math.ceil(Math.max(...all))) : 1;
    const x = i => (6 + 588 * i / Math.max(1, values.length - 1)).toFixed(2);
    const y = v => (100 - 92 * (v - low) / (high - low)).toFixed(2);
    const path = (series, step = false) => series.map((v,i) => {
      if (!Number.isFinite(v)) return '';
      if (!Number.isFinite(series[i-1])) return 'M' + x(i) + ' ' + y(v);
      return step ? 'H' + x(i) + 'V' + y(v) : 'L' + x(i) + ' ' + y(v);
    }).join(' ');
    const cursor = yearDates.indexOf(selected);
    el('reference').hidden = !reference.some(Number.isFinite);
    el('axis').innerHTML = '<span>' + high + '</span><span>' + low + '</span>';
    el('plot').innerHTML = `
      <path class="wh-grid" d="M6 8H594M6 54H594M6 100H594"/>
      <path class="wh-ref" d="${path(reference,true)}"/>
      <path class="wh-line" d="${path(values)}"/>
      <path class="wh-guide" d="M${x(cursor)} 0V108"/>
      ${Number.isFinite(values[cursor]) ? `<circle cx="${x(cursor)}" cy="${y(values[cursor])}" r="5"/>` : ''}`;
    el('scrub').max = yearDates.length - 1;
    el('scrub').value = cursor;
    el('scrub').setAttribute('aria-valuetext', label(selected) + ', ' + metrics[metric] + ' ' +
      (Number.isFinite(values[cursor]) ? format(values[cursor]) + ' ' + units[metric] : 'unavailable'));
  }

  function show(day) {
    if (!day || !archive.rows[day]) return;
    const year = day.slice(0,4);
    const yearDates = dates.filter(d => d.startsWith(year));
    if (!selected || selected.slice(0,4) !== year) {
      el('day').replaceChildren(...yearDates.map(d => new Option(label(d,false), d)));
    }
    selected = day;
    el('day').value = day;
    el('year').value = year;
    el('earlier').disabled = day === dates[0];
    el('later').disabled = day === dates[dates.length-1];
    for (const button of el('windows').children)
      button.setAttribute('aria-pressed', String(+button.value === period));

    const hours = archive.windows[period];
    const row = archive.rows[day][period];
    const ref = archive.references[day.slice(0,7)][period];
    const counts = ref.slice(0,4);
    const start = new Date(Date.parse(day) - hours * 3600000).toISOString().slice(0,10);
    el('range').textContent = label(start) + ' – ' + label(day) + ' · 00:00 UTC';
    el('date').textContent = hours + ' h';
    el('values').innerHTML = metrics.map((name,i) => `<tr>
      <th scope="row">${name} <small>${units[i]}</small></th>
      <td>${format(row[i])}</td><td>${format(ref[i+4])}</td>
      <td>${format(row[i+5],true)}</td></tr>`).join('');
    const gap = archive.gaps[day + '/' + hours];
    const wind = Number.isFinite(row[4]) ? 'Wind from ' + compass(row[4]) + ' · ' + (Math.round(row[4]) % 360) + '°'
      : gap?.[1] === 'undefined_or_missing' ? 'Wind direction undefined' : 'Wind direction missing';
    const missing = gap ? gap[0].flatMap((count,i) => count < hours ? [(metrics[i] || 'Wind direction') + ' ' + count + '/' + hours + ' h'] : []) : [];
    const coverage = missing.length ? 'Partial coverage · ' + missing.join(', ') : hours + '/' + hours + ' hours complete';
    el('coverage').textContent = wind + '   ·   ' + coverage;
    const years = counts.every(n => n === counts[0]) ? String(counts[0]) : Math.min(...counts) + '–' + Math.max(...counts);
    const month = new Date(day).toLocaleString('en-GB', {month:'long', timeZone:'UTC'});
    el('note').textContent = years === '0' ? 'No earlier years are available for comparison.' :
      'Change from the ' + month + ' median across ' + years + ' earlier ' + (years === '1' ? 'year.' : 'years.');
    plot(yearDates);
  }

  async function open() {
    if (!dialog) create();
    if (!dialog.open) dialog.showModal();
    if (archive) return;
    el('state').textContent = 'Loading the archive…';
    try {
      let data = window.atlasFiles?.[file];
      if (!data) {
        const response = await fetch(file);
        if (!response.ok) throw new Error('Weather archive unavailable');
        data = await response.json();
      }
      if (data.site.site_id !== 'kinneret-tal-a' || data.site.lat !== 32.82058 || data.site.lon !== 35.58735 ||
          data.kind !== 'ERA5 reanalysis' || data.windows.join() !== '24,72,168') throw new Error('Unexpected archive');
      dates = Object.keys(data.rows).sort();
      if (!dates.length) throw new Error('Empty archive');
      archive = data;
      const years = [...new Set(dates.map(d => d.slice(0,4)))];
      el('year').replaceChildren(...years.map(y => new Option(y,y)));
      el('cell').textContent = data.cell[0] + '° N, ' + data.cell[1] + '° E';
      el('provenance').textContent = dates.length.toLocaleString('en-US') + ' weekly dates from ' +
        label(dates[0]) + ' to ' + label(dates.at(-1)) + '. Reanalysis retrieved on ' +
        label(data.retrieved.slice(0,10)) + '. These estimates describe past weather only.';
      show(dates.at(-1));
      el('state').hidden = true;
      el('body').hidden = false;
    } catch {
      archive = null;
      el('state').hidden = false;
      el('state').textContent = 'The Station A archive is unavailable. Close and reopen to retry.';
    }
  }
  return {open};
})();
