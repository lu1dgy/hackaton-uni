'use strict';
// Keep the operator's optional size comparison on this device.
const taxonReference=(()=>{
  const file='assets/AlgaDoc-taxa.json';
  const dims={cell_diameter:'Cell diameter',cell_length:'Cell length',cell_width:'Cell width',filament_width:'Filament width',filament_length:'Filament length',colony_diameter:'Colony diameter'};
  const habitats={fresh:'Freshwater',brackish:'Brackish water',marine:'Marine',hypersaline:'Hypersaline water',inland_mineralized:'Mineralized inland waters'};
  const regionalLabels={regional_series:'Regional time series',dated_event:'Dated observation',continuous_event:'Continuous event',no_season:'Seasonality unknown'};
  const habitat=r=>r.habitat.split(',').map(v=>habitats[v.trim()]||v.trim().replaceAll('_',' ')).join(' · ');
  const text=v=>String(v??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  let rows,selected='',opening='',lake=null,needle='';
  async function catalogue(){
    if(!rows){
      const data=window.atlasFiles?.[file]||await (await fetch(file)).json();
      if(!data||!Object.keys(data).length)throw Error('Empty taxon reference');
      rows=data;
    }
    return rows;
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
    if(lake!==id){opening='';needle='';selected='';lake=id}
    const inside=box.querySelector('.ol-taxa');
    const show=async()=>{
      if(!box.open||inside.querySelector('select'))return;
      try{
        inside.textContent='Loading taxa…';
        await catalogue();
        if(!box.isConnected)return;
        const all=Object.entries(rows);
        inside.innerHTML='<p>'+all.length+' taxa. This reference does not indicate which species are present in the lake.</p>'+
        (String(id)==='1414'?'<p><a href="#satellite/kinneret-tal-a/2018-01-11">See an archived sample · Station A · 11 Jan 2018 · C02 ↗</a></p>':'')+
        '<div class="ol-tools"><input aria-label="Filter taxon names" type="search" placeholder="Taxon name or code"><label>Filter opening (µm) <input aria-label="Nominal filter opening in micrometres" type="number" min="0" step="any" placeholder="Optional"></label></div>'+
        '<select aria-label="Taxon"></select><div class="ol-profile"></div>';
        const select=inside.querySelector('select'),[search,size]=inside.querySelectorAll('input'),detail=inside.querySelector('.ol-profile');
        search.value=needle;size.value=opening;
        const render=()=>{
          const r=rows[selected];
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
          const list=all.filter(([k,r])=>[k,r.name,r.group,habitat(r)].join(' ').toLowerCase().includes(q));
          select.innerHTML=list.map(([k,r])=>'<option value="'+text(k)+'">'+text(k+' · '+r.name)+'</option>').join('');
          if(list.some(([k])=>k===selected))select.value=selected;
          selected=select.value;render();
        };
        search.oninput=()=>{needle=search.value;match()};
        size.oninput=()=>{opening=size.value;render()};
        select.onchange=()=>{selected=select.value;render()};
        match();
      }catch{inside.textContent='Reference unavailable. Reopen to retry.'}
    };
    box.ontoggle=show;
    show();
  }
  return {panel,connect,compareSample};
})();
