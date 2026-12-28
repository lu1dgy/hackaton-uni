// AlgaDoc · travel of a parcel of river water. No inference of downstream carbon or bloom probability.
'use strict';
(() => {
  const DAY = 86400000;
  const empty = {days_min:null, days_max:null, arrival_start:null, arrival_end:null, week_1:null, week_2:null};
  const text = value => typeof value === 'string' ? value.trim() : '';
  const missing = value => value == null || value === '';
  function day(value, label, allowYear = false) {
    if (missing(value)) return null;
    // An archive with only a publication year is available after the entire year.
    if (allowYear && typeof value === 'string' && /^\d{4}$/.test(value)) value += '-12-31';
    const time = Date.parse(value + 'T00:00:00Z');
    if (typeof value !== 'string' || !Number.isFinite(time) || new Date(time).toISOString().slice(0,10) !== value)
      throw new RangeError('Use a valid UTC date (YYYY-MM-DD) for ' + label + '.');
    return time / DAY;
  }
  function date(number) {
    const when = new Date(number * DAY);
    if (!Number.isFinite(when.getTime()) || when.getUTCFullYear() > 9999)
      throw new RangeError('Travel time is outside the date range. Check lengths and speeds.');
    return when.toISOString().slice(0,10);
  }
  function number(value, label) {
    if (missing(value)) return null;
    if (!Number.isFinite(value) || value < 0) throw new RangeError('Check ' + label + '. Use a finite, non-negative number.');
    return value;
  }
  function windowAt(fast, slow, observed, issued) {
    // Snap only floating point noise at whole days. The hour of sampling is unknown.
    const days_min = Number(fast.toPrecision(14)), days_max = Number(slow.toPrecision(14));
    if (observed == null || issued == null) return {...empty, days_min, days_max};
    const start = observed + Math.floor(days_min), end = observed + Math.ceil(days_max);
    return {days_min, days_max, arrival_start:date(start), arrival_end:date(end),
      week_1:start <= issued + 7 && end >= issued + 1, week_2:start <= issued + 14 && end >= issued + 8};
  }

  // Traverse a connected downstream path. A partial route must never yield a date at the destination.
  function travel(reaches, observed = null, issued = null) {
    const gaps = [], stops = [], visited = new Set();
    let fast = 0, slow = 0, distance = 0, arrival = empty;
    if (!Array.isArray(reaches) || !reaches.length) gaps.push('No downstream river route supplied.');
    for (const [index,r] of (Array.isArray(reaches) ? reaches : []).entries()) {
      const label = 'Reach ' + (index + 1);
      const from = text(r?.from), to = text(r?.to), source = text(r?.source);
      const stamp = day(r?.date, label + ' hydraulics', true);
      const km = number(r?.km, label + ' length in km');
      const min_ms = number(r?.min_ms, label + ' minimum speed in m/s');
      const max_ms = number(r?.max_ms, label + ' maximum speed in m/s');
      if (issued != null && stamp != null && stamp > issued) throw new RangeError(label + ' data postdate the issue.');
      if (min_ms != null && max_ms != null && min_ms > max_ms) throw new RangeError(label + ' speeds are reversed.');
      if (!from || !to || (index && from !== stops[index-1].to)) gaps.push(label + ' needs a connected downstream path.');
      if (from === to || visited.has(to)) gaps.push(label + ' returns to a previous point.');
      if (r?.kind !== 'river') gaps.push(label + ' needs a confirmed river segment. Stop at barriers, deltas and tidal waters.');
      if (!km || !min_ms || !max_ms) gaps.push(label + ' needs channel length and positive downstream speeds.');
      if (!source || stamp == null) gaps.push(label + ' needs a dated hydraulic source.');
      if (gaps.length) break;
      visited.add(from);
      distance += km;
      fast += km * 1000 / max_ms / 86400;
      slow += km * 1000 / min_ms / 86400;
      if (!Number.isFinite(slow) || fast <= 0) throw new RangeError('Check lengths and speeds.');
      arrival = windowAt(fast, slow, observed, issued);
      stops.push({from, to, kind:r.kind, source, date:r.date, km, min_ms, max_ms, ...arrival});
    }
    return {status:gaps.length ? 'unavailable' : 'scenario', gaps, stops,
      km:gaps.length ? null : distance, ...(gaps.length ? empty : arrival)};
  }

  function forecast(input) {
    const issued = day(input?.as_of, 'issue'), observed = day(input?.observed, 'sample');
    if (issued != null && observed != null && observed > issued) throw new RangeError('The sample postdates the issue.');
    const indicator = text(input?.indicator), source = text(input?.source);
    const mg_l = number(input?.mg_l, 'organic carbon');
    const baseline_mg_l = number(input?.baseline_mg_l, 'local baseline');
    const flow_m3s = number(input?.flow_m3s, 'paired discharge');
    const gaps = [], warnings = [];
    if (issued == null || observed == null || !source) gaps.push('Supply the issue date, sample date and sample source.');
    if (!['DOC','TOC','POC'].includes(indicator) || mg_l == null) gaps.push('Supply DOC, TOC or POC in mg C/L.');
    const excess_mg_l = gaps.length || baseline_mg_l == null ? null : Math.max(0, mg_l - baseline_mg_l);
    // mg/L × m³/s = g/s. The equivalent daily rate applies only at the source.
    const excess_kg_day = excess_mg_l == null || flow_m3s == null ? null : excess_mg_l * flow_m3s * 86.4;
    if (excess_kg_day != null && !Number.isFinite(excess_kg_day)) throw new RangeError('Check carbon and discharge units.');
    if (flow_m3s === 0) gaps.push('No downstream flow at the source.');
    if (baseline_mg_l == null) warnings.push('No local baseline. An excess is unconfirmed.');
    if (excess_mg_l === 0) warnings.push('No excess over the local baseline. The dates track water only.');
    if (indicator === 'TOC' || indicator === 'POC') warnings.push('Particles may settle or be resuspended. Dates track water only.');
    const route = travel(input?.reaches, observed, issued);
    if (route.stops.some(s => s.date.length === 4)) warnings.push('Historical hydraulics. Verify present flow and connectivity.');
    else if (route.stops.some(s => s.date !== input.observed)) warnings.push('Flow and sample dates differ. Check that the speeds apply throughout the journey.');
    const sample = {as_of:input?.as_of ?? null, observed:input?.observed ?? null, source, indicator,
      mg_l, baseline_mg_l, flow_m3s, excess_mg_l, excess_kg_day, warnings};
    if (gaps.length) return {...sample, ...empty, status:'unavailable', km:null, gaps:[...gaps, ...route.gaps], stops:[]};
    return {...sample, ...route};
  }

  // HydroRIVERS v1.0. Each ID represents a whole reach. Include both requested reaches.
  // Only the local hydraulic join supplies speeds. DIS_AV_CMS is a long-term discharge.
  function hydroRoute(rows, startId, endId) {
    const id = value => {
      if (!/^[1-9]\d{7}$/.test(String(value))) throw new RangeError('Use an eight-digit HydroRIVERS reach ID.');
      return String(value);
    };
    const network = new Map(), seen = new Set(), reaches = [];
    for (const row of rows) {
      const code = id(row.HYRIV_ID);
      if (network.has(code)) throw new RangeError('Ambiguous HydroRIVERS reach ID.');
      network.set(code, row);
    }
    let code = id(startId);
    const end = id(endId);
    while (true) {
      if (seen.has(code)) throw new RangeError('Cycle in the HydroRIVERS route.');
      seen.add(code);
      const row = network.get(code);
      if (!row || (code !== end && String(row.NEXT_DOWN) === '0'))
        throw new RangeError('No complete downstream connection to the target.');
      const {LENGTH_KM, kind, min_ms, max_ms, source, date} = row;
      const next = code === end ? code + ' outlet' : id(row.NEXT_DOWN);
      reaches.push({from:code, to:next, km:LENGTH_KM, kind, min_ms, max_ms, date,
        source:text(source) ? 'HydroRIVERS v1 · ' + text(source) : null});
      if (code === end) return reaches;
      code = next;
    }
  }

  // Reference hydraulics only. Years are publication years. There are no sample events here.
  const examples = [
    {name:'Nile · Elrayramoun', url:'https://feng.stafpu.bu.edu.eg/Civil%20Engineering/3672/publications/Gamal%20Helmy%20Mohamed%20Elsaeed_The%20impact%20of%20manmade%20interventions.pdf#page=2',
      note:'Local mean speeds along 8.6 km at one historical discharge. Applies only to this reach.',
      reaches:[{from:'Nile km 634.0', to:'Nile km 642.6', kind:'river', km:8.6, min_ms:0.25, max_ms:0.63,
        date:'2009', source:'Samuel et al. (2009), p. 1089 · Elrayramoun'}]},
    {name:'Ohio · Pittsburgh to Cincinnati', url:'https://pubs.usgs.gov/circ/1961/0439/report.pdf#page=12',
      note:'Historical mean speeds for two flow scenarios at Cincinnati (80,000 and 250,000 ft³/s). Channel controls may have changed.',
      reaches:[
        ['Pittsburgh','Bellaire',96.4,1.85,3.85],
        ['Bellaire','Parkersburg',88,2.85,5.10],
        ['Parkersburg','Huntington',127.2,2.40,4.80],
        ['Huntington','Cincinnati',158.9,2.70,4.40]
      ].map(([from,to,miles,low,high]) => ({from,to,kind:'river',km:miles*1.609344,
        min_ms:low*0.3048,max_ms:high*0.3048,date:'1961',source:'USGS Circular 439 (1961), table 4'}))}
  ];
  // Describe sampled days before/during/after travel. Use one satellite product
  // and screen dates as in updated.olci_comparison. These are never model features.
  function followUp(event,lake,card,archive) {
    const product='Sentinel-3 OLCI CHL_NN';
    const snapshot=archive?.product===product&&archive.issued<=event.as_of?archive:null;
    const recent=card.issued<=event.as_of?card.water_since_2023?.olci?.tail:null;
    const first=day(event.arrival_start),last=day(event.arrival_end);
    const cutoff=day(event.as_of)-3;
    const rows=new Map();
    for(const row of [...(snapshot?.lakes?.[lake]||[]),...(recent||[])]){
      const [d,n,total,x]=row;
      const t=day(d,'satellite observation');
      if(t==null||t<first-7||t>last+14||t>cutoff)continue;
      if(!Number.isInteger(n)||!Number.isInteger(total)||n<Math.max(3,.25*total)||n>total||
          !Number.isFinite(x)||x<.01||x>300)continue;
      if(!rows.has(t)||rows.get(t).valid<n)rows.set(t,{date:d,valid:n,total,mean_mg_m3:x});
    }
    const dates=[...rows.keys()].sort((a,b)=>a-b);
    const sameGridSize=new Set([...rows.values()].map(row=>row.total)).size<=1;
    function interval(a,b){
      const samples=dates.filter(t=>t>=a&&t<=b).map(t=>rows.get(t));
      const values=samples.map(s=>s.mean_mg_m3).sort((a,b)=>a-b),n=samples.length;
      const median=n>=2&&sameGridSize?(values[Math.floor((n-1)/2)]+values[Math.floor(n/2)])/2:null;
      return {start:date(a),end:date(b),days:b-a+1,n,samples,median_mg_m3:median,window_elapsed:b<=cutoff};
    }
    const before=interval(first-7,first-1),during=interval(first,last);
    const after=[interval(last+1,last+7),interval(last+8,last+14)];
    for(const part of after){
      part.change_mg_m3=part.median_mg_m3!=null&&before.median_mg_m3!=null
        ?part.median_mg_m3-before.median_mg_m3:null;
    }
    return {lake_id:lake,product,scope:'Lake surface · available days only',snapshot:snapshot?.issued||null,
      eligible_through:date(cutoff),same_grid_size:sameGridSize,matched_pixels:false,before,during,after};
  }

  // Align only a verified inlet with a forecast for its receiving lake.
  // The day count is a calendar intersection, not a probability or residence time.
  function outlook(input,card,archive) {
    const result=forecast(input);
    const verified=Number.isInteger(input.inlet_lake_id)&&input.inlet_lake_id>0&&
      input.inlet_lake_id===card?.lake_id&&card.issued<=input.as_of&&!card.replay;
    const ok=result.status==='scenario',weeks=[];
    if(verified&&ok&&card.issued===input.as_of){
      for(const w of card.windows||[]){
        const start=day(w.start,'week start'),end=day(w.end,'week end');
        if(start==null||end!==start+6||start!==day(input.as_of,'issue')+w.lead)continue;
        const overlap=Math.max(0,Math.min(end,day(result.arrival_end))-Math.max(start,day(result.arrival_start))+1);
        const available=w.status==='ok'&&Number.isFinite(w.probability);
        const aqua=card.aqua_outlook?.find(a=>a.issued===card.issued&&a.lead===w.lead&&a.unit==='°C'&&
          Number.isFinite(a.value)&&a.start<=w.end&&a.end>=w.start);
        weeks.push({
          start:w.start,end:w.end,lead:w.lead,arrival_overlap_days:overlap,
          review_jointly:overlap>0&&result.excess_mg_l>0&&available,
          chlorophyll_probability:available?w.probability:null,
          air_2m_c:w.ensemble?.temperature_2m_mean?.p10_p50_p90?.[1]??null,
          solar_mj_m2:w.ensemble?.shortwave_radiation_sum?.p10_p50_p90?.[1]??null,
          water_c:w.water_forecasts?.temperature?.value??null,
          aqua_surface:aqua?{start:aqua.start,end:aqua.end,c:aqua.value,season_checked:aqua.season_checked}:null
        });
      }
    }
    const schedule=ok&&result.excess_mg_l>0&&result.arrival_end>=input.as_of&&!result.stops.some(s=>s.date.length===4)
      ?{from:result.arrival_start<input.as_of?input.as_of:result.arrival_start,through:result.arrival_end,
        at:result.stops.at(-1).to}:null;
    return {...result,inlet_lake_id:verified?card.lake_id:null,weeks,sampling_window:schedule,
      follow_up:verified&&ok?followUp(result,card.lake_id,card,archive):null,
      probability_adjusted:false,downstream_mg_l:null};
  }
  const api = {forecast, outlook, travel:reaches => travel(reaches), hydroRoute, examples};
  if (typeof window !== 'undefined') window.AlgaDocTransport = api;
  if (typeof module !== 'undefined') module.exports = api;
})();
