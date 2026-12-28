'use strict';
const $=id=>document.getElementById(id), pretty=o=>JSON.stringify(o,null,2);
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const names={'hydrolakes-1381':'Бива',kinneret:'Кинерет',garda:'Гарда',tahoe:'Тахо',geneva:'Женевское',baikal:'Байкал',malawi:'Малави',titicaca:'Титикака',taupo:'Таупо',erie:'Эри','land-check':'Точка на суше',before:'Без изменений',alert:'Предупреждение',missing:'Нет наблюдений'};
const labels={priority:'Приоритет',watch:'Проверить',routine:'Без сигнала',unknown:'Нет оценки'};
const quality={high:'Высокое',medium:'Среднее',low:'Низкое'};
const metrics={air_temp_c:'Температура, °C',wind_m_s:'Ветер, м/с',precip_mm:'Осадки, мм',shortwave_w_m2:'Радиация, Вт/м²'};
const fields={ndci_level:'Порог NDCI',ndci_increase:'Порог роста',quality_fresh_hours:'Свежесть, ч',max_observation_age_hours:'Срок снимка, ч'};
let items=[],base,current,serial=0;
const title=x=>names[x.scenario]||x.scenario||names[x.inputs.request.reservoir_id]||x.inputs.request.reservoir_id;
function nav(){
 const root=$('places');root.replaceChildren();
 for(const [id,label] of Object.entries({operator:'ПОЛИВ · СИМУЛЯЦИЯ',team:'КАЧЕСТВО · V3',real:'ОЗЁРА',checks:'ПРОВЕРКА',demo:'СИМУЛЯЦИЯ'})){
  const rows=items.filter(x=>x.group===id && (title(x)+' '+x.inputs.request.reservoir_id).toLowerCase().includes($('search').value.toLowerCase().trim()));
  if(!rows.length)continue;
  const h=document.createElement('h3');h.textContent=label;root.append(h);
  rows.forEach(x=>{
   const b=document.createElement('button');b.className=x===base?'active':'';
   b.innerHTML='<i class="'+x.risk.status+'"></i>'+esc(title(x));b.title='Исходный статус · '+labels[x.risk.status];
   b.onclick=()=>choose(x);root.append(b);
  });
 }
 if(!root.children.length)root.textContent='Ничего не найдено';
}
function choose(x){serial++;base=current=x;nav();render()}
function plot(data, threshold){
 const nums=data.map(p=>p[1]).filter(Number.isFinite);
 if(!nums.length)return '<p>Нет данных для графика.</p>';
 const line=Number.isFinite(threshold);
 const min=Math.min(...nums,...(line?[threshold]:[])),max=Math.max(...nums,...(line?[threshold]:[]));
 const X=i=>62+i*345/Math.max(data.length-1,1),Y=v=>max===min?78:132-(v-min)*105/(max-min);
 let svg='<svg class="plot" viewBox="0 0 450 173" role="img" aria-label="График значений по времени UTC">';
 for(const v of new Set([max,min])){
  svg+='<path stroke="#d8e3e8" d="M60 '+Y(v)+'H415"/><text x="54" y="'+(Y(v)+4)+'" text-anchor="end">'+v.toFixed(line?4:1)+'</text>';
 }
 if(line)svg+='<path stroke="#b57211" stroke-dasharray="5 4" d="M60 '+Y(threshold)+'H415"/>';
 data.forEach(([t,v],i)=>{
  const x=X(i);
  if(i===0||i===data.length-1||i%Math.ceil(data.length/4)===0)
   svg+='<text x="'+x+'" y="158" text-anchor="middle">'+esc(t)+'</text>';
  if(!Number.isFinite(v))return;
  if(i&&Number.isFinite(data[i-1][1]))svg+='<path fill="none" stroke="#148e80" stroke-width="2.5" d="M'+X(i-1)+' '+Y(data[i-1][1])+'L'+x+' '+Y(v)+'"/>';
  svg+='<circle cx="'+x+'" cy="'+Y(v)+'" r="'+(line?5:3)+'" fill="#067a69"><title>'+esc(t)+' · '+v+'</title></circle>';
 });
 return svg+'</svg>';
}
function weather(){
 const d=current.diagnostics.weather, key=$('metric').value;
 const start=Math.floor(Date.parse(current.inputs.request.as_of)/3600000)*3600000;
 const rows=new Map((current.inputs.weather?.forecast||[]).map(x=>[Date.parse(x.for_time),x[key]]));
 const points=Array.from({length:Math.min(384,d.expected_hours)},(_,i)=>{
  const t=start+3600000*(i+1);return [new Date(t).toISOString().slice(11,16),rows.get(t)];
 });
 $('chart').innerHTML=(d.hours?plot(points):'<p>Нет доступного прогноза.</p>')+
 '<small>UTC · '+d.present_by_field[key]+' из '+d.expected_hours+' ч. '+(d.expected_hours>384?'Показаны первые 384 ч. ':'')+'Пропуски не соединяются.</small>';
}
const dimensions={
 cell_diameter:'Диаметр клетки',cell_length:'Длина клетки',cell_width:'Поперечник клетки',
 colony_diameter:'Диаметр колонии',filament_width:'Ширина нити или цепочки',filament_length:'Длина нити или цепочки'
};
function sourceLink(url,label){
 if(!/^https?:\/\//i.test(url))return esc(label);
 return '<a target="_blank" rel="noopener noreferrer" href="'+esc(url).replaceAll('"','&quot;')+'">'+esc(label)+'</a>';
}
function sizes(ref,full=false){
 const rows=[],excluded=[];
 let filled=0;
 for(const [key,label] of Object.entries(dimensions)){
  const status=ref[key+'_status'],value=ref[key+'_um'];
  if(status==='not_applicable'){excluded.push(label);continue}
  if(!status&&!value)continue;
  const missing=status==='no_data'||value==null;
  if(!missing)filled++;
  const review=ref.morphometry_review?.[key],id=ref[key+'_source_id'];
  let info='';
  if(review){
   info+='<p>'+esc(review.note_ru)+'</p>';
   if(review.source_name&&review.source_name!==ref.scientific_name)
    info+='<small>Название в источнике · '+esc(review.source_name)+'</small>';
   if(Array.isArray(review.sources))info+=review.sources.map(s=>
    '<small>'+sourceLink(s.url,s.title)+' · '+esc(s.locator)+'</small>').join('');
   info+='<small>Проверено '+esc(review.reviewed_on)+'</small>';
  }else if(id){
   info+='<small>Исходная карточка · '+sourceLink(ref.source_urls?.[id],id)+'</small>';
  }
  const heading='<span>'+label+'</span><b>'+(missing?'Нет данных':esc(value)+' мкм')+'</b>';
  const body=info?'<details'+(full&&review?' open':'')+'><summary>'+heading+'</summary>'+info+'</details>':heading;
  rows.push('<div class="dimension'+(missing?' gap':'')+'" data-field="'+key+'">'+body+'</div>');
 }
 if(!rows.length&&!excluded.length)return '';
 return '<section class="sizes"><strong>Справочные размеры · '+filled+' из '+rows.length+'</strong>'+
  rows.join('')+(full&&excluded.length?'<small>Неприменимо · '+excluded.join(', ').toLowerCase()+'</small>':'')+'</section>';
}
let references;
function showTaxon(){
 const ref=references[$('taxon').selectedIndex];
 $('atlasCard').innerHTML='<h3>'+esc(ref.scientific_name)+'</h3><p>'+
  [ref.group,ref.habitat,ref.shape_ru].filter(Boolean).map(esc).join(' · ')+'</p>'+
  '<p>Данные из публикаций могут относиться к разным выборкам и стадиям. Выбор таксона не меняет пробу и оценку участка.</p>'+
  sizes(ref,true)+'<details><summary>Исходное описание и оговорки</summary>'+
  [ref.rank_note,ref.reported_cell_size_ru&&'Клетки, мкм · '+ref.reported_cell_size_ru,
   ref.aggregation_notes_ru,ref.morphometry_context_ru].filter(Boolean).map(t=>'<p>'+esc(t)+'</p>').join('')+'</details>';
}
$('taxon').onchange=showTaxon;
async function openAtlas(taxonId){
 try{
  if(!references){
   const res=await fetch('/reference');
   if(!res.ok)throw Error('Справочник недоступен');
   references=await res.json();
   $('taxonLabel').textContent='Таксоны · '+references.length;
   $('taxon').replaceChildren(...references.map(r=>new Option(r.code+' · '+r.scientific_name,r.taxon_id)));
  }
  const selected=taxonId||current?.operator_checks.species.reference?.taxon_id;
  if(references.some(r=>r.taxon_id===selected))$('taxon').value=selected;
  showTaxon();
  $('atlas').showModal();
  $('atlas').scrollTop=0;
  $('taxon').focus();
 }catch(e){$('error').hidden=false;$('error').textContent=e.message}
}
$('atlasOpen').onclick=()=>openAtlas();
function renderChecks(checks){
 const dates={current:'В пределах срока',expired:'Срок истёк',dated:'Срок неизвестен'};
 const note=s=>'<small>'+esc(s)+'</small>';
 function entry(x){
  const lines=[];
  let details='';
  if(x.lab)lines.push([x.lab.qualifier,x.lab.method,x.lab.lod!=null?'Предел обнаружения '+x.lab.lod+' '+(x.lab.unit||''):''].filter(Boolean).join(' · '));
  if(x.reference){
   const ref=x.reference;
   if(ref.code){
    lines.push('Справочник · '+ref.code+' · '+ref.scientific_name);
    if(ref.group)lines.push(ref.group+' · '+(ref.habitat||''));
    if(ref.shape_ru)lines.push(ref.shape_ru);
    const sections=[
     ['Исходное описание размеров',ref.morphometry_context_ru,ref.aggregation_notes_ru],
     ['Региональные наблюдения',ref.season_note],
     ['Анализы · справочно',ref.analyte_to_check,ref.toxicity_rule_ru,ref.lab_matrix_ru,ref.lab_methods_ru],
     ['Фильтр · справочно',ref.filter_basis,ref.filter_retention_ru,ref.filter_operator_check_ru]
    ];
    for(const [title,...texts] of sections){
     if(texts.some(Boolean))details+='<details><summary>'+title+'</summary>'+texts.filter(Boolean).map(note).join('')+'</details>';
    }
    if(ref.source_urls){
     const links=Object.entries(ref.source_urls).filter(([,url])=>/^https?:\/\//i.test(url));
     details+='<details><summary>Источники</summary>'+links.map(([id,url])=>sourceLink(url,id)).join(' · ')+'</details>';
    }
   }
   details=sizes(ref)+details;
   if(ref.source_url&&!ref.source_urls)lines.push(ref.source_url);
  }
  if(x.filter_id){
   if(x.drop_change!=null)lines.push('К обычной смене '+(x.drop_change>0?'+':'')+x.drop_change+' '+x.unit+' при '+x.flow_m3h+' м³/ч');
   lines.push(x.filter_id+' · ΔP '+(x.pressure_drop==null?'—':x.pressure_drop+' '+x.unit)+' · обычная смена '+(x.normal_drop==null?'—':x.normal_drop+' '+x.unit));
   lines.push('Промывки по ΔP на 1 000 м³ · '+(x.pressure_washes_per_1000m3??'—'));
  }
  return '<div class="reading"><strong>'+esc(x.reason)+'</strong>'+lines.map(note).join('')+
   note([x.source||'Источник не указан',x.date,dates[x.validity]].filter(Boolean).join(' · '))+
   note(x.limitation)+'<p>'+esc(x.action)+'</p>'+details+'</div>';
 }
 $('operator').innerHTML=Object.entries({species:'Вид в пробе',toxins:'Анализ на токсины',filter:'Нагрузка на фильтр'}).map(([key,title])=>{
  const x=checks[key], alert=x.status==='inspect'||x.results?.some(r=>r.status==='measured'&&r.validity==='current');
  return '<article class="check'+(alert?' attention':'')+'"><b>'+title+'</b>'+
   (x.results?.length?x.results:[x]).map(entry).join('')+'</article>';
 }).join('');
}
function render(){
 renderChecks(current.operator_checks);
 const {request:r,risk,settings,diagnostics:d,data_quality:q}=current,w=d.weather;
 $('name').textContent=title(current);$('mode').textContent=risk.mode==='simulation'?'СИМУЛЯЦИЯ':'АРХИВ';
 $('meta').textContent=r.reservoir_id+'  ·  '+r.lat+', '+r.lon+'  ·  '+r.as_of+'  ·  '+r.horizon_hours+' ч';
 $('error').hidden=true;$('dirty').textContent='';
 const same=base===current;$('compare').hidden=same;
 $('compare').textContent='Тестовый расчёт относительно «'+title(base)+'»   ·   Статус: '+labels[base.risk.status]+' → '+labels[risk.status]+'   ·   Качество: '+quality[base.data_quality.level]+' → '+quality[q.level]+'   ·   Погода: '+base.data_quality.weather_coverage+'% → '+q.weather_coverage+'%';
 const stat=(label,value,note,cls='')=>'<div class="stat '+cls+'"><span>'+label+'</span><b>'+esc(value)+'</b><small>'+esc(note)+'</small></div>';
 $('stats').innerHTML=stat('Спутниковый статус',labels[risk.status],risk.status==='unknown'?risk.reasons[0]:risk.status,risk.status)+stat('Качество данных',quality[q.level],q.water_observations+' набл. воды')+
 stat('Полные часы',q.weather_coverage+'%',w.complete_hours+' из '+w.expected_hours+' ч')+
 stat('Возраст данных',q.latest_usable_age_hours===null?'—':q.latest_usable_age_hours+' ч','Последнее наблюдение');
 $('why').innerHTML=risk.reasons.map(s=>'<p>'+esc(s)+'</p>').join('')+'<small>'+esc(risk.action_id)+' · '+esc(d.model)+'</small>';
 $('coverage').innerHTML=Object.entries(metrics).map(([k,label])=>'<div class="line"><span>'+label+'</span><b>'+q.weather_field_coverage[k]+'%</b></div><progress max="100" value="'+q.weather_field_coverage[k]+'"></progress>').join('')+
 '<p>'+esc(q.limitations.join(' ')||'Все поля заполнены.')+'</p>';
 const samples=d.water.filter(x=>x.metric==='ndci').reverse();
 $('water').innerHTML=plot(samples.map(x=>[x.observed_at.slice(5,10).split('-').reverse().join('.'),x.value]),settings.ndci_level)+
 (samples.length?'<small>Пунктир — порог '+settings.ndci_level+' · Даты в UTC</small>':'')+
 samples.map(x=>'<div class="line"><span>'+esc(x.observed_at.slice(0,10))+' · '+x.valid_pixels+'/'+settings.total_pixels+' пикс.</span><b>'+x.value+'</b></div>').join('');
 weather();
 $('fields').innerHTML=Object.entries(fields).map(([key,text])=>'<label>'+text+'<input required type="number" step="any" id="'+key+'" value="'+settings[key]+'"></label>').join('');
 $('uiResponse').textContent=pretty({request:r,risk,data_quality:q,operator_checks:current.operator_checks});
 $('response').textContent=pretty({risk,diagnostics:d,settings});
}
function parse(){return JSON.parse($('json').value)}
async function recalc(inputs,editor){
 const ticket=++serial;
 try{
  const settings=Object.fromEntries(Object.keys(fields).map(k=>[k,$(k).valueAsNumber]));
  const res=await fetch('/evaluate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({inputs,settings})});
  const data=await res.json();if(ticket!==serial)return;
  if(!res.ok)throw Error(data.error);
  current=data;
  if(pretty(inputs)===pretty(base.inputs))current.scenario=base.scenario;
  if(editor)$('editor').close();
  render();window.scrollTo(0,0);
 }catch(e){if(ticket===serial){const alert=$(editor?'problem':'error');alert.textContent=e.message;alert.hidden=false}}
}
$('metric').innerHTML=Object.entries(metrics).map(([k,n])=>'<option value="'+k+'">'+n+'</option>').join('');
$('metric').onchange=weather;$('search').oninput=nav;
$('fields').oninput=()=>{$('dirty').textContent='Есть неприменённые настройки'};
$('params').onsubmit=e=>{e.preventDefault();recalc(current.inputs,false)};
$('reset').onclick=()=>{choose(base);window.scrollTo(0,0)};
$('edit').onclick=()=>{$('json').value=pretty(current.inputs);$('problem').textContent='';$('editor').showModal()};
$('close').onclick=()=>$('editor').close();
$('editor').onclose=()=>{serial++};
$('inputForm').onsubmit=e=>{e.preventDefault();try{recalc(parse(),true)}catch(err){$('problem').textContent=err.message}};
function modify(fn){try{const row=parse();fn(row);$('json').value=pretty(row);$('problem').textContent=''}catch(e){$('problem').textContent=e.message}}
$('dry').onclick=()=>modify(row=>row.water=null);
$('partial').onclick=()=>modify(row=>{for(const x of row.weather.forecast){delete x.precip_mm;delete x.shortwave_w_m2}});
$('file').onchange=async e=>{
 const f=e.target.files[0];if(!f)return;
 try{if(f.size>2000000)throw Error('Файл больше 2 МБ');
 const row=JSON.parse(await f.text());if(Array.isArray(row))throw Error('Выберите файл с одной записью, без массива.');
 $('json').value=pretty(row);$('problem').textContent=''}catch(err){$('problem').textContent=err.message}
 e.target.value='';
};
function saveJson(filename,content){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([content],{type:'application/json'}));
 a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$('downloadUi').onclick=()=>saveJson('AlgaDoc-assessment.json',$('uiResponse').textContent);
$('download').onclick=()=>{
 saveJson('AlgaDoc-debug.json',pretty({...current.inputs,settings:current.settings,risk:current.risk,data_quality:current.data_quality,diagnostics:current.diagnostics}));
};
fetch('/catalog').then(r=>r.json()).then(data=>{
 items=data;
 const demos=items.filter(x=>x.group==='operator');
 choose(demos[Number(location.hash.slice(1))-1]||demos.find(x=>x.scenario.startsWith('C01'))||demos[3]||items[0]);
 const taxonId=new URLSearchParams(location.hash.slice(1)).get('taxon');
 if(taxonId)openAtlas(taxonId);
}).catch(e=>{$('error').hidden=false;$('error').textContent=e.message});
