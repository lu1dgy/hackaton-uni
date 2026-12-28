'use strict';
// Depth uses its own metric and palette. It is never inferred from land elevations.
let depthCatalog={},depthService=false,depthFlight=null,probe=null;
const depthDim=1024;
function depthCanvas(){
 const out=document.createElement('canvas');out.width=out.height=depthDim;
 return out.getContext('2d',{willReadFrequently:true});
}
function initDepth(contours,models){
 depthCatalog=models;
 const site=data[0],ctx=depthCanvas(),n=depthDim;
 ctx.fillStyle='#0000ff';ctx.fillRect(0,0,n,n);
 const bands=[0];
 // Closed contours, listed shallowest first. Red encodes the depth class,
 // green marks the original linework and blue marks data availability.
 for(const {level,ring} of contours.rings){
   bands.push(contours.reference-level);
   ctx.beginPath();
   ring.forEach(([x,y],i)=>{
     const u=n*(.5+wrap(x*rad-site.lon)*cos(site.lat)/site.span),v=n*(.5-(y*rad-site.lat)/site.span);
     if(i)ctx.lineTo(u,v);else ctx.moveTo(u,v);
   });
   ctx.closePath();
   const red=Math.round(255*(bands.length-1)/contours.rings.length);
   ctx.fillStyle='rgb('+red+',0,255)';ctx.fill();
   ctx.lineWidth=1.2;ctx.lineJoin='round';ctx.strokeStyle='rgb('+red+',255,255)';ctx.stroke();
 }
 putTexture('depth/'+site.id,ctx.canvas);
 site.bathy={bands,steps:0,pixels:ctx.getImageData(0,0,n,n).data};
 if(location.protocol!=='file:'&&['127.0.0.1','localhost','[::1]'].includes(location.hostname)){
   fetch('/depth/status').then(r=>r.ok?r.json():null).then(x=>{
     depthService=x?.enabled===true;
     if(chosen)$('depthMap').hidden=!canShowDepth(chosen);
   }).catch(()=>{});
 }
}
function canShowDepth(site){
 return !!(site.bathy||depthCatalog[site.lakeId]||(site.lakeId&&depthService));
}
async function modelDepth(site,signal,large){
 let meta=depthCatalog[site.lakeId],src;
 if(meta){
   const file='assets/bathymetry/'+meta.file;
   src=window.bundle?.[file]||file;
 }else{
   const response=await fetch('/depth/'+site.lakeId+(large?'?large=1':''),{signal});
   if(response.status===413)throw new RangeError('Large raster');
   if(!response.ok)throw new Error('No grid');
   meta=await response.json();
   if(meta.needsConfirmation)return meta.megabytes;
   src='data:image/png;base64,'+meta.image;
 }
 const image=new Image();image.src=src;await image.decode();signal.throwIfAborted();
 const {west,east,south,north,maxDepth}=meta;
 if(!(maxDepth>0&&west<east&&south<north))throw new Error('Invalid model');
 const n=depthDim,ctx=depthCanvas(),dx=cos(site.lat)*rad/site.span,dy=rad/site.span;
 ctx.drawImage(image,n*(.5+degrees(west-site.lon/rad)*dx),n*(.5+(site.lat/rad-north)*dy),n*(east-west)*dx,n*(north-south)*dy);
 const grid=ctx.getImageData(0,0,n,n),p=grid.data;
 for(let i=0;i<p.length;i+=4){p[i+2]=p[i]>0?255:0;p[i+3]=255}
 ctx.putImageData(grid,0,0);
 const step=[.5,1,2,5,10,20,25,50,100,200,250,500].find(d=>maxDepth/d<=14)||1000;
 site.bathy={maxDepth,step,steps:maxDepth/step,pixels:p};
 putTexture('depth/'+site.id,ctx.canvas);
}
async function switchLayer(k,large=false){
 if(!chosen||direction<0)return;
 const site=chosen;
 site.depthRequest?.abort();site.depthRequest=null;
 cancelPick();$('depthMap').disabled=false;
 if(k===layer)return;
 if(k===5&&!site.bathy){
   site.fieldDepth?.abort();site.fieldDepth=null;
   if(!canShowDepth(site))return;
   const request=site.depthRequest=pending=new AbortController();
   $('depthMap').disabled=true;
   notice('Loading modelled depths…');
   const timer=setTimeout(()=>request.abort('timeout'),large?490000:75000);
   try{
     const megabytes=await modelDepth(site,request.signal,large);
     if(megabytes&&site===chosen&&!request.signal.aborted){
       pending=null;
       notice('Large depth map · '+megabytes+' MB','Download',()=>switchLayer(5,true));
       return;
     }
   }catch(error){
     if(site!==chosen||site.depthRequest!==request)return;
     const timeout=request.signal.reason==='timeout';
     if(!request.signal.aborted||timeout){
       cancelPick();
       notice(error instanceof RangeError?'Depth grid exceeds the download limit.':'Depth grid unavailable. The terrain remains usable.',error instanceof RangeError?'':'Retry',error instanceof RangeError?null:()=>switchLayer(5));
     }
     return;
   }finally{
     clearTimeout(timer);
     if(site.depthRequest===request&&site===chosen){$('depthMap').disabled=false;site.depthRequest=null}
   }
   if(site!==chosen||request.signal.aborted)return;
   pending=null;cancelPick();
 }
 probe=null;
 if(layer!==5&&layer!==6)chosen.reliefPose={yaw,pitch,zoom:localTarget};
 if(k===5)focusDepth();
 else if(k===6)focusSignal();
 else if(layer===5||layer===6){
   depthFlight=chosen.reliefPose||{yaw:-.38,pitch:.84,zoom:1};
   localTarget=depthFlight.zoom;
 }
 layer=k;reveal=reduced.matches?1:0;updateLayer();updateSource(site);
}
function focusSignal(immediate=false){
 const s=chosen,b=s.shoreFeature?.bounds||s.bounds;
 const ratio=s.rings.length?max(b.north-b.south,(b.east-b.west)*cos(s.lat))*rad/s.span:1;
 localTarget=clamp((small.matches?.75:.84)/ratio,1,2.48);
 const pose={yaw:-.18,pitch:.46,zoom:localTarget};
 if(immediate){yaw=pose.yaw;pitch=pose.pitch;depthFlight=null}
 else depthFlight=pose;
}
function focusDepth(){
 const b=chosen.i<0?boundsFor(chosen.rings,chosen.x):chosen.bounds;
 const ratio=max(b.north-b.south,(b.east-b.west)*cos(chosen.lat))*rad/chosen.span;
 localTarget=clamp((chosen.i===0?.8:small.matches?.81:.92)/ratio,1.09,2.6);
 depthFlight={yaw:-.12,pitch:.48,zoom:localTarget};
 if(reduced.matches)zoomLocal=localTarget;
}
function animateDepth(dt){
 const ease=reduced.matches?1:1-exp(-dt*8);
 yaw+=wrap(depthFlight.yaw-yaw)*ease;
 pitch=lerp(pitch,depthFlight.pitch,ease);
 if(abs(wrap(depthFlight.yaw-yaw))+abs(depthFlight.pitch-pitch)<.0003)depthFlight=null;
}
function depthLegend(s){
 const d=s.bathy;
 $('legend').hidden=false;$('legend').className='mono water-depth';
 $('meaning').textContent=d.bands?'Depth · UFZ contours':'Depth · model · '+d.step+' m lines';
 $('min').textContent=d.bands?'<10 m':'0 m';
 $('max').textContent=d.bands?'40+ m':Math.ceil(d.maxDepth)+' m';
 $('depthNote').textContent=d.bands?'Reference level 210 m below mean sea level.':'GLOBathy model. Actual depths can differ.';
}
function waterPoint(s,px,py){
 // Invert the local camera on the water plane, then sample the same texture as WebGL.
 const size=spanPx*zoomLocal;
 const dy=(py-cy)/size,sy=dy/(cos(pitch)+dy*sin(pitch)*.22);
 const sx=(px-cx)/size*(1.-sy*sin(pitch)*.22);
 const u=sx*cos(yaw)+sy*sin(yaw),v=-sx*sin(yaw)+sy*cos(yaw);
 if(abs(u)>=.5||abs(v)>=.5)return;
 const x=wrap(s.lon+u*s.span/cos(s.lat))/rad,y=(s.lat-v*s.span)/rad;
 if(!s.rings.length||!includesWater(s.i<0?s.shoreFeature:s,x,y))return;
 return {x,y,u,v};
}
function showDepthReading(){
 const box=$('sounding'),s=chosen,d=s?.bathy;
 box.hidden=true;
 if(!d||layer!==5||phase<1||direction||touch.size>1)return;
 const [px,py]=probe||[cx,cy];
 const point=waterPoint(s,px,py);
 if(!point)return;
 const value=depthValue(s,point);if(!value)return;
 box.textContent=value;
 box.style.left=px+'px';box.style.top=py+'px';box.hidden=false;
}


function depthValue(s,{x,y}){
 const d=s.bathy;
 if(!d)return null;
 const u=wrap(x*rad-s.lon)*cos(s.lat)/s.span,v=(s.lat-y*rad)/s.span;
 if(abs(u)>=.5||abs(v)>=.5)return null;
 const i=4*(Math.floor((v+.5)*depthDim)*depthDim+Math.floor((u+.5)*depthDim));
 if(!d.pixels[i+2])return;
 const f=d.pixels[i]/255;
 if(d.bands){
   const j=Math.round(f*(d.bands.length-1));
   return j===0?'<10 m':j===d.bands.length-1?'40+ m':d.bands[j]+'–'+d.bands[j+1]+' m';
 }else{
   const estimate=f*d.maxDepth;
   return (estimate<1?'<1':'≈ '+Math.round(estimate))+' m · Model';
 }
}
