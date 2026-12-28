// AlgaDoc station A retrospective. No network, risk or monitoring state.
const mountKinneretStudy = (() => {
  const data = __STUDY_DATA__;
  let selected = data.rows.length - 1;
  let expanded = true;
  return (root, record) => {
    if (record.lake_id !== 1414 || record.replay || !root.querySelector('.ol-pair')) return;
    const panel = document.createElement('details');
    panel.id = 'kinneret-lab';
    panel.open = expanded;
    panel.addEventListener('toggle', () => { if (panel.isConnected) expanded = panel.open; });
    const snap=data.snapshot, station=snap.station, point=record.station_ndci;
    const aligned=record.issued===snap.issued && point?.issued===snap.issued &&
      point.site?.site_id==='kinneret-tal-a' && point.site.reservoir_id==='kinneret' &&
      Number(point.site.lat)===32.82058 && Number(point.site.lon)===35.58735 &&
      station && point.last===station.day && Number.isFinite(point.last_ndci) &&
      Math.abs(point.last_ndci-station.ndci)<0.000001;
    const windows=[14,30].map(h=>record.windows?.find(w=>w.lead===h));
    const comparable=windows.every(w=>w?.status==='ok' && (w.product||'Lakes_cci')==='Lakes_cci' &&
      [w.probability,w.rolling_baseline].every(v=>Number.isFinite(v)&&v>=0&&v<=1));
    const above=comparable && windows.every(w=>w.probability>w.rolling_baseline);
    const context=aligned && comparable ?
      (above && station.flag ? 'Review the station sample alongside the lake outlook' :
        station.flag ? 'Review the local optical change' : 'No joint optical and lake signal') :
      'Station comparison unavailable for this release';
    const signed=v=>(v>=0?'+':'')+v.toFixed(4);
    const outcome=data.results;
    panel.innerHTML = `
      <style>
      #outlook #kinneret-lab{border:1px solid var(--line);border-radius:12px;padding:0 18px;margin:20px 0;background:color-mix(in srgb,var(--leaf) 4%,transparent)}
      #outlook #kinneret-lab summary{color:var(--leaf);font-size:16px}
      #kinneret-lab .kl-fields{display:grid;gap:12px;grid-template-columns:repeat(3,minmax(0,1fr));margin:15px 0}
      #kinneret-lab .kl-fields span{display:block;font:500 clamp(22px,4vw,34px)/1.3 var(--ser);font-variant-numeric:tabular-nums}
      #kinneret-lab .kl-fields div{font-size:13px;color:var(--dim)}
      #kinneret-lab .kl-fields div:first-child span{color:var(--leaf)}
      #kinneret-lab select{font:inherit;max-width:100%;border:1px solid var(--line);background:var(--surface);color:var(--text);border-radius:6px;padding:7px 9px}
      #kinneret-lab label{display:flex;gap:8px;flex-wrap:wrap;align-items:center;justify-content:space-between;margin-top:15px}
      #outlook #kinneret-lab .kl-review{border-top:1px solid var(--line);margin:16px 0;padding-top:12px}
      #kinneret-lab .kl-bar{display:grid;grid-template-columns:minmax(90px,1fr) 2fr 65px;gap:10px;align-items:center;margin:7px 0;font-size:13px}
      #kinneret-lab .kl-bar i{display:block;height:7px;background:var(--dim);border-radius:5px}
      #kinneret-lab .kl-bar output{text-align:right;font-variant-numeric:tabular-nums}
      @media(max-width:540px){#outlook #kinneret-lab{padding-inline:12px}#kinneret-lab .kl-fields{gap:5px}#kinneret-lab .kl-fields div{font-size:12px}}
      </style>
      <summary>Station A · Experimental sampling review</summary>
      <h3 class="ol-key">${context}</h3>
      ${aligned ? `<p>Sentinel-2 · ${station.day} · 100 × 100 m<br>NDCI <b>${station.ndci.toFixed(4)}</b> · change <b>${signed(station.delta)}</b> vs the median of ${station.prior_days} prior observation days within 45 days.</p>
      <p>${comparable ? 'Lake chlorophyll outlook vs seasonal frequency · '+windows.map(w=>'+'+w.lead+'d '+(w.probability>=w.rolling_baseline?'+':'')+((w.probability-w.rolling_baseline)*100).toFixed(1)+' pp').join(' · ') : 'No comparable lake baseline.'}</p>
      <p>Seasonal screen for ${snap.target} · <b>${snap.season.flag?'flagged':'below threshold'}</b>. High samples in the same month of training years · ${snap.season.events} of ${snap.season.n}.</p>` : ''}
      <p>Demo only. The review prompt requires an NDCI rise of at least 0.05 for a local flag. Both lake outlooks must exceed their seasonal references for a joint flag. This combination has no verified accuracy. No current species or toxin estimate.</p>
      <div class="kl-review"><b>7-day historical screen · 2017–2020</b>
      <div class="kl-fields"><div>Detected<span>${outcome.hits} / ${outcome.events}</span></div><div>Missed<span>${outcome.misses}</span></div><div>False flags<span>${outcome.false_alerts}</span></div></div>
      <p>Month-based screen only. A high sample exceeds 0.0491 on the published biomass scale. This research threshold has no safety meaning.</p></div>
      <p><b>Station A · Kinneret · 2017–2020</b><br>Normalized biomass of <em>Microcystis flos-aquae</em> on a 0–1 scale. No current estimate. Lab records end in 2020.</p>
      <label>Forecast date (UTC)<select aria-label="Historical forecast date"></select></label>
      <div aria-live="polite"><p class="kl-target"></p><div class="kl-fields kl-predictions">
        <div>Predicted<span></span></div><div>Observed<span></span></div><div>Seasonal<span></span></div>
      </div></div>
      <p class="kl-verdict" aria-live="polite"></p>
      <p class="kl-optical"></p>
      <button type="button" class="ol-action kl-hit">First detected high</button>
      <button type="button" class="ol-action kl-peak">Largest missed peak</button>
      <p>The predicted value comes from the earlier regression. The seasonal screen is a separate decision rule.</p>
      <div class="kl-review"><b>Mean absolute error · ${data.rows.length} weeks</b>
      <p>Lower is better. The seasonal median had the smallest error.</p>
      <div class="kl-scores"></div></div>
      <p>The model uses weather and previous biomass. We assumed lab results arrived seven days after the sample day ended. Historical weather was reconstructed later. No toxin or intake assessment.</p>
      <small>IOLR / KLL · Tal et al. (2024) · <a href="https://doi.org/10.5281/zenodo.11207098" target="_blank" rel="noopener">Data source</a> · CC BY-SA 4.0 · ERA5 via Open-Meteo</small>`;
    const select = panel.querySelector('select');
    data.rows.forEach(([day],i) => select.add(new Option(day,String(i))));
    select.value = String(selected);
    function update(){
      selected = select.selectedIndex;
      const [,target,...values] = data.rows[selected];
      panel.querySelector('.kl-target').textContent = 'Target sample · '+target;
      const [flag,high,day,change]=data.flags[selected];
      panel.querySelector('.kl-verdict').textContent='Seasonal screen · '+(flag?(high?'High sample detected':'False flag'):(high?'High sample missed':'Correctly unflagged'));
      panel.querySelector('.kl-optical').textContent=day?'Retrospective Sentinel-2 · '+day+' · NDCI change '+signed(change)+' · assumed 48-hour delay. Actual receipt was in 2026.':'Insufficient optical history at this date.';
      panel.querySelectorAll('.kl-predictions span').forEach((span,i)=>span.textContent=values[i].toFixed(4));
    }
    select.onchange = update;
    panel.querySelector('.kl-hit').onclick=()=>{
      const idx=data.flags.findIndex(([flag,high])=>flag && high);
      if(idx>=0){select.selectedIndex=idx;update();}
    };
    panel.querySelector('.kl-peak').onclick = () => {
      select.selectedIndex = data.rows.reduce((best,row,i)=>row[3]>data.rows[best][3]?i:best,0);
      update();
    };
    update();
    const max = Math.max(...data.scores.map(pair=>pair[1]));
    for(const [label,value] of data.scores){
      const line = document.createElement('div');
      line.className='kl-bar';
      line.innerHTML='<span></span><div><i></i></div><output></output>';
      line.querySelector('span').textContent=label;
      line.querySelector('i').style.width=(100*value/max)+'%';
      if(label==='Weather + biomass')line.querySelector('i').style.background='var(--leaf)';
      line.querySelector('output').textContent=value.toFixed(5);
      panel.querySelector('.kl-scores').append(line);
    }
    root.querySelector('.ol-pair').after(panel);
  };
})();
