'use strict';
// This replay uses historical forecast outcomes. It never adds messages to the live inbox.
const AlgaDocStationAlerts=(()=>{
  const get=id=>document.getElementById(id);
  const number=n=>n.toLocaleString('en');
  const time=ms=>new Date(ms).toISOString().slice(0,16).replace('T',' ');
  const hour=3600000;
  const node=(tag,text,cls)=>{
    const el=document.createElement(tag);
    if(cls)el.className=cls;
    if(text!=null)el.textContent=text;
    return el;
  };
  const hit=e=>e[2]===1;
  const hasUpdateHit=c=>c.items.slice(1).some(hit);

  function replay(alerts,hours){
    const cards=AlgaDocAlertGroups.group(alerts,row=>row[0]+'/'+row[1].slice(0,4),row=>Date.parse(row[1]),hours);
    const first=cards.filter(c=>hit(c.items[0])).length;
    const detected=alerts.filter(hit).length;
    const positive=cards.filter(c=>c.items.some(hit)).length;
    const falseCards=cards.filter(c=>c.items.every(e=>e[2]===0)).length;
    const unknown=cards.length-positive-falseCards;
    const falseAlerts=alerts.filter(e=>e[2]===0).length;
    return {cards,first,detected,positive,falseCards,unknown,falseAlerts,updates:detected-first};
  }

  function inspect(card,stations){
    const timeline=get('stationTimeline');
    timeline.replaceChildren();
    if(!card)return;
    const [key]=card.items[0];
    timeline.append(node('small',stations[key]+' · '+key+' · UTC'));
    const list=node('ol');
    for(const [index,[,issued,outcome]] of card.items.entries()){
      const item=node('li'),start=Date.parse(issued)+24*hour;
      item.dataset.outcome=outcome;
      const label=node('div');
      label.append(node('b',index?'Update '+index:'First notification'),node('time',time(Date.parse(issued))));
      const period=node('div');
      period.append(node('small','Forecast window'),node('time',time(start)+' – '+time(start+6*hour).slice(start%86400000<18*hour?11:0)));
      item.append(label,period,node('strong',outcome===1?'Rise detected':outcome===0?'False alert':'Unverified'));
      list.append(item);
    }
    timeline.append(list);
    if(hasUpdateHit(card))timeline.append(node('small','An update correctly forecast a rise. Reading only the first notification would miss that forecast.','update-note'));
  }

  function showReplay(data){
    const match=get('stationFilter').value,year=get('stationYear').value;
    const events=data.alerts.filter(([key,issued])=>(match==='all'||key===match)&&(year==='all'||issued.startsWith(year)));
    const {cards,first,detected,positive,falseCards,unknown,falseAlerts,updates}=replay(events,Number(get('stationInterval').value));
    const summary=get('stationStats'),select=get('stationCard');
    summary.replaceChildren();
    get('stationExample').hidden=!cards.length;
    select.replaceChildren();
    if(!cards.length){
      summary.append(node('p','No alerts for this station and period. Check monitoring coverage before drawing conclusions.'));
      get('stationTimeline').replaceChildren();
      return;
    }
    const band=node('div',null,'station-band');
    const reduction=(1-cards.length/events.length)*100;
    for(const [value,label] of [
      [number(events.length)+' → '+number(cards.length),'Alerts → station cards'],
      [reduction.toFixed(1)+'%', 'Fewer first notifications'],
      [detected?first+' of '+detected:'None','Detections in the first notification']
    ]){
      const metric=node('div');
      metric.append(node('strong',value),node('span',label));
      band.append(metric);
    }
    summary.append(band);
    const result=node('p');
    const total=compare(data.comparison,year,1).find(r=>r.lead===24).events;
    if(match==='all')result.append('The model detected '+detected+' of '+total+' rises. ');
    result.append(node('b',updates+(updates===1?' detection':' detections')+' in updates. '),
      'Grouping keeps all '+number(events.length)+' forecasts, including '+number(falseAlerts)+' false alerts and '+
      (events.length-falseAlerts-detected)+' unverified alerts.');
    summary.append(result,node('small',positive+' cards with at least one detection · '+falseCards+' with only false alerts · '+unknown+' unresolved'));
    const options=cards.map(({items,start},index)=>new Option(
      time(start)+' · '+data.stations[items[0][0]]+(items.length>1?' · +'+(items.length-1):''),String(index)));
    select.replaceChildren(...options);
    // Start at a verifiable example of why the updates matter.
    select.selectedIndex=Math.max(0,cards.findIndex(hasUpdateHit));
    select.onchange=()=>inspect(cards[select.selectedIndex],data.stations);
    select.onchange();
  }

  function compare(rows,year,lag){
    return [24,48,72].map(lead=>{
      const subset=rows.filter(r=>r.lead===lead&&r.lag===lag&&(year==='all'||r.year===Number(year)));
      const sum=key=>subset.reduce((total,r)=>total+r[key],0);
      return {lead,lr:sum('lr'),xgb:sum('xgb'),budget:sum('budget'),events:sum('events')};
    });
  }

  function showModels(data){
    const root=get('modelBars');
    root.replaceChildren();
    for(const r of compare(data.comparison,get('modelYear').value,Number(get('modelLag').value))){
      const row=node('div',null,'model-row');
      const lead=node('div');
      lead.append(node('strong','+'+r.lead+' h'),node('small',number(r.budget)+' alerts each'));
      row.append(lead);
      const bars=node('div');
      for(const [label,n] of [['Logistic regression',r.lr],['XGBoost',r.xgb]]){
        const line=node('div',null,'model-line'),track=node('span',null,'model-track'),fill=node('i');
        track.setAttribute('aria-hidden','true');
        fill.style.width=(r.events?100*n/r.events:0)+'%';
        track.append(fill);
        line.append(node('span',label),track,node('b',r.events?n+' / '+r.events:'—'));
        bars.append(line);
      }
      row.append(bars);
      root.append(row);
    }
    root.append(node('small','Matched alert counts use a full year of rankings. The fixed threshold above can yield different counts. Each row reuses the same test events.'));
  }
  function mount(data){
    if(data.version!==1||!Array.isArray(data.alerts)||!data.comparison?.length)throw Error('Unknown replay format');
    for(const [key,name] of Object.entries(data.stations))get('stationFilter').add(new Option(name,key));
    for(const id of ['stationFilter','stationYear','stationInterval'])get(id).onchange=()=>showReplay(data);
    for(const id of ['modelLag','modelYear'])get(id).onchange=()=>showModels(data);
    showReplay(data);
    showModels(data);
  }
  return {mount,replay,compare};
})();
