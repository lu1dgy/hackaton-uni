'use strict';
// The last acknowledged snapshot is our merge base. Replay only locally
// changed keys on conflict so a stale tab cannot resurrect a deleted polygon.
const workspace=(()=>{
 const store='algadoc.monitor.v1',journal=store+'.outbox';
 const json=JSON.stringify,copy=v=>JSON.parse(json(v));
 const local=location.protocol!=='file:'&&['127.0.0.1','localhost','[::1]'].includes(location.hostname);
 let state,restore,base={},revision=0,ready=false,dirty=false,busy=false,timer;
 let status=local?'Connecting':'On this device';
 const read=k=>{try{return JSON.parse(localStorage.getItem(k))}catch{return null}};
 function persist(){
   try{
     localStorage.setItem(store,json(state));
     if(local&&dirty)localStorage.setItem(journal,json({base,state}));
     else localStorage.removeItem(journal);
     return true;
   }catch{return false}
 }
 function merge(prev,a,b){
   const out={};
   for(const [field,id] of Object.entries({marks:v=>v.id,actions:v=>v.id,following:streams.key,updates:v=>v.id,read:v=>v,saved:v=>v[0]})){
     const keyed=s=>new Map((field==='saved'?Object.entries(s[field]||{}):s[field]||[]).map(v=>[id(v),v]));
     const was=keyed(prev),ours=keyed(a),result=keyed(b);
     for(const k of was.keys())if(!ours.has(k))result.delete(k);
     for(const [key,item] of ours)if(json(item)!==json(was.get(key)))result.set(key,item);
     out[field]=field==='saved'?Object.fromEntries(result.values()):[...result.values()];
   }
   out.demo=false;
   return out;
 }
 function announce(s){
   status=s;const badge=document.getElementById('pointSync');if(badge)badge.textContent=s;
   const b=document.getElementById('storageState');if(b)b.textContent=s;
 }
 async function sync(){
   if(!local||busy)return;
   busy=true;clearTimeout(timer);
   try{
     if(!ready){
       const res=await fetch('/workspace',{cache:'no-store',signal:AbortSignal.timeout(2500)});
       if(!res.ok)throw Error();
       const {revision:id,state:remote}=await res.json();
       if(!Number.isInteger(id))throw Error();
       revision=id;
       if(remote)restore(dirty?merge(base,state,remote):remote);
       else dirty=dirty||!!(state.actions.length||state.marks.length||state.following.length||state.read.length||state.updates.length||state.demo);
       if(remote?.demo)dirty=true;
       base=copy(remote||{});ready=true;persist();
       if(isReady)monitor.resync();
     }
     for(let attempt=0;dirty&&attempt<5;attempt++){
       const sent=copy(state);
       const res=await fetch('/workspace',{method:'POST',headers:{'Content-Type':'application/json'},
         body:json({revision,state:sent}),signal:AbortSignal.timeout(5000)});
       if(res.status!==409&&!res.ok)throw Error();
       const remote=await res.json();
       revision=remote.revision;
       if(res.status===409){
         restore(merge(base,state,remote.state));base=remote.state;
         if(isReady)monitor.resync();
       }else{
         base=sent;dirty=json(state)!==json(sent);
       }
       persist();
     }
     if(dirty)throw Error();
     announce('Synced · local server');
   }catch{
     announce(dirty?'Saved locally · sync pending':'On this device');
     if(dirty)timer=setTimeout(sync,12000);
   }finally{busy=false}
 }
 async function init(current,apply){
   state=current;restore=apply;
   const outbox=local&&read(journal);
   base=outbox?.base||{};dirty=!!outbox;
   restore(outbox?.state||read(store));
   if(local){window.addEventListener('online',sync);await sync()}
 }
 function save(){
   dirty=true;const ok=persist();
   if(local){announce('Saving…');sync()}
   else if(!ok)announce('Session only');
   return ok;
 }
 return {init,save,get status(){return status}};
})();
