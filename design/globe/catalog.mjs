// Optional rebuild from Natural Earth's ne_10m_lakes.geojson (public domain).
import fs from 'node:fs';
const {features}=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const demos={1159106907:'tahoe',1159113127:'baikal',1159114143:'geneva',1159114879:'kinneret',1159116699:'garda'};
const round=x=>Math.round(x*1e5)/1e5;
function build({geometry,properties:p}){
 const rings=(geometry.type==='Polygon'?geometry.coordinates:geometry.coordinates.flat()).map(r=>r.map(([x,y])=>[round(x),round(y)]));
 const ys=rings.flat().map(p=>p[1]),north=Math.max(...ys),south=Math.min(...ys);
 // Midpoint of a wide interior chord. Bounding box centres can fall on land.
 let anchor,best=0;
 for(let i=0;i<33;i++){
   const y=south+(north-south)*(i+.5)/33, xs=[];
   for(const r of rings)for(let j=1;j<r.length;j++){
     const [a,b]=r[j-1],[c,d]=r[j];
     if((b>y)!==(d>y))xs.push(a+(c-a)*(y-b)/(d-b));
   }
   xs.sort((a,b)=>a-b);
   for(let j=1;j<xs.length;j+=2){
     const score=(xs[j]-xs[j-1])*(1-.0009*(i-16)**2);
     if(score>best){best=score;anchor=[round((xs[j]+xs[j-1])/2),round(y)]}
   }
 }
 if(!anchor)return null;
 const aliases=[...new Set([p.name_en,p.name_ru,p.name_he,p.name_ar,p.name_alt,p.name_fr,p.name_es].filter(a=>a&&a!==p.name))];
 return {name:p.name||p.name_en||'',aliases,anchor,rings,demo:demos[p.ne_id]};
}
const rows=features.map(build).filter(Boolean);
fs.writeFileSync(new URL('assets/world.json',import.meta.url),JSON.stringify(rows));
console.log(rows.length,'shorelines,',rows.filter(r=>r.name).length,'named');

