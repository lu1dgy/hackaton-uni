'use strict';
// Keep the operator's optional size comparison on this device.
const taxonReference=(()=>{
  const file='assets/AlgaDoc-taxa.json';
  const dims={cell_diameter:'Cell diameter',cell_length:'Cell length',cell_width:'Cell width',filament_width:'Filament width',filament_length:'Filament length',colony_diameter:'Colony diameter'};
  const text=v=>String(v??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  let rows,selected='',opening='',lake=null,needle='';
  const panel=()=>'<details id="taxon-ref"><summary>Taxa and filter dimensions</summary><div class="ol-taxa"></div></details>';
  function connect(id){
    const box=document.getElementById('taxon-ref');
    if(!box)return;
    if(lake!==id){opening='';needle='';selected='';lake=id}
    const inside=box.querySelector('.ol-taxa');
    const show=async()=>{
      if(!box.open||inside.querySelector('select'))return;
      try{
        inside.textContent='Opening taxon reference…';
        rows=rows||window.atlasFiles?.[file]||await (await fetch(file)).json();
        if(!box.isConnected)return;
        const all=Object.entries(rows);
        inside.innerHTML='<p>'+all.length+' taxa · reference material only. Lake measurements cannot confirm the species present. Original notes are in Russian.</p>'+
        '<div class="ol-tools"><input aria-label="Filter taxon names" type="search" placeholder="Find a taxon or code"><label>Opening · µm <input aria-label="Nominal filter opening in micrometres" type="number" min="0" step="any" placeholder="Optional"></label></div>'+
        '<select aria-label="Taxon"></select><div class="ol-profile"></div>';
        const select=inside.querySelector('select'),[search,size]=inside.querySelectorAll('input'),detail=inside.querySelector('.ol-profile');
        search.value=needle;size.value=opening;
        const render=()=>{
          const r=rows[selected];
          if(!r){detail.textContent='No matching taxon.';return}
          const pore=size.valueAsNumber;
          const ratio=Number.isFinite(pore)&&pore>0;
          const val=n=>n==null?'—':String(n);
          const tr=Object.entries(r.size).map(([k,[lo,hi,status,source]])=>{
            const relation=!ratio||lo==null||hi==null?'—':pore<lo?'Larger':pore>hi?'Smaller':'Overlaps';
            const span=lo===hi?val(lo):val(lo)+' – '+val(hi);
            return '<tr><td>'+text(dims[k])+'<small>'+text(status.replaceAll('_',' '))+'</small></td><td>'+text(span)+'<small>'+text(source)+'</small></td>'+(ratio?'<td>'+relation+'</td>':'')+'</tr>';
          }).join('');
          const links=Object.entries(r.sources).filter(([k,u])=>/^https?:\/\//i.test(u)).map(([k,u])=>'<a target="_blank" rel="noopener noreferrer" href="'+text(u)+'">'+text(k)+' ↗</a>').join(' ');
          const habitat=r.habitat.split(',').map(v=>v.trim()).join(' · ');
          detail.innerHTML='<h3><i>'+text(r.name)+'</i></h3><small>'+text(habitat)+'</small><p lang="ru">'+text(r.group)+' · '+text(r.shape)+'</p>'+
            '<table><thead><tr><th>Dimension</th><th>Size · µm</th>'+(ratio?'<th>vs opening</th>':'')+'</tr></thead><tbody>'+tr+'</tbody></table>'+
            '<p>Sizes refer to different structures. Shape, orientation, aggregates and filter operation all affect retention. A size comparison cannot predict blockage.</p>'+
            '<div class="ol-label">'+(r.evidence==='field_case'?'Reported filter case':'Inferred from morphology')+'</div><p lang="ru">'+text(r.filter)+'</p>'+
            '<div class="ol-label">Laboratory context</div><p lang="ru">'+text(r.analyte)+'</p>'+
            '<div class="ol-label">Regional evidence · '+text(r.season_status.replaceAll('_',' '))+'</div><p lang="ru">'+text(r.regional)+'</p>'+
            (r.rank?'<small lang="ru">'+text(r.rank)+'</small>':'')+'<p class="ol-links">'+links+'</p>';
        };
        const match=()=>{
          const q=needle.trim().toLowerCase();
          const list=all.filter(([k,r])=>[k,r.name,r.group,r.habitat].join(' ').toLowerCase().includes(q));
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
  return {panel,connect};
})();
