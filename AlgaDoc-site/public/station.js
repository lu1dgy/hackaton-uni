'use strict';
// A map mark stores its parent lake in site. Assessments, follows and the log
// always use the coordinates in points[0], including on a shared terrain mesh.
const stationUI=(()=>{
 const {esc,stamp,kinds}=monitor;
 const state=streams.state;
 const position=m=>({...m.site,...m.points[0]});
 const matches=(m,s)=>m.kind==='point'&&streams.key(position(m))===streams.key(s);
 const find=s=>state.marks.find(m=>m.station&&matches(m,s))||null;
 const name=s=>find(s)?.name||s.name;
 const actions=s=>state.actions.filter(a=>a.key===streams.key(s)).sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));
 const choice=['Reviewed observations','Requested a sample','Inspected filter','Recorded a note'];
 const coords=s=>s.y.toFixed(6)+', '+s.x.toFixed(6);
 const asNumber=el=>el.value===''?null:el.valueAsNumber;
 const dialog=()=>document.getElementById('pointDialog');
 let target=null;
 function windAt(s,id){
   const ref=references(s).find(m=>m.id===id);
   if(!ref)return null;
   const r=streams.get(s),w=r.weather;
   const hour=streams.service&&!r.failed.weather&&w?.mode==='live'&&Date.now()-Date.parse(w.available_at)<6*3600000?
     w.forecast.find(o=>Date.parse(o.for_time)>=Date.now()):null;
   const value=intakeWind.project(ref.points[0],s,hour);
   if(!value)return null;
   const v=value.toward_m_s;
   const text=Math.abs(v)<.005?'0.00 m/s along this line':Math.abs(v).toFixed(2)+' m/s '+(v>0?'toward':'away from')+' the intake';
   return {text,hour,ref,value};
 }
 function serviceText(s){
   if(!streams.isFollowing(s))return 'Monitoring off';
   if(!streams.service)return 'Offline · last saved data';
   if(workspace.status.includes('pending'))return 'Sync pending · check server';
   const check=streams.checks?.checks.find(c=>c.key===streams.key(s));
   if(!streams.checks?.enabled)return 'Background checks unavailable';
   if(!check)return 'Waiting for first server check';
   const late=Date.now()-Date.parse(check.checked_at)>(streams.checks.interval_seconds*2+90)*1000;
   return (check.error?'Server check failed':late?'Last server check':'Server checked')+' · '+stamp(check.checked_at)+' UTC';
 }
 function sync(){
   const s=chosen;
   if(s){
     const m=find(s),link=$('stationLink'),following=streams.isFollowing(s);
     link.hidden=!s.rings.length||state.demo;
     link.firstElementChild.textContent=m?m.name+' · Log ↗':following?'Point settings & log ↗':'Set up monitoring ↗';
     link.querySelector('small').textContent=following?serviceText(s):m?'Monitoring off · open saved point':'Name this point or add an intake';
     const id=m?.station?.source_id,dir=id&&windAt(s,id);
     $('windBrief').hidden=!id;
     $('windBrief').textContent=dir?'Wind · '+dir.text+' · '+dir.hour.for_time.slice(11,16)+' UTC':id?'Wind direction unavailable':'';
     if(m||s.custom)$('coords').textContent=coords(s);
   }
   if(!target||!dialog().open)return;
   $('pointService').textContent=serviceText(target);
   $('pointSync').textContent=workspace.status;
   const records=streams.checks?.history?.filter(c=>c.key===streams.key(target))||[];
   $('pointChecks').hidden=!records.length;
   $('checkRows').innerHTML=records.map(c=>'<li><time>'+esc(stamp(c.checked_at))+' UTC</time><b>'+
     esc(c.error?'Check failed':kinds[c.status]?.label||'No result')+'</b></li>').join('');
   const interval=streams.checks?.interval_seconds;
   $('pointSchedule').textContent=!streams.checks?.enabled||!streams.service?'Live background checks require the local AlgaDoc server.':
     'The server checks followed points about every '+(interval>=60?Math.round(interval/60)+' min':interval+' s')+
     ' while this computer is awake. Source updates can take longer. Changes appear in the inbox.';
 }
 function references(s){
   return state.marks.filter(m=>m.kind==='point'&&streams.reservoir(m.site)===streams.reservoir(s)&&!matches(m,s));
 }
 function wind(){
   const el=$('pointWind');
   if(!el||!target)return;
   const intake=$('pointRole').value==='intake';
   $('intakeFields').hidden=!intake;
   for(const input of $('intakeFields').querySelectorAll('input,select'))input.disabled=!intake;
   if(!intake)return;
   const ref=references(target).find(m=>m.id===$('pointReference').value);
   if(!ref){el.textContent='Save another point on this lake and select it above to see wind along the line to the intake.';return}
   const dir=windAt(target,ref.id);
   if(!dir){el.textContent=streams.get(target).busy.weather?'Checking the wind forecast…':'No current wind direction for this pair.';return}
   el.textContent=dir.text+' · '+stamp(dir.hour.for_time)+' UTC. Wind at the intake projected along the line from '+ref.name+
     ' ('+(dir.value.distance_m/1000).toFixed(2)+' km). Water movement is unknown.';
 }
 function changed(s){
   if(target&&dialog().open&&streams.key(s)===streams.key(target))wind();
 }
 function drawLog(){
   const rows=actions(target);
   $('actionCount').textContent=rows.length;
   $('pointEntries').innerHTML=rows.map(a=>'<li><b>'+esc(a.action)+'</b><time>'+esc(stamp(a.at))+' UTC · '+
     esc(kinds[a.status]?.label||'Unassessed')+'</time>'+(a.note?'<p>'+esc(a.note)+'</p>':'')+'</li>').join('');
 }
 function open(site,suggested='',existing=null){
   const box=dialog(),s=target=streams.pack(site);
   const mark=find(s)||state.marks.find(m=>matches(m,s)&&m.id===existing)||state.marks.find(m=>matches(m,s));
   const info=mark?.station,following=streams.isFollowing(s),refs=references(s);
   const title=mark?.name||suggested||name(s);
   box.innerHTML='<div class="pointTop"><small>AlgaDoc · '+esc(coords(s))+'</small><button id="pointClose" aria-label="Close point">×</button></div>'+
     '<h3 id="pointTitle">'+esc(info?title:'Monitor a point')+'</h3>'+
     '<div class="pointState"><b id="pointService"></b><small id="pointSync"></small></div>'+
     '<details id="pointSettings" '+(info?'':'open')+'><summary>'+(info?'Point settings · '+(info.role==='intake'?'Intake':'Observation'):'Set up this location')+'</summary>'+
     '<form id="pointForm"><div class="pointPair"><label>Name<input id="pointName" maxlength="64" required autocomplete="off"></label>'+
     '<label>Point type<select id="pointRole"><option value="observation">Observation</option><option value="intake">Water intake</option></select></label></div>'+
     '<div id="intakeFields" hidden><div class="pointPair"><label>Intake depth (m)<input type="number" id="intakeDepth" min="0" step="any" placeholder="Unknown"></label>'+
     '<label>Filter opening (µm)<input type="number" id="filterSize" min="0.001" step="any" placeholder="Unknown"></label></div>'+
     '<label>Wind reference on this lake<select id="pointReference"><option value="">No reference selected</option>'+
     refs.map(m=>'<option value="'+esc(m.id)+'">'+esc(m.name)+' · '+esc(coords(m.points[0]))+'</option>').join('')+
     '</select></label><p id="pointWind"></p></div>'+
     '<p>Use the operator’s coordinates and equipment details. Leave unknown values blank. No lab result or filter telemetry is connected.</p>'+
     '<button class="pointPrimary" id="pointSave">'+(following?'Save point':'Save & follow')+'</button></form></details>'+
     '<div id="pointLog" '+(info||following||actions(s).length?'':'hidden')+'><h4>Action log <span id="actionCount"></span></h4>'+
     '<form id="pointAction"><label>Action taken<select id="actionKind"><option value="">Select action</option>'+
     choice.map(a=>'<option>'+a+'</option>').join('')+'</select></label>'+
     '<label>Note<textarea id="actionNote" maxlength="1000" rows="2" placeholder="What did you check?"></textarea></label>'+
     '<button class="pointPrimary" id="addAction">Log action</button></form><ol id="pointEntries"></ol></div>'+
     '<details id="pointChecks" hidden><summary>Recent server checks</summary><ol id="checkRows"></ol></details>'+
     '<p id="pointSchedule"></p><div class="pointFoot">'+
     (info?'<button id="pointDelete" type="button">Remove point</button>':'')+
     (info&&streams.key(chosen)!==streams.key(s)?'<button id="pointVisit" type="button">View on map ↗</button>':'')+'</div>';
   $('pointName').value=title;
   $('pointRole').value=info?.role==='intake'?'intake':'observation';
   $('intakeDepth').value=info?.depth_m??'';
   $('filterSize').value=info?.filter_um??'';
   $('pointReference').value=refs.some(m=>m.id===info?.source_id)?info.source_id:'';
   $('pointReference').onchange=$('pointRole').onchange=wind;
   $('pointClose').onclick=()=>box.close();
   box.onclose=()=>{target=null};
   $('pointName').oninput=e=>e.target.setCustomValidity('');
   $('pointForm').onsubmit=e=>{
     e.preventDefault();
     const name=$('pointName').value.trim(),intake=$('pointRole').value==='intake';
     if(!name){$('pointName').setCustomValidity('Enter a name.');$('pointName').reportValidity();return}
     const m={id:mark?.id||crypto.randomUUID(),site:streams.pack(chosen),kind:'point',points:[{x:s.x,y:s.y}],name,
       station:{role:$('pointRole').value,depth_m:intake?asNumber($('intakeDepth')):null,
         filter_um:intake?asNumber($('filterSize')):null,source_id:intake?$('pointReference').value||null:null}};
     state.marks=[m,...state.marks.filter(o=>o.id!==m.id)];
     const follow=state.following.find(o=>streams.key(o)===streams.key(s));
     if(follow)follow.name=name;
     const ok=follow?streams.save():streams.toggleFollow({...s,name});
     if(chosen.i===-1)savedTerrain({...chosen,x:s.x,y:s.y},'save');
     box.close();fieldTools.restored();monitor.index();
     monitor.visit({...s,name});
     if(!ok)monitor.toast('Browser storage unavailable. Check sync before closing.');
   };
   $('actionKind').required=true;
   $('actionKind').onchange=()=>{$('actionNote').required=$('actionKind').value==='Recorded a note'};
   $('pointAction').onsubmit=e=>{
     e.preventDefault();
     const a=streams.currentRisk(s),note=$('actionNote').value.trim(),action=$('actionKind').value;
     if(action==='Recorded a note'&&!note){$('actionNote').value='';$('actionNote').reportValidity();return}
     state.actions.unshift({id:crypto.randomUUID(),key:streams.key(s),at:new Date().toISOString(),
       action,note,status:a?.status||null,asOf:a?.as_of||null});
     streams.save();$('pointAction').reset();$('actionNote').required=false;drawLog();
   };
   if($('pointVisit'))$('pointVisit').onclick=()=>{box.close();monitor.visit(s)};
   if($('pointDelete'))$('pointDelete').onclick=()=>{
     const b=$('pointDelete');
     if(!b.dataset.armed){b.dataset.armed='1';b.textContent='Remove & unfollow? Log retained';return}
     state.marks=state.marks.filter(m=>m.id!==mark.id);
     for(const m of state.marks)if(m.station?.source_id===mark.id)m.station.source_id=null;
     if(streams.isFollowing(s))streams.toggleFollow(s);else streams.save();
     box.close();fieldTools.restored();monitor.index();monitor.changed(chosen);
     monitor.toast('Point removed. The log stays with these coordinates.');
   };
   box.showModal();box.scrollTop=0;drawLog();sync();wind();
   streams.checkServer();
   if(streams.key(chosen)!==streams.key(s))streams.refresh(s);
 }
 return {open,sync,changed,find,name,actions};
})();
