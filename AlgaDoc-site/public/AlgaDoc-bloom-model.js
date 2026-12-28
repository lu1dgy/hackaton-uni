'use strict';
// AlgaDoc: one site, one method and one sampling depth per series. Identical code for the UI and audit.
const AlgaDocBloom=(()=>{
 const ms=86400000, iso=d=>new Date(d*ms).toISOString().slice(0,10);
 function day(s){
   const d=Date.parse(s+'T00:00Z')/ms;
   if(!Number.isInteger(d)||iso(d)!==s||s<'1900-01-01'||s>'2100-12-31')throw Error('Use a valid date in YYYY-MM-DD format.');
   return d;
 }
 const features={
   nitrate:['Nitrate','mmol/m³'],phosphate:['Phosphate','mmol/m³'],silicate:['Silicate','mmol/m³'],
   water:['Water temperature','°C'],velocity:['River velocity','m/s'],doc:['Dissolved organic carbon','mg/L'],
   fdom:['Organic fluorescence','µg/L QSE'],tn:['Total nitrogen','µg/L'],tp:['Total phosphorus','µg/L'],
   nox:['Nitrate + nitrite as N','mg/L'],chl:['Chlorophyll a','µg/L'],secchi:['Secchi depth','m'],
   turbidity:['Turbidity','FNU'],oxygen:['Dissolved oxygen','mg/L'],salinity:['Salinity','PSU'],
   air:['Air temperature','°C'],wind:['Mean wind','m/s'],rain:['Precipitation','mm'],
   radiation:['Solar irradiance','W/m²'],solar:['Daily solar energy','MJ/m²'],
   gridTemp:['Surface temperature (grid)','°C'],east:['Eastward current','m/s'],north:['Northward current','m/s'],
   speed:['Surface current speed','m/s'],sin:['Current speed × sin(direction)','m/s'],cos:['Current speed × cos(direction)','m/s']
 };
 const mean=a=>a.reduce((s,b)=>s+b,0)/a.length;
 const dot=(a,b)=>a.reduce((s,x,j)=>s+x*b[j],0);
 const bound=x=>Math.min(4,Math.max(-4,x));
 const phase=d=>2*Math.PI*d/365.2425;
 const sigmoid=x=>1/(1+Math.exp(-x));
 function fit(rows,cols){
   // Penalized logistic regression. Training-only scaling, mean fill and a fixed L2 penalty.
   const norm=[];
   for(const key of cols){
     const values=rows.map(r=>r.x[key]).filter(Number.isFinite);
     if(values.length<Math.max(24,rows.length*.15))continue;
     const center=mean(values),scale=Math.sqrt(mean(values.map(v=>(v-center)**2)));
     if(scale>1e-8)norm.push({key,center,scale,n:values.length});
   }
   const vec=x=>[1,...norm.map(({key,center,scale})=>Number.isFinite(x[key])?bound((x[key]-center)/scale):0)];
   const a=rows.map(p=>vec(p.x)),w=Array(norm.length+1).fill(0);
   const lambda=10,rate=1/(lambda+0.25*a.reduce((s,z)=>s+dot(z,z),0));
   for(let k=0;k<350;k++){
     const g=w.map((x,j)=>j?x*lambda:0);
     for(let i=0;i<a.length;i++){
       const diff=sigmoid(dot(w,a[i]))-rows[i].y;
       for(let j=0;j<w.length;j++)g[j]+=a[i][j]*diff;
     }
     for(let j=0;j<w.length;j++)w[j]-=rate*g[j];
     if(rate*Math.max(...g.map(Math.abs))<1e-7)break;
   }
   return {norm,w,vec,p:x=>sigmoid(dot(w,vec(x)))};
 }
 function mix(train,model,codes){
   // Conditional shares only among observed high samples. Preserve all unresolved biomass.
   const high=train.filter(p=>p.y===1&&p.shares);
   if(!codes.length||high.length<12)return null;
   const examples=high.map(p=>({...p,z:model.vec(p.x)}));
   const average=items=>codes.map((_,k)=>mean(items.map(p=>p.shares[k])));
   function estimate(x){
     const z=model.vec(x);
     const neighbors=examples.map(p=>[p.z.reduce((s,v,k)=>s+(v-z[k])**2,0),p])
       .sort((a,b)=>a[0]-b[0]).slice(0,12).map(a=>a[1]);
     return {values:average(neighbors),dates:neighbors.map(p=>iso(p.target))};
   }
   return {estimate,reference:average(high),n:high.length};
 }
 function prepare(site,names){
   const cols=site.columns,codes=cols.filter(k=>Object.hasOwn(names,k));
   if(codes.length&&!site.panel)codes.push('other');
   const inputs=cols.filter(k=>Object.hasOwn(features,k));
   const data=site.rows.map((row,i)=>{
     const v=Object.fromEntries(cols.map((k,j)=>[k,row[j]]));
     if(!Number.isFinite(v.signal)||v.signal<0||i&&site.rows[i-1][0]>=v.date)throw Error('Invalid or duplicate sample date or measurement.');
     if(site.confirmed&&v.signal!==0&&v.signal!==1)throw Error('Each bloom label must be 0 or 1.');
     const t=day(v.date),release=v.available?day(v.available):t+2;
     if(release<t)throw Error('Release cannot precede sampling.');
     let shares=null;
     if(codes.length&&codes.every(k=>Number.isFinite(v[k])&&v[k]>=0)){
       const total=codes.reduce((s,k)=>s+v[k],0);
       if(!site.confirmed&&Math.abs(total-v.signal)>0.01)throw Error('Biomass balance failed.');
       if(total>0)shares=codes.map(k=>v[k]/total);
     }
     return {t,v,release,shares};
   });
   const cutoff=day(site.test);
   const ref=data.filter(r=>r.release<cutoff).map(r=>r.v.signal).sort((a,b)=>a-b);
   if(ref.length<60)throw Error('Need at least 60 dated samples before the test period.');
   const threshold=site.threshold??ref[Math.floor(.8*(ref.length-1))];
   // Issue each Monday. The target is the first observation in the specified seven-day window.
   const dates=new Map(data.map(r=>[r.t,r]));
   function frame(t,lead){
     let past,obs;
     for(let j=0;j<=21;j++){
       const a=dates.get(t-j);
       if(a&&a.release<=t){past=a;break}
     }
     if(!past)return null;
     for(let j=lead;j<lead+7&&!obs;j++)obs=dates.get(t+j);
     const v=past.v;
     const x={seasonSin:Math.sin(phase(t+lead)),seasonCos:Math.cos(phase(t+lead)),
       level:Math.log1p(v.signal),age:t-past.t,...Object.fromEntries(inputs.map(k=>[k,v[k]]))};
     if(past.shares)codes.forEach((k,j)=>{x['share_'+k]=past.shares[j]});
     return {t,x,past,obs,target:obs?.t,y:obs?Number(obs.v.signal>threshold):null,shares:obs?.shares};
   }
   return {data,cutoff,threshold,codes,inputs,frame};
 }
 function run(site,names,lead,asOf,offshore=null){
   if(![7,14,30].includes(lead))throw Error('Unsupported lead.');
   const {data,cutoff,threshold,codes,inputs,frame:localFrame}=prepare(site,names);
   if(offshore&&offshore.id!==site.id)throw Error('Ocean data and station must refer to the same site.');
   const extra=offshore?['gridTemp','east','north']:[];
   const sea=offshore&&new Map(offshore.rows.map(([d,...values])=>[day(d),values]));
   function frame(t,h){
     const r=localFrame(t,h);
     if(!sea||!r)return r;
     // One Friday analysis for the following Monday. Never combine products across model generations.
     const conditions=sea.get(t-3);
     if(conditions?.length!==3||!conditions.every(Number.isFinite))return null;
     extra.forEach((key,i)=>{r.x[key]=conditions[i]});
     return r;
   }
   const today=day(asOf),start=data[0].t; if(today<cutoff)throw Error('The test period has not begun.');
   const train=[],test=[];
   let missing=0;
   const last=offshore?day(offshore.rows.at(-1)[0])+3:today;
   for(let t=start+(4-start%7+7)%7;t<=last&&t+lead+6<=today&&t+lead<=data.at(-1).t;t+=7){
     const row=frame(t,lead);
     if(t>=cutoff){
       if(!row?.obs||row.obs.release>today){missing++;continue}
       test.push(row);
     }else if(row?.obs&&row.obs.release<cutoff&&t+lead+6<cutoff)train.push(row);
   }
   const events=train.filter(p=>p.y).length;
   if(train.length<50||Math.min(events,train.length-events)<10)throw Error('Insufficient training history. Need 50 matched weeks, including 10 outcomes on each side.');
   const seasonal=['seasonSin','seasonCos'];
   const localCols=[...seasonal,'level','age',...inputs,...codes.map(k=>'share_'+k)];
   const model=fit(train,[...localCols,...extra]);
   const base=fit(train,seasonal),composition=mix(train,model,codes);
   const observed=test.filter(p=>p.y===1);
   const loss=fn=>test.length?mean(test.map(p=>(fn(p)-p.y)**2)):null;
   const stats={train:train.length,events,test:test.length,positives:observed.length,missing,
     brier:loss(p=>model.p(p.x)),season:loss(p=>base.p(p.x)),persistence:loss(p=>Number(p.past.v.signal>threshold))};
   const bins=Array.from({length:5},(_,i)=>({min:i*20,max:(i+1)*20,n:0,positive:0}));
   const band=p=>bins[Math.min(4,Math.floor(p*5))];
   for(const p of test){const b=band(model.p(p.x));b.n++;b.positive+=p.y}
   stats.bands=bins;
   function after(high){
     const subset=test.filter(p=>(p.past.v.signal>threshold)===high);
     const score=fn=>subset.length?mean(subset.map(p=>(fn(p.x)-p.y)**2)):null;
     return {n:subset.length,positives:subset.filter(p=>p.y).length,brier:score(model.p),season:score(base.p)};
   }
   stats.afterLow=after(false);stats.afterHigh=after(true);
   if(offshore){
     const local=fit(train,localCols),temperature=fit(train,[...localCols,'gridTemp']);
     stats.localOnly=loss(p=>local.p(p.x));
     stats.withTemperature=loss(p=>temperature.p(p.x));
   }
   const top=a=>{const ix=a.indexOf(Math.max(...a));return ix===a.lastIndexOf(a[ix])?ix:-1};
   if(composition){
     const truth=observed.filter(p=>p.shares);
     if(truth.length){
       const error=fn=>mean(truth.map(p=>fn(p).reduce((s,v,k)=>s+Math.abs(v-p.shares[k]),0)/2));
       const pairs=truth.map(p=>[top(composition.estimate(p.x).values),top(p.shares)]);
       const named=pairs.filter(([,actual])=>actual>=0&&codes[actual]!=='other');
       stats.mixture={n:truth.length,train:composition.n,
         matches:pairs.filter(([pred,actual])=>actual>=0&&pred===actual).length,
         namedTotal:named.length,namedMatches:named.filter(([pred,actual])=>pred===actual).length,
         error:error(p=>composition.estimate(p.x).values),reference:error(()=>composition.reference)};
     }
   }
   function predict(issue){
     const t=day(issue);
     if(t<cutoff||t>today)throw Error('Issue must fall in the evaluation period.');
     const row=frame(t,lead);
     if(!row)return null;
     const {x,past,obs}=row;
     const known=obs&&obs.release<=today&&t+lead+6<=today;
     const z=model.vec(x);
     const factors=model.norm.map(({key,n},j)=>({key,n,value:x[key]??null,contribution:z[j+1]*model.w[j+1]}));
     const applied=new Set(factors.map(f=>f.key));
     for(const key of [...inputs,...extra])if(!applied.has(key))factors.push({key,value:x[key]??null,contribution:null});
     return {issue,start:iso(t+lead),end:iso(t+lead+6),sample:past.v.date,release:iso(past.release),
       signal:past.v.signal,probability:model.p(x),band:band(model.p(x)),gridDate:offshore?iso(t-3):null,season:base.p(x),composition:composition?.estimate(x)??null,
       observed:known?{date:obs.v.date,value:obs.v.signal,high:!!row.y,shares:obs.shares}:null,factors};
   }
   return {stats,threshold,codes,dates:test.map(p=>iso(p.t)),predict,lead};
 }
 // Import one operator series. No site lookup, upload, cross-site pooling or assumed zeroes.
 function fromCSV(text,names,medium,site,test,source,asOf){
   if(!site?.trim()||!source?.trim()||!['sea','lake','river'].includes(medium))throw Error('Identify the station, water type and report source.');
   const lines=text.replace(/^\uFEFF/,'').trim().split(/\r?\n/);
   const cols=lines.shift().split(',').map(k=>k.trim());
   const codes=cols.filter(k=>Object.hasOwn(names,k));
   if(cols.slice(0,3).join(',')!=='date,available,bloom'||new Set(cols).size!==cols.length||
      cols.slice(3).some(k=>!Object.hasOwn(features,k)&&!codes.includes(k)&&k!=='other')||
      Boolean(codes.length)!==cols.includes('other'))throw Error('Use the template headings. Include other with species and specify every biomass value or leave the whole composition blank.');
   if(lines.length>20000)throw Error('Limit the file to 20,000 sample dates.');
   const rows=lines.map((line,i)=>{
     const cells=line.split(',').map(c=>c.trim());
     if(cells.length!==cols.length||day(cells[1])<day(cells[0])||day(cells[1])>day(asOf)||!['0','1'].includes(cells[2]))
       throw Error('Check dates, label and column count at row '+(i+2)+'.');
     const row=cells.map((s,j)=>{
       if(j<2)return s;
       if(!s)return null;
       if(!/^-?\d+(?:\.\d+)?$/.test(s)||!Number.isFinite(+s)||Math.abs(+s)>1e10||
          +s<0&&!['water','air','velocity','sin','cos','east','north','gridTemp'].includes(cols[j]))throw Error('Invalid reading at row '+(i+2)+'.');
       return +s;
     });
     const values=[...codes,'other'].map(k=>row[cols.indexOf(k)]);
     if(codes.length&&values.some(Number.isFinite)&&!values.every(Number.isFinite))throw Error('Incomplete composition at row '+(i+2)+'.');
     return row;
   });
   const last=day(asOf);
   if(!rows.length||day(test)>=last||day(rows[0][0])>=day(test)||day(rows.at(-1)[0])<day(test))throw Error('Choose a test period inside the record.');
   cols[2]='signal';
   return {id:'custom',name:site.trim(),area:'Local file',medium,unit:'0 or 1',description:'Locally confirmed bloom',
     confirmed:true,source:source.trim(),threshold:0.5,test,columns:cols,rows,notes:'One sampling protocol and depth. Records without a complete survey contribute only to the event model.'};
 }
 function canEstimate(z){
   return z.test>=30&&z.positives>=5&&z.test-z.positives>=5&&z.brier<z.season;
 }
 return {run,day,iso,features,fromCSV,canEstimate};
})();
if(typeof module==='object'&&module.exports)module.exports=AlgaDocBloom;
