'use strict';
window.AlgaDocIntake=(()=>{
  const filter=AlgaDocFilter,transport=window.AlgaDocTransport,states=new WeakMap();
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num=n=>Number.isFinite(n)?String(+n.toPrecision(4)):'—';
  const grid=body=>'<div class="ai-grid">'+body+'</div>';
  const field=(label,control)=>'<label><span>'+label+'</span>'+control+'</label>';
  const input=(name,label,type='text',attrs='')=>field(label,'<input name="'+name+'" type="'+type+'" '+
    (type==='number'?'step="any" inputmode="decimal" '+(['water_c','air_c'].includes(name)?'':'min="0" '):type==='text'?'maxlength="160" ':'')+attrs+'>');
  const metrics=items=>Object.entries(items).map(([key,label])=>input(key,label,'number')).join('');
  const select=(name,label,options,selected)=>field(label,'<select name="'+name+'">'+
    Object.entries(options).map(([k,v])=>'<option value="'+esc(k)+'"'+(selected===k?' selected':'')+'>'+esc(v)+'</option>').join('')+'</select>');
  const confirm=(name,label)=>'<label class="ai-confirm"><input type="checkbox" name="'+name+'">'+label+'</label>';
  const link=(url,label)=>'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>';
  const toolbar=title=>'<div class="ai-actions"><button type="submit">'+title+'</button><button type="reset">Clear</button>'+
    '<button type="button" data-download hidden>Download JSON ↓</button></div><div role="status" class="ai-answer"></div>';
  const val=(form,k)=>form.elements.namedItem(k).value.trim();
  const number=(form,k)=>val(form,k)===''?null:form.elements.namedItem(k).valueAsNumber;
  const names=(form,keys)=>Object.fromEntries(keys.map(k=>[k,val(form,k)]));
  const download=(data,suffix)=>{
    const a=document.createElement('a');
    a.download='AlgaDoc-'+suffix+'-'+filter.today()+'.json';
    a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  };
  function connect(form,state,key,build){
    const output=form.querySelector('[role=status]'),button=form.querySelector('[data-download]');
    let serial=0;
    function clear(){
      serial++;
      delete state.pending[key];
      delete state.reports[key];button.hidden=true;output.replaceChildren();
    }
    form.addEventListener('input',clear);
    form.addEventListener('change',clear);
    form.addEventListener('reset',clear);
    async function calculate(scroll){
      clear();
      const run=serial;
      try{
        const {data,html}=await build();
        if(run!==serial||!form.isConnected)return;
        state.reports[key]=data;
        output.innerHTML=html;button.hidden=false;
      }catch(error){if(run!==serial)return;output.textContent=error.message}
      if(scroll)output.scrollIntoView({block:'nearest'});
    }
    function start(scroll){
      const task=calculate(scroll);
      state.pending[key]=task;
      task.finally(()=>{if(state.pending[key]===task)delete state.pending[key]});
    }
    form.onsubmit=e=>{e.preventDefault();start(true)};
    if(key==='transport')state.recalculate=()=>start(false);
    button.onclick=()=>download(state.reports[key],key);
    return clear;
  }
  function intakeForm(site){
    const marine=site.type==='sea';
    return '<details class="ai-panel" data-tool="intake"><summary>Intake samples &amp; filter service</summary>'+
      '<p>Review one shift at '+(site.type==='river'?'a plant outside the lake catalogue':esc(site.name))+'. Enter only measured values and approved site action levels. Leave gaps blank. Entries stay in this card and its JSON export.</p>'+
      '<form autocomplete="off">'+grid(
        select('plant','Plant',{drinking:'Water treatment',ro:'Desalination · reverse osmosis'},marine?'ro':'drinking')+
        select('stage','Stage under review',filter.stages)+input('intake','Intake &amp; filter ID','text','required')+
        input('date','Reading date · UTC','date','required max="'+filter.today()+'"')+input('source','Sample or shift report','text','required')+
        input('procedure','Site procedure or manual ID'))+
      '<details class="ai-sample"><summary>Local cells, colonies &amp; water quality</summary>'+
      '<p>Use equivalent diameters by number from one raw water sample. D50 is the median and D90 the 90th percentile. The taxon list is a reference. It cannot identify a sample.</p>'+
      grid(select('taxon','Reported taxon',{'':'Unknown or mixed sample'})+input('opening','Filter opening · µm','number')+
        metrics({cells_ml:'Cells / mL',cell50:'Cell D50 · µm',cell90:'Cell D90 · µm',colonies_ml:'Colonies / mL',colony50:'Colony D50 · µm',
          colony90:'Colony D90 · µm',water_c:'Intake water · °C',air_c:'Air · °C',salinity:'Practical salinity',chl:'Chlorophyll a · µg/L'}))+
      '<p data-reference></p></details>'+
      '<h3>Pressure and service</h3>'+grid(metrics({flow_m3h:'Operating flow · m³/h',drop_kpa:'Pressure drop · kPa',drop_trigger:'Service trigger · kPa'})+
        input('due','Scheduled change · UTC','date'))+
      confirm('comparable','This flow and operating point match the pressure criterion in our procedure.')+
      '<h3>Initial filtration</h3><p>Match inlet and outlet turbidity across the same pretreatment step. For desalination, check the 15-minute silt density index at the RO feed separately.</p>'+
      grid(metrics({raw_ntu:'Inlet · NTU',post_ntu:'Filtrate · NTU',post_trigger:'Filtrate trigger · NTU',
        sdi15:'RO feed · SDI₁₅',sdi_trigger:'RO feed trigger · SDI₁₅'}))+
      toolbar('Review filter')+
      '<p>Check the result against plant procedures. This review cannot identify toxins, establish water safety or predict filter life. '+
      link(filter.sources.drinking,'EPA · treatment')+' · '+link(filter.sources.ro,'FilmTec · pretreatment')+'</p></form></details>';
  }
  function report(form,site){
    const v=names(form,['plant','stage','date','intake','source','procedure','taxon']);
    v.due=v.stage==='cartridge'?val(form,'due'):null;
    v.comparable=form.elements.comparable.checked;
    for(const k of filter.numeric)v[k]=form.elements[k].disabled?null:number(form,k);
    const r=filter.assess(v),flags={delta_p:'Pressure',scheduled:'Change date',filtrate:'Filtrate',ro_feed:'RO feed'};
    const checks=Object.entries(r.flags).filter(([k])=>!(k==='scheduled'&&v.stage!=='cartridge'||k==='ro_feed'&&v.plant!=='ro'))
      .map(([k,b])=>flags[k]+' · '+(b==null?'unknown':b?'reached':k==='scheduled'?'not due':'below')).join('  /  ');
    const dims=['cell','colony'].map(key=>{
      const a=r.sizes[key];
      const value=p=>num(a['d'+p+'_um'])+(a['d'+p+'_vs_opening']?' ('+a['d'+p+'_vs_opening']+' opening)':'');
      return (key==='cell'?'Cell':'Colony')+' D50 / D90 · '+value(50)+' / '+value(90)+' µm';
    });
    const html='<strong>'+esc(r.action)+'</strong><p>'+esc(v.intake)+' · '+v.date+' UTC · '+esc(filter.stages[v.stage])+'</p>'+
      '<p>'+checks+'</p>'+r.notices.map(n=>'<p>'+esc(n)+'</p>').join('')+
      '<p>Turbidity reduction · '+(r.turbidity_reduction_pct==null?'unavailable':num(r.turbidity_reduction_pct)+'% across pretreatment')+'</p>'+
      '<p>'+dims.join('<br>')+'<br>Size alone does not predict retention or blockage.</p>'+
      (r.gaps.length?'<p>'+r.gaps.map(esc).join(' ')+'</p>':'');
    return {data:{site,source:'Operator entry · unverified',inputs:v,result:r},html};
  }
  function connectIntake(panel,state){
    const form=panel.querySelector('form'),e=form.elements;
    connect(form,state,'intake',()=>report(form,state.site));
    function update(){
      for(const key of ['due','sdi15','sdi_trigger']){
        const disabled=key==='due'?e.stage.value!=='cartridge':e.plant.value!=='ro';
        e[key].closest('label').hidden=e[key].disabled=disabled;
      }
    }
    function changeStage(){
      for(const key of ['procedure','drop_kpa','drop_trigger','due','opening','sdi_trigger','sdi15','post_trigger','post_ntu','raw_ntu','flow_m3h'])e[key].value='';
      e.comparable.checked=false;
      update();
    }
    e.stage.onchange=e.plant.onchange=changeStage;update();
    const sample=form.querySelector('.ai-sample'),note=form.querySelector('[data-reference]');
    sample.ontoggle=async()=>{
      if(!sample.open||e.taxon.options.length>1)return;
      try{
        const data=await taxonReference.catalogue();
        if(!form.isConnected||e.taxon.options.length>1)return;
        for(const [code,row] of Object.entries(data))e.taxon.add(new Option(row.name,code));
        e.taxon.onchange=()=>{
          const row=data[e.taxon.value];
          note.textContent=row?'General morphology · '+row.shape+'. '+row.filter:'';
        };
      }catch{note.textContent='Taxon reference unavailable. Reopen this section to retry.'}
    };
    form.onreset=()=>queueMicrotask(()=>{update();note.textContent=''});
  }
  const routeFields=()=>'<fieldset><legend></legend>'+grid(input('from','Upstream point')+input('to','Downstream point')+
    select('kind','Connection',{'':'Unverified',river:'Confirmed river reach',barrier:'Barrier / reservoir',tidal:'Tidal reach / delta'})+
    metrics({km:'Channel length · km',min_ms:'Low speed · m/s',max_ms:'High speed · m/s'})+
    input('source','Hydraulic source')+input('date','Source date · UTC','date','max="'+filter.today()+'"'))+'</fieldset>';
  const duration=r=>{
    const scale=r.days_max<1?24:1;
    return num(r.days_min*scale)+'–'+num(r.days_max*scale)+(scale===24?' hours':' days');
  };
  function riverForm(site){
    const lake=site.type==='lake';
    const options={'':'Enter a river route',hydro:'Load HydroRIVERS · local JSON'};
    if(!lake)transport.examples.forEach((a,i)=>{options['route'+i]=a.name+' · archive'});
    return '<details class="ai-panel" data-tool="transport"><summary>Upstream organic carbon · 7 &amp; 14 days</summary>'+
      '<p>'+(lake?'Trace a connected river to the inlet of '+esc(site.name)+'. The model stops at the inlet.':
        'Trace a water parcel through connected river reaches. Choose an archive to inspect published speeds without a sample.')+
      ' Stop at reservoirs, barriers or tidal waters. No route is inferred from wind or discharge alone.</p>'+
      '<form autocomplete="off">'+select('route','Hydraulics',options)+
      '<div class="ai-import" hidden><p>Upload a local JSON object with start, end and rows. Each row needs HYRIV_ID, NEXT_DOWN, LENGTH_KM, kind, min_ms, max_ms, source and date. Add local velocities to the network before importing. The file stays on this device. '+
      link('https://www.hydrosheds.org/products/hydrorivers','HydroRIVERS')+'</p>'+
      input('network','Network with local hydraulics','file','accept=".json,application/json" disabled')+'<p data-loaded></p></div>'+
      '<div class="ai-archive"></div><div class="ai-custom"><div class="ai-reaches"></div>'+
      '<div class="ai-actions"><button type="button" data-add>Add reach</button><button type="button" data-remove>Remove last</button></div></div>'+
      (lake?confirm('connected','The last point is a verified inlet of '+esc(site.name)+' (HydroLAKES '+esc(site.id)+').'):'')+
      '<h3>Upstream sample</h3><p>Use the same fraction and units for the sample and its local seasonal baseline. Enter discharge only if paired with this sample.</p>'+
      grid(input('observed','Sample date · UTC','date','required max="'+filter.today()+'"')+input('sample_source','Station or report ID','text','required')+
        select('indicator','Organic carbon',{DOC:'Dissolved · DOC',TOC:'Total · TOC',POC:'Particulate · POC'})+
        input('mg_l','Sample · mg C/L','number','required')+metrics({baseline_mg_l:'Local baseline · mg C/L',flow_m3s:'Discharge · m³/s'}))+
      toolbar('Estimate arrival')+
      '<p>Times assume the reported speeds persist. Dispersion, settling and breakdown are unresolved. A carbon pulse cannot establish a bloom or nutrient uptake. '+
      link('https://water.usgs.gov/osw/pubs/disp/dispersion.html','USGS · travel time')+' · '+
      link('https://doi.org/10.1007/s10021-021-00619-7','Light and nutrient study')+'</p></form></details>';
  }
  function arrivals(r){
    if(r.status!=='scenario')return '<strong>Destination unavailable</strong><p>'+r.gaps.map(esc).join(' ')+'</p>';
    const days=Array.from({length:14},(_,i)=>{
      const date=new Date(Date.parse(r.as_of)+(i+1)*86400000).toISOString().slice(0,10);
      const active=date>=r.arrival_start&&date<=r.arrival_end;
      return '<span title="'+date+'" class="'+(active?'ai-active':'')+'">'+(i+1)+'</span>';
    });
    const window=(a,b,active)=>'<div>+'+a+' to +'+b+' · '+(active?'overlap':'no overlap')+'</div>';
    const schedule=r.sampling_window;
    return '<strong>Possible water arrival · '+esc(r.stops.at(-1).to)+'</strong>'+
      '<p>'+r.arrival_start+' to '+r.arrival_end+' UTC · '+duration(r)+' over '+num(r.km)+' km</p>'+
      '<div class="ai-weeks">'+window(1,7,r.week_1)+window(8,14,r.week_2)+'</div>'+
      '<div class="ai-days" aria-hidden="true">'+days.join('')+'</div>'+
      '<p>Days after '+r.as_of+' UTC. The sample hour is unknown.</p>'+
      (schedule?'<p>Plan a downstream check from '+schedule.from+' to '+schedule.through+'. Compare carbon, available nitrogen and phosphorus, water temperature, light and chlorophyll with local baseline samples.</p>':'');
  }
  let retrieval;
  function measurements(){
    const file='assets/AlgaDoc-transit-observations.json';
    if(window.atlasFiles?.[file])return window.atlasFiles[file];
    if(location.protocol==='file:')return null;
    // Only a public asset path leaves the browser. No operator information is sent.
    return retrieval??=fetch(file,{signal:AbortSignal.timeout(8000)}).then(res=>{
      if(!res.ok)throw Error();
      return res.json();
    }).catch(()=>{retrieval=null;return null});
  }
  function followUp(r){
    if(!r)return '';
    const row=(label,p)=>'<p>'+label+' · '+p.start+' to '+p.end+(p.window_elapsed?'':' · pending')+' · '+p.n+'/'+p.days+' days · '+
      num(p.median_mg_m3)+' mg/m³'+(p.change_mg_m3==null?'':' · change '+(p.change_mg_m3>0?'+':'')+num(p.change_mg_m3)+' mg/m³')+'</p>';
    return '<h3>Lake chlorophyll around arrival</h3>'+
      row('Before',r.before)+row('During',r.during)+row('After · week 1',r.after[0])+row('After · week 2',r.after[1])+
      '<p>Sentinel-3 OLCI CHL_NN · '+(r.snapshot?'archive issued '+esc(r.snapshot):'archive unavailable, card data only')+
      '. Only observations through '+r.eligible_through+' are eligible. A median needs two dates with consistent grid size. Visible pixels may differ. Changes are relative to the week before arrival. They cannot establish the cause.</p>';
  }
  async function riverReport(form,state,example){
    const lake=state.site.type==='lake',as_of=filter.today();
    if(val(form,'route')==='hydro'&&!example)throw Error('Load a valid HydroRIVERS file first.');
    if(lake&&!form.elements.connected.checked)throw Error('Confirm the downstream inlet or use the independent route in the lake catalogue.');
    const reaches=example?.reaches||[...form.querySelectorAll('fieldset')].map(f=>({
      ...names(f,['from','to','kind','date','source']),km:number(f,'km'),min_ms:number(f,'min_ms'),max_ms:number(f,'max_ms')
    }));
    const params={as_of,...names(form,['observed','indicator']),source:val(form,'sample_source'),
      mg_l:number(form,'mg_l'),baseline_mg_l:number(form,'baseline_mg_l'),flow_m3s:number(form,'flow_m3s'),reaches,
      inlet_lake_id:lake?state.site.id:null};
    const archive=lake?await measurements():null;
    const r=transport.outlook(params,state.card,archive);
    const weeks=r.weeks.map(w=>'<p>+'+w.lead+' · '+w.start+' to '+w.end+' · '+w.arrival_overlap_days+' overlapping days'+
      (w.review_jointly?' · Review together':'')+'<br>High chlorophyll · '+
      (w.chlorophyll_probability==null?'no forecast':num(w.chlorophyll_probability*100)+'%')+
      ' · Air '+num(w.air_2m_c)+' °C · Weekly water '+num(w.water_c)+' °C · Sun '+num(w.solar_mj_m2)+' MJ/m²'+
      (w.aqua_surface?'<br>Daytime surface · Aqua '+num(w.aqua_surface.c)+' °C · '+esc(w.aqua_surface.start)+' to '+esc(w.aqua_surface.end)+
        (w.aqua_surface.season_checked===false?' · season not validated':''):'')+'</p>').join('');
    const html=arrivals(r)+'<p>Excess at source · '+num(r.excess_mg_l)+' mg C/L · '+num(r.excess_kg_day)+' kg C/day equivalent</p>'+
      r.stops.map(s=>'<p>'+esc(s.from)+' → '+esc(s.to)+' · '+s.arrival_start+' to '+s.arrival_end+' UTC</p>').join('')+
      r.warnings.map(s=>'<p>'+esc(s)+'</p>').join('')+followUp(r.follow_up)+
      (lake&&r.status==='scenario'?(weeks||'<p>No matching lake forecast issued today.</p>')+
        '<p>Weekly values apply to the lake. Air and sunlight use ECMWF ensemble medians. Missing readings are marked —. Timing alone does not change the chlorophyll probability.</p>':'');
    return {data:{site:state.site,inputs:params,reference:example?.url||null,result:r},html};
  }
  function connectRiver(panel,state){
    const form=panel.querySelector('form'),list=form.querySelector('.ai-reaches');
    const add=form.querySelector('[data-add]'),remove=form.querySelector('[data-remove]');
    let example;
    const clear=connect(form,state,'transport',()=>riverReport(form,state,example));
    add.onclick=()=>{
      clear();invalidate();
      const from=list.childElementCount?val(list.lastElementChild,'to'):'';
      list.insertAdjacentHTML('beforeend',routeFields());
      const row=list.lastElementChild;
      row.querySelector('legend').textContent='Reach '+list.childElementCount;
      row.elements.namedItem('from').value=from;
      remove.hidden=list.childElementCount===1;
    };
    remove.onclick=()=>{
      if(list.childElementCount<=1)return;
      clear();invalidate();list.lastElementChild.remove();remove.hidden=list.childElementCount===1;
    };
    const dropdown=form.elements.route,file=form.elements.network,loaded=form.querySelector('[data-loaded]');
    const invalidate=()=>{if(form.elements.connected)form.elements.connected.checked=false};
    list.oninput=invalidate;
    file.onchange=async()=>{
      const selection=file.files[0];
      example=null;invalidate();loaded.textContent='';
      if(!selection)return;
      try{
        const data=JSON.parse(await selection.text());
        if(file.files[0]!==selection)return;
        if(!Array.isArray(data?.rows))throw Error('Missing rows.');
        const reaches=transport.hydroRoute(data.rows,data.start,data.end);
        const t=transport.travel(reaches);
        if(t.status!=='scenario')throw Error(t.gaps.join(' '));
        example={reaches,url:'https://www.hydrosheds.org/products/hydrorivers'};
        loaded.textContent=reaches[0].from+' → '+reaches.at(-1).to+' · '+reaches.length+' reaches · '+num(t.km)+' km · '+duration(t);
      }catch(error){if(file.files[0]===selection)loaded.textContent='Route unavailable. '+error.message}
    };
    function choose(){
      const key=dropdown.value;
      invalidate();
      form.querySelector('.ai-import').hidden=file.disabled=key!=='hydro';
      file.value='';loaded.textContent='';
      example=key.startsWith('route')?transport.examples[Number(key.slice(5))]:null;
      const archive=form.querySelector('.ai-archive');
      form.querySelector('.ai-custom').hidden=!!key;
      for(const f of list.children)f.disabled=!!key;
      if(!example){archive.replaceChildren();return}
      const t=transport.travel(example.reaches);
      archive.innerHTML='<strong>'+duration(t)+' · '+num(t.km)+' km</strong>'+
        '<p>'+esc(example.note)+' '+link(example.url,'Source')+'</p>'+
        t.stops.map(s=>'<p>'+esc(s.from)+' → '+esc(s.to)+' · '+num(s.km)+' km · '+num(s.min_ms)+'–'+num(s.max_ms)+' m/s</p>').join('')+
        '<p>These published speeds illustrate past conditions. There is no recorded carbon event here. Any sample entered below is a scenario.</p>';
    }
    if(dropdown)dropdown.onchange=()=>{
      for(const key of ['observed','sample_source','mg_l','baseline_mg_l','flow_m3s'])form.elements[key].value='';
      choose();
    };
    function reset(){list.replaceChildren();add.click();choose()}
    form.onreset=()=>queueMicrotask(reset);
    reset();
  }
  function mount(root,site,card){
    const key=JSON.stringify([site.type,site.id,site.lat,site.lon,card?.issued]);
    const prior=states.get(root);
    if(prior?.key===key&&root.hasChildNodes()){
      prior.card=card;
      if(prior.reports.transport)prior.recalculate();
      return;
    }
    const state={site,card,key,reports:{},pending:{}};
    states.set(root,state);
    root.innerHTML=(site.type==='sea'?'':riverForm(site))+intakeForm(site);
    const intake=root.querySelector('[data-tool=intake]'),river=root.querySelector('[data-tool=transport]');
    if(intake)connectIntake(intake,state);
    if(river)connectRiver(river,state);
  }
  async function reports(root){
    const state=states.get(root);
    if(!state)return {};
    // A hosted observation archive may still be loading when the lake export is requested.
    while(Object.keys(state.pending).length)await Promise.all(Object.values(state.pending));
    return {...state.reports};
  }
  return {mount,reports};
})();
