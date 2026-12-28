'use strict';
// Fixed windows start at the first alert. A follow-up cannot extend its own window.
const AlgaDocAlertGroups=(()=>{
  function group(events,keyOf,timeOf,hours=24){
    const ordered=events.map(event=>({event,key:keyOf(event),time:timeOf(event)}));
    const at=t=>Number.isFinite(t)?t:Infinity;
    ordered.sort((a,b)=>at(a.time)-at(b.time));
    const cards=[],active=new Map();
    for(const {event,key,time} of ordered){
      const known=key!=null&&key!==''&&Number.isFinite(time);
      const card=known&&active.get(key);
      if(card&&time-card.start<hours*3600000){
        card.items.push(event);
      }else{
        const next={key,start:time,items:[event]};
        cards.push(next);
        if(known)active.set(key,next);
      }
    }
    return cards;
  }
  return {group};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=AlgaDocAlertGroups;
