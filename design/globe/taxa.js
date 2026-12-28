'use strict';
// Keep the operator's optional size comparison on this device.
const taxonReference=(()=>{
  const file='assets/AlgaDoc-taxa.json';
  const dims={cell_diameter:'Cell diameter',cell_length:'Cell length',cell_width:'Cell width',filament_width:'Filament width',filament_length:'Filament length',colony_diameter:'Colony diameter'};
  const habitats={fresh:'Freshwater',brackish:'Brackish water',marine:'Marine',hypersaline:'Hypersaline water',inland_mineralized:'Mineralized inland waters'};
  const regionalLabels={regional_series:'Regional time series',dated_event:'Dated observation',continuous_event:'Continuous event',no_season:'Seasonality unknown'};
  const habitat=r=>r.habitat.split(',').map(v=>habitats[v.trim()]||v.trim().replaceAll('_',' ')).join(' · ');
  const text=v=>String(v??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  let catalogueRequest,records,selected='',opening='',lake=null,needle='',localOnly=true;
  async function archive(){
    if(!records){
      const path='assets/AlgaDoc-occurrences.json';
      const data=window.atlasFiles?.[path]||await (await fetch(path)).json();
      if(data?.version!==1||!data.lakes||!data.names||!data.sources)throw Error('Invalid record index');
      records=data;
    }
    return records;
  }
  const number=(n,one,many=one+'s')=>n+' '+(n===1?one:many);
  const linked=(url,label)=>/^https:\/\//.test(url||'')?'<a href="'+text(url)+'" target="_blank" rel="noopener noreferrer">'+text(label)+' ↗</a>':'';
  function showRecord(target,data,group){
    if(!group.length){
      target.innerHTML='<p>No dated record for this taxon at this lake in the linked datasets. The profile below is a general reference.</p>';
      return;
    }
    const options=group.map(([d,,s,,m,,station],i)=>'<option value="'+i+'">'+text(d+(station?' · Station '+station:' · '+data.sources[s].country)+' · #'+(i+1))+'</option>');
    target.innerHTML='<div class="ol-label">Dated evidence for this lake</div><label>'+number(group.length,'record')+' · '+number(new Set(group.map(a=>a[0])).size,'date')+
      '<select aria-label="Observation record">'+options.join('')+'</select></label><div aria-live="polite"></div>';
    const picker=target.querySelector('select'),note=target.querySelector('[aria-live]');
    picker.onchange=()=>{
      const [d,code,key,id,method,event,station]=group[picker.selectedIndex];
      const s=data.sources[key];
      const links=linked(s.record.replace('{id}',encodeURIComponent(id)),'Source record')+
        (s.event&&event?linked(s.event.replace('{event}',encodeURIComponent(event)),'Sampling date'):'');
      note.innerHTML='<p><strong>'+text(s.country)+'</strong> · '+text(data.methods[method])+'</p>'+
        '<p class="ol-links">'+links+'</p><small>'+text(s.creator)+' · '+linked(s.url,s.title)+' · '+linked(s.license,'CC BY 4.0')+
        '<br>Matched by AlgaDoc to '+linked(data.geometry_url,'HydroLAKES')+' polygons.'+(key==='UG'?' GBIF assumes WGS84.':'')+'</small>'+
        '<p>This record applies to '+text(d)+'. It does not establish current presence, a bloom or toxin levels. Sizes below are reference ranges.</p>';
    };
    picker.onchange();
  }
  async function loadCatalogue(){
    const valid=data=>data&&Object.keys(data).length&&!/\p{Script=Cyrillic}/u.test(JSON.stringify(data));
    const read=async(url,cache)=>{
      const response=await fetch(url,{cache,signal:AbortSignal.timeout(8000)});
      if(!response.ok)throw Error('Taxon reference unavailable');
      return response.json();
    };
    const data=window.atlasFiles?.[file]??await read(file,'default');
    if(valid(data))return data;
    // Earlier builds served mixed-language profiles at the same URL.
    if(location.protocol!=='file:'){
      const fresh=await read(file+'?lang=en','reload');
      if(valid(fresh))return fresh;
    }
    throw Error('English taxon reference required');
  }
  function catalogue(){
    return catalogueRequest??=loadCatalogue().catch(error=>{
      catalogueRequest=null;
      throw error;
    });
  }
  function dimensions(r,pore){
    const compare=Number.isFinite(pore)&&pore>0;
    const val=n=>n==null?'—':String(n);
    const tr=Object.entries(r.size).map(([k,[lo,hi,status,source]])=>{
      const relation=!compare||lo==null||hi==null?'—':pore<lo?'Larger':pore>hi?'Smaller':'Overlaps';
      const span=lo===hi?val(lo):val(lo)+' – '+val(hi);
      return '<tr><td>'+text(dims[k])+'<small>'+text(status.replaceAll('_',' '))+'</small></td><td>'+text(span)+'<small>'+text(source)+'</small></td>'+(compare?'<td>'+relation+'</td>':'')+'</tr>';
    }).join('');
    return '<table><thead><tr><th>Dimension</th><th>Size · µm</th>'+(compare?'<th>vs opening</th>':'')+'</tr></thead><tbody>'+tr+'</tbody></table>';
  }
  // Only call this for a named, dated source record. NDCI cannot supply the taxon code.
  async function compareSample(target,code,name){
    const view=document.createElement('div');
    target.replaceChildren(view);
    view.textContent='Loading taxon reference…';
    try{
      const r=(await catalogue())[code];
      if(!r||r.name!==name)throw Error('Reference name mismatch');
      if(!view.isConnected)return;
      view.innerHTML='<label>Filter opening (µm) <input type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 20"></label>'+
        '<div aria-live="polite"></div><p>These sizes are reference ranges. They do not measure this sample or predict clogging.</p>'+
        '<p>'+text(r.filter)+'</p><p>'+text(r.analyte)+'</p>'+
        '<p>'+Object.entries(r.sources).filter(([k,u])=>/^https?:\/\//i.test(u)).map(([k,u])=>'<a target="_blank" rel="noopener" href="'+text(u)+'">'+text(k)+' ↗</a>').join(' · ')+'</p>';
      const input=view.querySelector('input'),result=view.querySelector('[aria-live]');
      input.oninput=()=>{
        const valid=input.validity.valid&&(input.value===''||input.valueAsNumber>0);
        input.setAttribute('aria-invalid',String(!valid));
        result.innerHTML=valid?dimensions(r,input.valueAsNumber):'<p>Enter an opening greater than zero.</p>';
      };
      input.oninput();
    }catch{view.textContent='Size reference unavailable. Reopen to retry.'}
  }
  const panel=()=>'<details id="taxon-ref"><summary>Taxon reference and filter sizes</summary><div class="ol-taxa"></div></details>';
  function connect(id){
    const box=document.getElementById('taxon-ref');
    if(!box)return;
    if(lake!==id){opening='';needle='';selected='';localOnly=true;lake=id}
    const inside=box.querySelector('.ol-taxa');
    const show=async()=>{
      if(!box.open||inside.querySelector('select'))return;
      try{
        inside.textContent='Loading taxa…';
        const [rows,data]=await Promise.all([catalogue(),id==null?null:archive().catch(()=>null)]);
        if(!box.isConnected)return;
        const all=Object.entries(rows);
        const linkedRows=data?.lakes[String(id)]||[];
        const valid=linkedRows.every(r=>rows[r[1]]&&data.names[r[1]]===rows[r[1]].name&&data.sources[r[2]]&&data.methods[r[4]]);
        const history=valid?linkedRows:[];
        const codes=[...new Set(history.map(r=>r[1]))];
        const intro=id==null?'<p>'+all.length+' taxa. This reference does not indicate which species are present in the lake.</p>':
          !data||!valid?'<p>Local records unavailable. Showing the general reference only.</p>':
          codes.length?'<p>'+number(codes.length,'taxon','taxa')+' recorded in this lake · '+text(history.at(-1)[0])+' – '+text(history[0][0])+'</p>'+
            '<label class="ol-local"><input type="checkbox" '+(localOnly?'checked':'')+'>Only taxa recorded here · '+codes.length+' of '+all.length+'</label>':
          '<p>No linked monitoring records for this lake in the archive since 2023. Local presence is unknown. Browse all '+all.length+' reference taxa below.</p>';
        inside.innerHTML=intro+
        (String(id)==='1414'?'<p><a href="#satellite/kinneret-tal-a/2018-01-11">See an archived sample · Station A · 11 Jan 2018 · C02 ↗</a></p>':'')+
        '<div class="ol-tools"><input aria-label="Filter taxon names" type="search" placeholder="Taxon name or code"><label>Filter opening (µm) <input aria-label="Nominal filter opening in micrometres" type="number" min="0" step="any" placeholder="Optional"></label></div>'+
        '<select aria-label="Taxon"></select><div class="ol-occurrence"></div><div class="ol-profile"></div>';
        const select=inside.querySelector('select'),[search,size]=inside.querySelectorAll('.ol-tools input'),detail=inside.querySelector('.ol-profile');
        const local=inside.querySelector('.ol-local input'),evidence=inside.querySelector('.ol-occurrence');
        let shown=null;
        search.value=needle;size.value=opening;
        const render=()=>{
          const r=rows[selected];
          if(shown!==selected){
            shown=selected;
            evidence.replaceChildren();
            if(r&&codes.length)showRecord(evidence,data,history.filter(a=>a[1]===selected));
          }
          if(!r){detail.textContent='No matching taxa.';return}
          const pore=size.valueAsNumber;
          const links=Object.entries(r.sources).filter(([k,u])=>/^https?:\/\//i.test(u)).map(([k,u])=>'<a target="_blank" rel="noopener noreferrer" href="'+text(u)+'">'+text(k)+' ↗</a>').join(' ');
          detail.innerHTML='<h3><i>'+text(r.name)+'</i></h3><small>'+text(habitat(r))+'</small><p>'+text(r.group)+' · '+text(r.shape)+'</p>'+
            dimensions(r,pore)+
            '<p>Size alone cannot predict blockage. Shape, orientation, clumping and filter operation affect retention.</p>'+
            '<div class="ol-label">'+(r.evidence==='field_case'?'Documented filter impact':'Inferred from morphology')+'</div><p>'+text(r.filter)+'</p>'+
            '<div class="ol-label">Laboratory tests</div><p>'+text(r.analyte)+'</p>'+
            '<div class="ol-label">'+text(regionalLabels[r.season_status]||'Regional evidence')+'</div><p>'+text(r.regional)+'</p>'+
            (r.rank?'<small>'+text(r.rank)+'</small>':'')+'<p class="ol-links">'+links+'</p>';
        };
        const match=()=>{
          const q=needle.trim().toLowerCase();
          const pool=local?.checked?codes.map(k=>[k,rows[k]]):all;
          const list=pool.filter(([k,r])=>[k,r.name,r.group,habitat(r)].join(' ').toLowerCase().includes(q));
          select.innerHTML=list.map(([k,r])=>'<option value="'+text(k)+'">'+text(k+' · '+r.name)+'</option>').join('');
          if(list.some(([k])=>k===selected))select.value=selected;
          selected=select.value;render();
        };
        search.oninput=()=>{needle=search.value;match()};
        if(local)local.onchange=()=>{localOnly=local.checked;needle=search.value='';match()};
        size.oninput=()=>{opening=size.value;render()};
        select.onchange=()=>{selected=select.value;render()};
        match();
      }catch{inside.textContent='Reference unavailable. Reopen to retry.'}
    };
    box.ontoggle=show;
    show();
  }
  return {panel,connect,compareSample,catalogue};
})();
