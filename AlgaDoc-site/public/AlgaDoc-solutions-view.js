'use strict';
window.AlgaDocSolutionView=(()=>{
  const {assess,questions,recent}=AlgaDocSolutions;
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const link=s=>/^https:\/\//.test(s.url)?'<a target="_blank" rel="noopener noreferrer" href="'+esc(s.url)+'">'+esc(s.label)+' ↗</a>':esc(s.label);
  const list=rows=>rows.map(s=>'<li>'+esc(s)+'</li>').join('');
  const labels={gap:'Missing evidence',hold:'On hold',history:'Historical data only',investigate:'Investigate',candidate:'For expert review'};
  const icons={
    inflow:'M2 7h7l-3-3m3 3-3 3M2 17h7l-3-3m3 3-3 3M13 3v18m4-16v14m4-11v8',
    zoo:'M9 5C2 10 6 19 15 20c5-7 2-14-6-15Zm1 2 4 10M8 5 5 2m6 3 2-3M8 12l4-2m-2 5 4-2m1 7 2 2',
    fish:'M8 12C12 5 19 7 22 12c-3 5-10 7-14 0ZM8 12l-6-4v8l6-4Zm9-1v.3M12 8l-1-3 5 2'
  };
  const icon=id=>'<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+icons[id]+'"/></svg>';
  const panels=new WeakMap();
  const assets={};
  function fetchAsset(name){
    const path='assets/AlgaDoc-'+name+'.json';
    if(window.atlasFiles?.[path])return window.atlasFiles[path];
    return assets[name]??=fetch(path,{signal:AbortSignal.timeout(8000)}).then(r=>{
      if(!r.ok)throw Error('Archive unavailable');
      return r.json();
    }).catch(()=>{delete assets[name];return null});
  }
  function editor(r){
    const min=new Date(Date.parse(r.issued)-30*86400000).toISOString().slice(0,10);
    const fields=questions.map(([key,label,choices])=>{
      const diet=key==='edible';
      const values=choices||(diet?[['yes','Yes · Observed'],['no','No · Not observed']]:[['yes','Yes'],['no','No']]);
      const unknown=diet?'Unknown · Unverified':'Unknown';
      return '<label><span>'+esc(label)+'</span><select name="'+key+'"><option value="unknown">'+unknown+'</option>'+
        values.map(([k,v])=>'<option value="'+k+'">'+esc(v)+'</option>').join('')+'</select></label>';
    });
    return '<details class="sol-editor"><summary>Add local findings</summary>'+
      '<p>Use a dated field report for this lake from '+min+' through '+esc(r.issued)+'. Leave unverified items unknown.</p>'+
      '<form><div class="sol-meta"><label>Survey date<input required name="date" type="date" min="'+min+'" max="'+esc(r.issued)+'"></label>'+
      '<label>Report reference<input required name="source" maxlength="120" pattern=".*\\S.*" placeholder="Report or station ID" autocomplete="off"></label></div>'+
      '<div class="sol-questions">'+fields.join('')+'</div>'+
      '<small>These findings stay on this card and appear in its JSON download. No survey data is sent to a server.</small>'+
      '<div class="sol-actions"><button type="submit" class="ol-action">Update comparison</button>'+
      '<button type="reset" class="ol-action">Clear findings</button></div>'+
      '<p role="status" class="sol-edited"></p></form></details>';
  }
  function shell(){
    return '<details id="ol-solutions"><summary><span class="sol-header"><span class="sol-title">Bloom management · 3 options</span>'+
      '<strong aria-live="polite">Checking local evidence…</strong><span class="sol-why"></span></span>'+
      '<span class="sol-toggle"><span>Compare</span></span></summary><div class="sol-body"></div></details>';
  }
  function show(box,result){
    const get=sel=>box.querySelector(sel);
    box.dataset.review=result.review.join(' ');
    box.dataset.ready='true';
    get('strong').textContent=result.heading;
    get('.sol-why').textContent=result.why;
    const local=result.local;
    const context=local?'Includes local findings · '+local.date+' · '+local.source:'Atlas evidence only · '+result.issued;
    const location=document.querySelector('#ol-view h2')?.textContent||'Lake '+result.lake_id;
    get('.sol-context').textContent=location+' · '+context;
    const ordered=['candidate','investigate','history','gap','hold'];
    get('.sol-options').innerHTML=[...result.options].sort((a,b)=>ordered.indexOf(a.status)-ordered.indexOf(b.status)).map(o=>{
      // A negative survey has one explanation and next step in the summary for all three holds.
      const detail=local?.bloom==='no'?'':o.reason===result.why?'<p>'+esc(o.next)+'</p>':
        '<p>'+esc(o.reason)+'</p><small>'+esc(o.next)+'</small>';
      return '<div data-option="'+o.id+'" data-status="'+o.status+'"><div class="sol-name">'+icon(o.id)+'<div><b>'+esc(o.name)+'</b>'+
        '<span>'+labels[o.status]+'</span></div></div>'+(detail?'<div>'+detail+'</div>':'')+'</div>';
    }).join('');
    const d=result.evidence;
    get('.sol-observations').innerHTML='<ul>'+list(result.observations)+'</ul>'+
      (d.sources.length?'<small class="sol-links">'+d.sources.map(link).join(' · ')+'</small>':'');
    get('.sol-method').innerHTML='<p>A recent inflow or measured nutrient points to a source investigation. Recent algae records prompt a grazing survey. Neither establishes the cause. AlgaDoc uses a 30-day window before issue to flag recent evidence. This is a design choice.</p>'+
      '<p>A local report must confirm a bloom and support the mechanism for each option. We compare external nutrient loads, grazer shortages and fish predation separately. Several options can qualify. Forecasts only help plan checks.</p>'+
      '<p>'+(d.reference_size?'The reference covers '+d.reference_size+' taxa. ':'')+'Only dated records from this lake are shown. The atlas has no linked fish or zooplankton survey. Values marked &lt; are reporting limits.</p>'+
      '<small class="sol-links">'+result.guidance.map(link).join(' · ')+'</small>';
  }
  function connect(box,card,previous){
    if(!box)return null;
    const prior=panels.get(previous);
    const same=prior&&prior.id===card.lake_id&&prior.issued===card.issued;
    const state={id:card.lake_id,issued:card.issued,entry:same?prior.entry:null};
    panels.set(box,state);
    box.dataset.solutionLake=card.lake_id;
    const linked=!same&&location.hash==='#outlook/'+card.lake_id+'/solutions';
    if(linked)box.open=true;
    if(same)box.open=previous.open;
    const body=box.querySelector('.sol-body');
    body.innerHTML='<p class="sol-context"></p>'+
      '<div class="sol-observations"></div><div class="sol-options"></div>'+
      '<p class="sol-note">Expert review only. A local ecological and engineering assessment is needed before releasing organisms or changing flow.</p>'+
      editor(card)+'<details><summary>How we compare options</summary><div class="sol-method"></div></details>';
    const form=body.querySelector('form');
    // Block native submission even while the archive is still arriving.
    form.onsubmit=event=>event.preventDefault();
    const apply=form.querySelector('[type=submit]');
    apply.disabled=true;
    if(same){
      const old=previous.querySelector('form');
      for(const field of old.elements)if(field.name)form.elements[field.name].value=field.value;
      body.querySelectorAll('details').forEach((d,i)=>{d.open=previous.querySelectorAll('details')[i].open});
    }
    const notice=body.querySelector('.sol-edited');
    const loaded=Promise.all([fetchAsset('solutions'),taxonReference.catalogue().catch(()=>null)]).then(([index,catalogue])=>{
      const update=()=>{
        const result=assess(card,index,catalogue,state.entry);
        if(!result){box.hidden=true;return}
        state.result=result;
        show(box,result);
      };
      if(!box.isConnected)return;
      update();
      apply.disabled=false;
      if(linked&&box.open)box.scrollIntoView({block:'start'});
      form.oninput=()=>{notice.textContent='Apply your edits to update the comparison.'};
      form.onsubmit=event=>{
        event.preventDefault();
        const entry=Object.fromEntries(new FormData(form));
        if(!entry.source.trim()||!recent(card.issued,entry.date)){
          notice.textContent='Check the survey date and report reference.';return;
        }
        state.entry={...entry,lake_id:card.lake_id};
        update();
        notice.textContent='Local findings applied. '+state.result.heading+'.';
        box.querySelector('summary').focus({preventScroll:true});
        box.scrollIntoView({block:'start'});
      };
      form.onreset=()=>{
        state.entry=null;
        update();
        notice.textContent='Local findings cleared. Atlas evidence only.';
      };
    });
    return async()=>{await loaded;return state.result};
  }
  return {shell,connect};
})();
