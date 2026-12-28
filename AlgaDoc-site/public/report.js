// A stand-alone field report. Only local font data and generated SVG are embedded.
(() => {
  'use strict';
  const esc = text => String(text ?? '').replace(/[&<>"']/g,
    c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const numeric = Number.isFinite;
  const time = value => value && Number.isFinite(Date.parse(value)) ? Date.parse(value) : NaN;
  const utc = value => numeric(time(value))
    ? new Date(value).toISOString().slice(0,16).replace('T',' ') + ' UTC' : 'Unavailable';
  const degrees = (n, pos, neg) => numeric(n)
    ? Math.abs(n).toFixed(5).replace(/0+$/,'').replace(/\.$/,'') + '°&nbsp;' + (n<0 ? neg : pos) : '—';
  const number = (n, places=1) => numeric(n) ? String(+n.toFixed(places)) : '—';
  function sourceLink(source, label) {
    try {
      const url = new URL(source);
      if (/^https?:$/.test(url.protocol) && !url.username && !url.password) {
        return `<a href="${esc(url.href)}" rel="noopener noreferrer">${esc(label || url.hostname)}</a>`;
      }
    } catch { /* A data provider may supply a label instead of a URL. */ }
    return esc(label || '—');
  }
  // Older browser snapshots predate English provider messages. Recover their
  // coverage from the saved records without changing names or operator notes.
  const legacy = text => /\p{Script=Cyrillic}/u.test(text);
  function waterNote(water, count) {
    const note = String(water?.limitation || '').trim();
    if (!legacy(note)) return esc(note
      .replace('NDCI covers a 100 × 100 m patch. It cannot confirm a bloom or the presence of toxins.', '')
      .replace('NDCI is the median for a 100 × 100 m area at this point. It cannot describe the entire lake or confirm a bloom.', '')
      .trim());
    const failed = note.match(/\((\d+), [^)]+\)/)?.[1];
    const notes = [];
    if (!count) notes.push(/\b45\b/.test(note)
      ? 'No usable samples in the last 45 days.' : 'No usable sample at the assessment time.');
    if (count === 1) notes.push('Only one observation is available.');
    if (failed) notes.push('Unreadable records · ' + failed);
    return notes.join(' ');
  }
  function weatherNote(weather, count) {
    const note = String(weather?.limitation || '').trim();
    if (!legacy(note)) return esc(note);
    if (!count) return 'No hourly forecast is available.';
    const notes = ['Model forecast. No station readings or water quality measurements.'];
    const coverage = note.match(/(\d+)\s+\p{Script=Cyrillic}+\s+(\d+)\s+\p{Script=Cyrillic}+/u);
    if (coverage) notes.push(coverage[1] + ' of ' + coverage[2] + ' forecast hours were available.');
    if (note.includes('Open-Meteo')) notes.push('Open-Meteo was unavailable.');
    return notes.join(' ');
  }
  function source(block) {
    const mode = block?.mode === 'archive' ? 'Archive' : block?.mode === 'live' ? 'Live at retrieval' : 'Snapshot';
    const provider = block?.source === 'Open-Meteo'
      ? sourceLink('https://open-meteo.com/', block.source) : esc(block?.source || 'Source unavailable');
    return `<p class="fine">${provider} · ${mode} · Retrieved ${utc(block.available_at)}${block.issued_at ? ' · Issued ' + utc(block.issued_at) : ''}</p>`;
  }

  function stationSection(mark) {
    if (!mark) return '';
    const details = mark.station || {};
    const role = details.role === 'intake' ? 'Water intake' :
      details.role === 'observation' ? 'Observation point' : '';
    const fields = [
      role,
      numeric(details.depth_m) && details.depth_m >= 0 ? 'Depth ' + details.depth_m + ' m' : '',
      numeric(details.filter_um) && details.filter_um > 0 ? 'Filter opening ' + details.filter_um + ' µm' : '',
      details.source_id ? 'Wind reference ID ' + esc(details.source_id) : ''
    ].filter(Boolean);
    if (!mark.name && !fields.length) return '';
    return '<section><h2>Saved point</h2><p><strong>' + esc(mark.name) + '</strong></p>' +
      '<p>' + fields.join(' · ') + '</p></section>';
  }

  function actionSection(actions) {
    if (!Array.isArray(actions)) return '';
    const entries = actions.filter(entry => entry?.action)
      .sort((a,b) => (time(b.at) || 0) - (time(a.at) || 0));
    if (!entries.length) return '';
    const items = entries.map(entry => {
      const context = [
        entry.status ? 'Status · ' + esc(entry.status) : '',
        entry.asOf ? 'Assessed ' + utc(entry.asOf) : ''
      ].filter(Boolean).join(' · ');
      return '<li><div class="line"><strong>' + esc(entry.action) + '</strong>' +
        '<span class="meta">' + utc(entry.at) + '</span></div>' +
        (entry.note ? '<p class="note">' + esc(entry.note) + '</p>' : '') +
        (context ? '<p class="fine">' + context + '</p>' : '') + '</li>';
    });
    return '<section class="log"><h2>Action log</h2><ol>' + items.join('') + '</ol></section>';
  }

  function waterSection(water) {
    const obs = [...(water?.observations || [])].sort((a,b) => (time(b.observed_at)||0)-(time(a.observed_at)||0));
    if (!obs.length) return `<p>${waterNote(water, 0) || 'No usable observation is available for this point.'}</p>${water ? source(water) : ''}`;
    const ndci = obs.every(o=>o.metric === 'ndci');
    const rows = obs.map(o => {
      const pixels = numeric(o.valid_pixels) ? o.valid_pixels + (numeric(o.total_pixels) ? ' / ' + o.total_pixels : '') : '—';
      const unit = o.unit && o.unit !== '1' ? ' ' + esc(o.unit) : '';
      const reading = (ndci ? '' : esc(o.metric) + ' ') + number(o.value,5) + unit;
      return `<tr><td data-key="Observed UTC">${utc(o.observed_at).replace(' UTC','')}</td><td data-key="${ndci ? 'NDCI' : 'Reading'}">${reading}</td>
        <td data-key="Valid pixels">${pixels}</td><td data-key="Scene">${sourceLink(o.source, o.scene_id)}</td></tr>`;
    }).join('');
    return `<table><thead><tr><th>Observed · UTC</th><th>${ndci ? 'NDCI' : 'Reading'}</th>
      <th>Valid pixels</th><th>Scene</th></tr></thead><tbody>${rows}</tbody></table>
      ${ndci ? '<p class="fine">NDCI is a unitless optical index. The median covers a 100 × 100 m patch at this point. It cannot describe the entire lake or confirm a bloom or toxins.</p>' : ''}
      ${source(water)}<p class="fine">${waterNote(water, obs.length)}</p>`;
  }

  const metrics = [
    ['air_temp_c','Air temperature','°C'], ['wind_m_s','Wind speed','m/s'],
    ['precip_mm','Hourly precipitation','mm'], ['shortwave_w_m2','Solar radiation','W/m²']
  ];
  function forecastPlot(rows, [key,label,unit]) {
    const times = rows.map(r=>time(r.for_time));
    const first = times[0], last = times.at(-1);
    const values = rows.map(r=>r[key]).filter(numeric);
    const low = Math.floor(Math.min(...values)), high = Math.max(low+1, Math.ceil(Math.max(...values)));
    const x = t => first===last ? 346 : 49 + 597*(t-first)/(last-first);
    const y = v => 99 - (v-low)*82/(high-low);
    let path='', dots='', connected=false;
    rows.forEach((r,i)=>{
      if (!numeric(r[key])) {connected=false; return;}
      const a = x(times[i]).toFixed(2), b = y(r[key]).toFixed(2);
      const command = connected && times[i]-times[i-1] <= 3600000 ? 'L' : 'M';
      path += command + a + ' ' + b;
      connected = true;
      dots += `<circle cx="${a}" cy="${b}" r="2.4"><title>${utc(r.for_time)} · ${number(r[key],2)} ${unit}</title></circle>`;
    });
    const guides = [high,(low+high)/2,low].map(v =>
      `<path d="M49 ${y(v)}H646" stroke="#c9d2c8"/><text x="39" y="${y(v)+4}" text-anchor="end">${v}</text>`).join('');
    const ticks = Math.min(5, rows.length, Math.floor((last-first)/3600000)+1);
    let labels='';
    for(let i=0;i<ticks;i++){
      const tick=times[Math.round(i*(times.length-1)/Math.max(1,ticks-1))];
      const date=new Date(tick).toISOString();
      labels += `<text class="${i && i<ticks-1 ? 'inner-tick' : 'edge-tick'}" x="${x(tick)}" y="121" text-anchor="${ticks===1?'middle':i===0?'start':i===ticks-1?'end':'middle'}">${date.slice(8,10)} / ${date.slice(11,16)}</text>`;
    }
    return `<figure><figcaption>${label} · ${unit}<span>Day / hour · UTC</span></figcaption>
      <svg role="img" aria-label="Hourly ${label.toLowerCase()} in ${unit}" viewBox="-10 -2 665 133">
      ${guides}<path d="${path}" fill="none" stroke="#186953" stroke-linejoin="round" stroke-width="2.4"/>
      <g fill="#186953">${dots}</g>${labels}</svg></figure>`;
  }
  function weatherSection(weather) {
    const rows = (weather?.forecast||[]).filter(r=>numeric(time(r.for_time))).sort((a,b)=>time(a.for_time)-time(b.for_time));
    const chart = metrics.find(([key])=>rows.some(r=>numeric(r[key])));
    if (!chart) return `<p>${weatherNote(weather, 0) || 'No hourly forecast is available.'}</p>${weather ? source(weather) : ''}`;
    const stats = metrics.map(([key,label,unit])=>{
      const vals=rows.map(r=>r[key]).filter(numeric);
      const a=number(Math.min(...vals),2), b=number(Math.max(...vals),2);
      const range = a===b ? a : a + (a.startsWith('-') ? ' to ' : '–') + b;
      return `<div><dt>${label}</dt><dd>${range} <small>${unit}</small></dd></div>`;
    }).join('');
    const missing = metrics.some(([key])=>rows.some(r=>!numeric(r[key]))) ||
      rows.some((r,i)=>i && time(r.for_time)-time(rows[i-1].for_time)>3600000);
    return `<p class="period">${utc(rows[0].for_time)} — ${utc(rows.at(-1).for_time)}</p>
      ${forecastPlot(rows, chart)}<dl>${stats}</dl>
      <p class="fine">Ranges cover available hourly values.${missing ? ' The forecast is incomplete. Dashes indicate missing data.' : ''} ${weatherNote(weather, rows.length)}</p>
      ${source(weather)}`;
  }

  // Copy packaged font faces together with their original licenses. The loose-file
  // development build falls back to system fonts, without linking to local paths.
  function fonts() {
    const style = Array.from(document.head.querySelectorAll('style')).find(el=>
      el.textContent.includes('data:font/woff2;base64,') && el.textContent.includes('Newsreader'));
    const license=style?.nextSibling?.nextSibling;
    if (license?.nodeType!==8 || !license.data.includes('SIL OPEN FONT LICENSE')) return '';
    return '<style>'+style.textContent+'</style><!--'+license.data+'-->';
  }

  function lakeProfile(lakeId) {
    const profiles=window.atlasFiles?.['assets/lakes.json'];
    const records=window.atlasFiles?.['assets/depths.json'];
    const key=Object.keys(records || {}).find(id=>String(records[id].Hylak_id)===String(lakeId));
    const shape=profiles?.[key];
    if (!shape || !numeric(shape.w) || !numeric(shape.h)) return '';
    return `<svg class="profile" aria-label="Lake outline from Natural Earth" viewBox="0 0 ${shape.w} ${shape.h}"><path d="${esc(shape.d)}"/></svg>`;
  }

  const css=`
  *{box-sizing:border-box}html{background:#e7e5da;color:#113c31}
  body{margin:0;font:15px/1.42 'DM Sans',Arial,sans-serif;overflow-wrap:anywhere}
  main,nav{width:min(100%,860px);margin:auto}nav{text-align:right;padding:18px 0}
  button{background:#113c31;color:#faf8ef;border:0;padding:12px 20px;font:inherit;cursor:pointer}
  main{background:#fbfaf4;padding:46px 58px;margin-bottom:40px}
  a{color:inherit;text-underline-offset:2px}h1,h2,p,figure,dl,dd{margin:0}p:empty{display:none}
  h1,h2,.logo,dd{font:400 35px/1 'Newsreader',Georgia,serif;letter-spacing:-.04em}
  .logo{font-weight:500;font-size:38px;letter-spacing:-.056em}
  .line,header,figcaption,footer{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
  header{border-bottom:1.5px solid;padding-bottom:14px}.meta,th,dt,figcaption,footer,.period{font:11px/1.45 'IBM Plex Mono',monospace;letter-spacing:.035em;text-transform:uppercase}
  h1{font-size:clamp(44px,7vw,72px);margin:0 0 5px -.035em}.place{padding:26px 0 21px}
  .place p{font:13px/1.65 'IBM Plex Mono',monospace}
  svg.profile{float:right;width:86px;height:78px;margin:0 0 10px 16px;fill:#245346}
  .decision{border:1px solid #c7cec2;border-left:5px solid var(--tone);padding:16px 20px;background:#f4f2e7}
  .decision b{font-size:18px}.decision p{margin-top:6px}.decision small{display:block;margin-top:6px;font-size:13px;color:#5d3814}
  section{margin-top:24px;border-top:1px solid;padding-top:15px}h2{font-size:31px;font-style:italic;margin-bottom:10px;break-after:avoid}
  table{width:100%;border-collapse:collapse;text-align:left;table-layout:fixed;font-size:14px;font-variant-numeric:tabular-nums}
  th,td{border-bottom:1px solid #c7cec2;padding:7px 4px 7px 0}
  th:first-child{width:26%}th:nth-child(2){width:15%}th:nth-child(3){width:16%}
  td:last-child{font:11px/1.35 'IBM Plex Mono',monospace}
  .fine{font-size:12.5px;color:#435b53;margin-top:7px}
  .log ol{list-style:none;margin:0;padding:0}.log li{break-inside:avoid;padding:9px 0}
  .log li+li{border-top:1px solid #c7cec2}.log .note{margin-top:5px;white-space:pre-wrap}
  figure{margin:15px 0 10px}
  svg{display:block;width:100%;font:11px 'IBM Plex Mono',monospace;fill:#38594d}
  dl{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
  dl div{border-top:1px solid #becac1;padding-top:9px}dt{letter-spacing:0;font-size:10px}
  dd{font-size:24px;margin:6px 0}dd small{font:13px 'DM Sans',Arial,sans-serif}
  footer{margin-top:21px;padding-top:12px;border-top:1px solid}footer span:first-child{text-transform:none}
  tr,.place,.decision,figure,dl,footer{break-inside:avoid}
  @media screen and (max-width:740px){
    nav{padding:10px 16px}main{padding:26px 18px}dl{grid-template-columns:1fr 1fr}
    .decision{padding:13px}table{font-size:13px}figure svg{font-size:15px}
    td:last-child{font-size:10px}th{font-size:10px}header .meta{width:100%}
  }
  @media screen and (max-width:520px){
    svg.profile{width:46px;height:45px;margin-left:8px}figure svg{font-size:20px}.inner-tick{display:none}
    table,tbody,tr,td{display:block;width:100%}thead{display:none}tr{padding:7px 0;border-bottom:1px solid #c7cec2}
    td{border:none;padding:3px 0;display:grid;grid-template-columns:110px 1fr}td:before{content:attr(data-key);font:11px 'IBM Plex Mono',monospace;color:#51695e}
  }
  @page{size:A4;margin:14mm 15mm}
  @media print{
    html,main{background:white}main{margin:0;padding:0}nav{display:none}
    body{font-size:10.5pt;print-color-adjust:exact;-webkit-print-color-adjust:exact}
    .place{padding:20px 0 15px}h1{font-size:42pt}.decision{padding:12px 16px}
    section{margin-top:16px;padding-top:10px}.weather{break-inside:avoid}
    figure{margin:8px 0}th,td{padding:5px 4px 5px 0}
    .fine{font-size:9pt}footer{margin-top:14px}p{orphans:2;widows:2}
  }`;

  window.exportLakeReport = function exportLakeReport({
    name, country, lat, lon, lakeId, weather, water, assessment, simulation, depth, volumeSource, station, actions
  }) {
    const now = new Date().toISOString(), title=String(name || 'Selected point');
    const statuses = new Map([
      ['routine',['Routine','#377657']], ['watch',['Watch','#bc7620']],
      ['priority',['Priority','#af392b']], ['unknown',[simulation||assessment.live?'Unknown':'Unassessed','#74817e']]
    ]);
    const [status,tone]=statuses.get(assessment.status)||statuses.get('unknown');
    const depthLabel = volumeSource===3 ? 'Estimated mean depth' : 'Mean depth';
    const place = ['HydroLAKES','Natural Earth','Terrain only'].includes(country) ? '' : esc(country);
    const geography = [place, degrees(lat,'N','S'), degrees(lon,'E','W')].filter(Boolean).join(' / ');
    const reference = [
      lakeId != null ? (/^\d+$/.test(lakeId) ? 'ID ' : 'Site ') + esc(lakeId) : '',
      numeric(depth) && depth>0 ? depthLabel+' '+number(depth)+' m' : ''
    ].filter(Boolean).join(' · ');
    const contents = `<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>AlgaDoc · ${esc(title)} · ${now.slice(0,10)}</title>
    ${fonts()}<style>${css}</style></head><body>
    <nav><button onclick="window.print()">Print / Save as PDF</button></nav>
    <main>
    <header><span class="logo">AlgaDoc</span><span class="meta">Field Atlas &nbsp; / &nbsp; Lake report</span></header>
    <div class="place">${lakeProfile(lakeId)}<h1>${esc(title)}</h1><p>${geography}</p>
    ${reference?`<p class="fine">${numeric(depth) || /^\d+$/.test(lakeId) ? sourceLink('https://www.hydrosheds.org/products/hydrolakes', 'HydroLAKES')+' · ':''}${reference}</p>`:''}</div>
    <div class="decision" style="--tone:${tone}">
      <div class="line"><b>${simulation ? 'Simulation · ' : ''}${status}</b>
      <span class="meta">${assessment.asOf?'Assessed '+utc(assessment.asOf):'Assessment time unavailable'}</span></div>
      <p>${esc(assessment.reasons?.join(' ') || assessment.reason)}</p>${assessment.action ? `<p><strong>Next step</strong> &nbsp; ${esc(assessment.action)}</p>` : ''}
      ${assessment.quality ? '<p class="fine">Data quality · '+esc(assessment.quality.level)+' · '+esc(assessment.quality.water_observations)+' usable images · '+number(assessment.quality.weather_coverage, 0)+'% weather coverage</p>' : ''}
      ${assessment.limitation ? '<p class="fine">'+esc(assessment.limitation)+'</p>' : ''}
      ${assessment.recheckAt ? '<small>Next check '+utc(assessment.recheckAt)+'</small>' : ''}
      ${assessment.validUntil ? '<small>Model assessment valid until '+utc(assessment.validUntil)+'</small>' : ''}
      ${simulation ? '<small>This is a training scenario. The observations and forecast below are independent of the simulated status.</small>' : ''}
    </div>
    ${stationSection(station)}
    <section><h2>Water observations</h2>${waterSection(water)}</section>
    <section class="weather"><h2>Weather forecast</h2>${weatherSection(weather)}</section>
    ${actionSection(actions)}
    <footer><span>AlgaDoc &nbsp; / &nbsp; Field Atlas</span><span>Exported ${utc(now)}</span></footer>
    </main></body></html>`;
    const url = URL.createObjectURL(new Blob([contents], {type:'text/html;charset=utf-8'}));
    const link = document.createElement('a');
    link.href=url;
    const slug=title.replace(/[^\p{L}\p{N}]+/gu,'-').replace(/^-|-$/g,'').slice(0,64);
    link.download='AlgaDoc-'+(slug||'point')+'-'+now.slice(0,10)+(simulation?'-simulation':'')+'.html';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  };
})();
