// node pack.mjs /path/to/AlgaDoc.html — portable atlas with five offline sites.
import fs from 'node:fs';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const dir=fileURLToPath(new URL('.',import.meta.url));
const output=path.resolve(process.argv[2] || path.join(dir,'../AlgaDoc.html'));
if(['AlgaDoc-operator.html','AlgaDoc-bloom.html'].includes(path.basename(output)))throw Error('The atlas and operator plan need separate filenames.');
process.chdir(dir);
const read=file=>fs.readFileSync(file,'utf8');
const encode=file=>fs.readFileSync(file).toString('base64');
const readCSS=file=>read(file).replace(/url\("(\.\.\/AlgaDoc-logo\/AlgaDoc-logo(?:-inverse)?\.svg)"\)/g,
 (_,asset)=>'url("data:image/svg+xml;base64,'+encode(asset)+'")');
const data={};
function readAsset(file){
 // The portable demo replays the model at each original observation cutoff.
 // It cannot create a current alert, and the hosted build never loads these results.
 if(file==='assets/observations.json'){
   const script=`import json,sys
from modules.risk.provider import risk
rows=json.load(sys.stdin)
for row in rows:
    req=row["request"]
    assessment=risk(req,row["weather"],row["water"])
    if assessment["mode"]=="archive" and assessment["status"]!="unknown":
        row["assessment"]=dict(assessment,as_of=req["as_of"],weather_mode="archive")
print(json.dumps(rows,allow_nan=False))`;
   return [file,JSON.parse(execFileSync('python3',['-B','-c',script],{cwd:'../..',input:read(file)}))];
 }
 const asset=JSON.parse(read(file));
 if(file==='assets/AlgaDoc-taxa.json'&&/\p{Script=Cyrillic}/u.test(JSON.stringify(asset))){
   throw Error('Mixed-language taxon reference. Run python3 -m modules.outlook.taxa from the project root.');
 }
 return [file,asset];
}
function walk(folder){
 for(const item of fs.readdirSync(folder,{withFileTypes:true})){
   const file=folder+'/'+item.name;
   if(item.isDirectory()) walk(file);
   else if(file.endsWith('.jpg')) data[file]='data:image/jpeg;base64,'+encode(file);
   else if(file.endsWith('.png')) data[file]='data:image/png;base64,'+encode(file);
   else if(file.endsWith('.bin')) data[file]=encode(file);
 }
}
walk('assets');
const css=read('fonts/latin.css').replace(/url\((.*?\.woff2)\)/g,(_,file)=>'url(data:font/woff2;base64,'+encode('fonts/'+file)+')');
const license=fs.readdirSync('fonts').filter(n=>n.endsWith('OFL.txt')).map(n=>read('fonts/'+n).replace(/[ \t]+(?=\r?$)/gm,'')).join('\n');
const html=read('index.html').replace('<link rel="stylesheet" href="fonts/latin.css">',()=>'<style>'+css+'</style>\n<!--'+license+'-->')
 .replace(/<link rel="stylesheet" href="([\w-]+\.css)">/g,(_,file)=>'<style>'+readCSS(file)+'</style>')
 .replace('</main>',()=>'</main>\n<script>window.bundle='+JSON.stringify(data)+';window.atlasFiles='+
   JSON.stringify(Object.fromEntries(['assets/lakes.json','assets/world.json','shorelines.json','assets/depths.json','assets/kinneret-depth.json','assets/bathymetry/index.json','assets/observations.json','assets/AlgaDoc-taxa.json','assets/AlgaDoc-bloom.json','assets/AlgaDoc-bloom-evidence.json','assets/AlgaDoc-species.json','assets/AlgaDoc-coastal.json','assets/AlgaDoc-occurrences.json','assets/AlgaDoc-solutions.json','assets/AlgaDoc-transit-observations.json','assets/AlgaDoc-outlook.json','assets/AlgaDoc-weather-history.json','assets/AlgaDoc-satellite-history.json','assets/scenes/index.json'].map(readAsset))).replaceAll('<','\\u003c')+';</script>')
 .replace(/<script src="([\w-]+\.js)(?:\?[^"]*)?"><\/script>/g,(_,file)=>'<script>'+read(file)+'</script>');
fs.writeFileSync(output,html);console.log(output,Math.round(html.length/1024)+' KiB');
// Keep the linked shift plan available even when Wi-Fi is unavailable at the demo.
const planPath=path.join(path.dirname(output),'AlgaDoc-operator.html');
const planFiles=['irrigation','alerts','intake','checks','schedule','ENSO','sensor','station-alerts'].map(key=>'assets/AlgaDoc-'+key+'.json');
const planInputs=Object.fromEntries(planFiles.map(file=>[file,JSON.parse(read(file))]));
const planningBook=JSON.parse(read('assets/AlgaDoc-outlook.json'));
planInputs['assets/AlgaDoc-outlook.json']={issued:planningBook.issued,catalogue:planningBook.catalogue};
const relative=encodeURIComponent(path.basename(output));
const plan=read('AlgaDoc-operator.html')
 .replaceAll('href="./','href="'+relative)
 .replace('<link rel="stylesheet" href="fonts/latin.css">',()=>'<style>'+css+'</style>\n<!--'+license+'-->')
 .replace(/<link rel="stylesheet" href="([\w-]+\.css)">/g,(_,file)=>'<style>'+readCSS(file)+'</style>')
 .replace(/<script src="(AlgaDoc-(?:sensor|alert-groups|station-alerts)\.js)"><\/script>/g,(_,file)=>'<script>'+read(file)+'</script>')
 .replace('<script src="AlgaDoc-operator.js"></script>',()=>'<script>window.AlgaDocAtlasFile='+JSON.stringify(relative)+';window.atlasFiles='+
   JSON.stringify(planInputs).replaceAll('<','\\u003c')+';</script><script>'+read('AlgaDoc-operator.js')+'</script>');
fs.writeFileSync(planPath,plan);console.log(planPath,Math.round(plan.length/1024)+' KiB');
// Keep local observations apart from the global satellite atlas and the reservoir planning tool.
const archive=Object.fromEntries(['assets/AlgaDoc-taxa.json','assets/AlgaDoc-bloom.json','assets/AlgaDoc-bloom-evidence.json','assets/AlgaDoc-species.json','assets/AlgaDoc-bloom-sea.json'].map(readAsset));
const lakeBook=JSON.parse(read('assets/AlgaDoc-outlook.json'));
const stationIds=archive['assets/AlgaDoc-species.json'].stations.map(s=>s.lakeId).filter(Boolean);
const localRows=table=>Object.fromEntries(stationIds.filter(id=>table?.[id]).map(id=>[id,table[id]]));
archive['assets/AlgaDoc-outlook.json']={issued:lakeBook.issued,examples:lakeBook.examples,catalogue:localRows(lakeBook.catalogue),level_forecasts:localRows(lakeBook.level_forecasts),enso_windows:localRows(lakeBook.enso_windows)};
const bloom=read('AlgaDoc-bloom.html')
 .replace('<link rel="stylesheet" href="fonts/latin.css">',()=>'<style>'+css+'</style>\n<!--'+license.replaceAll('\r\n','\n')+'-->')
 .replace(/<link rel="stylesheet" href="([\w-]+\.css)">/g,(_,file)=>'<style>'+readCSS(file)+'</style>')
 .replace('<script src="AlgaDoc-bloom-model.js"></script>',()=>'<script>window.atlasFiles='+JSON.stringify(archive).replaceAll('<','\\u003c')+';</script><script>'+read('AlgaDoc-bloom-model.js')+'</script>')
 .replace('<script src="AlgaDoc-algae.js"></script>',()=>'<script>'+read('AlgaDoc-algae.js')+'</script>')
 .replace('<script src="AlgaDoc-bloom-view.js"></script>',()=>'<script>'+read('AlgaDoc-bloom-view.js')+'</script>');
const bloomPath=path.join(path.dirname(output),'AlgaDoc-bloom.html');
fs.writeFileSync(bloomPath,bloom.replaceAll('href="./','href="'+relative));
console.log(bloomPath,Math.round(bloom.length/1024)+' KiB');
if(process.env.ALGADOC_STANDALONE){
 const dir=path.resolve(process.env.ALGADOC_STANDALONE);
 fs.mkdirSync(dir,{recursive:true});
 fs.writeFileSync(path.join(dir,'AlgaDoc-bloom.html'),bloom.replaceAll('href="./','href="https://algadoc.vercel.app/'));
}
